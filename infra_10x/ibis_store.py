from __future__ import annotations

import abc
import hashlib
import json
import re
from base64 import b64encode
from contextlib import nullcontext
from datetime import date, datetime
from typing import TYPE_CHECKING

import ibis
import ibis.expr.datatypes as ibis_dtypes
import ibis.expr.operations as ibis_ops
from core_10x.concrete_traits import any_trait
from core_10x.global_cache import cache
from core_10x.nucleus import Nucleus
from core_10x.resource import Resource
from core_10x.trait import Trait
from core_10x.trait_definition import T
from core_10x.ts_store import TS_FIELDS_TAG, TsCollection, TsStore
from ibis.common.exceptions import TableNotFound
from typing import Self

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Sequence
    from contextlib import AbstractContextManager

    from core_10x.trait_filter import f as FilterExpr  # noqa: N812


_ID                 = Nucleus.ID_TAG()
_REV                = Nucleus.REVISION_TAG()
_DATA               = '_data'
_TS_TIME            = T.TS_TIME.value()
_TS_USER            = T.TS_USER.value()
_SCALAR_WIRE_TYPES  = frozenset({str, int, float, bool, datetime, date, bytes})
_MARKER_COLUMNS     = frozenset({_ID, _REV, _DATA})  # Every collection table has these; a table without them is not one of ours (see collection_names).


class IbisCollection(TsCollection):
    """Ibis-backed collection (hybrid columns + JSON blob + add_ts). Dialect hooks live on the store."""

    s_id_tag = _ID

    def __init__(self, store: IbisStore, name: str, trait_dir: dict | None = None):
        self._store         = store
        self._name          = name
        self.col_trait_dir  = {}
        self._writable      = False
        self.extend_trait_dir(trait_dir)

    def extend_trait_dir(self, trait_dir: dict | None) -> None:
        """Union column-eligible traits; names must be Python identifiers (used as SQL cols)."""
        self._writable = trait_dir is not None
        if not trait_dir:
            return
        assert all(tn.isidentifier() for tn in trait_dir), (
            f'Invalid trait_dir - names must be identifiers: {[tn for tn in trait_dir if not tn.isidentifier()]}'
        )
        self.col_trait_dir.update(
            (tn, t) for tn, t in trait_dir.items() if not t.flags_on(T.RUNTIME | T.RESERVED) and t.serialize_to_types() in _SCALAR_WIRE_TYPES
        )

    def collection_name(self) -> str:
        return self._name

    def _qname(self) -> str:
        return self._store._qname(self._name)

    def _execute(self, sql: str, params: list = ()) -> list[tuple]:
        return self._store._execute(sql, params)

    def _collection_columns(self) -> dict[str, type]:
        """Physical columns for this collection (``name → Python type``; empty if missing)."""
        return self._store._collection_columns(self._name)

    def intrinsic_trait_dir(self) -> dict[str, Trait]:
        return {col: Trait.create(col, T(data_type = typ)) for col, typ in self._collection_columns().items() if col not in (_ID, _REV, _DATA)}

    def _data_sql_and_params(self, data_json: str, ts_fields: dict, stored: bool = False) -> tuple[str, list]:
        """SQL expression and bind params for the ``_data`` column (base JSON ± TS merge); ``stored`` keeps the row's own TS values."""
        if not ts_fields:
            return '?', [data_json]
        obj_parts: list[str]    = []
        params: list            = [data_json]
        for field, kind in ts_fields.items():
            # field is a Python identifier (enforced in extend_trait_dir / reserved tags).
            if stored:
                obj_parts.append(f"'{field}', {self._store._json_field_text_sql(field)}")
            elif kind == _TS_TIME:
                obj_parts.append(f"'{field}', {self._store._server_time_sql_expr()}")
            else:  # TS_USER
                obj_parts.append(f"'{field}', {self._store._auth_user_sql_expr()}")
                params.extend(self._store._auth_user_sql_params())
        return self._store._json_ts_merge_sql(obj_parts), params

    def _ibis_col(self, name: str, trait = None, raw = False):
        """Scalar/text LHS expression for `name` (also the sort key — see :meth:`_ibis_order_cols`)."""
        if (t := self._ibis_table_or_none()) is None:
            return ibis.null()
        if name in self._collection_columns():
            return t[name]
        col = t._data.cast('json')[name]
        if (trait := (trait or self.col_trait_dir.get(name))) is not None:
            if fn := self._store.json_caster_map.get(st := trait.serialize_to_types()):
                return fn(col)
            if st in self._store.json_serializer_map:
                return ibis_ops.UnwrapJSONString(col).to_expr()
        elif raw:
            return col
        raw_str = col.cast('string')
        return ibis.ifelse(raw_str == 'null', ibis.null(), ibis_ops.UnwrapJSONString(col).to_expr().coalesce(raw_str))

    def ibis_json_scalar(self, field_name: str, value):
        """The blob field as ``value``'s scalar type, NULL if it holds anything else (an array included); None if there is no such type."""
        caster = self._store.json_caster_map.get(float if type(value) is int else type(value))
        if caster is None or field_name in self._collection_columns():
            return None
        return ibis.null() if (t := self._ibis_table_or_none()) is None else caster(t[_DATA].cast('json')[field_name])

    def ibis_compare_pair(self, field_name: str, trait, values: list) -> tuple:
        json_values = (dict, list, int, float) if isinstance(trait, any_trait) else (dict, list)
        if (
            field_name in self._collection_columns()
            or not any(isinstance(v, json_values) for v in values)
            or (t := self._ibis_table_or_none()) is None
        ):
            return self._ibis_col(field_name, trait), [self._right_value(v, field_name = field_name) for v in values]
        json_type   = self._store.s_json_type
        col         = t[_DATA].cast(json_type)[field_name]
        # JSON ``null`` must read as SQL NULL, as the scalar path does - else whether a null
        # field matches would depend on some *other* list element being a structure.
        lhs = ibis.ifelse(col.cast('string') == 'null', ibis.null().cast(json_type), col)
        return lhs, [self._json_literal(v) for v in self._store._json_value_forms(values)]

    def ibis_list_contains(self, field_name: str, items: list):
        """True if the stored ``[class_id, *elements]`` has any of ``items`` as an element; never NULL, so a missing or non-list value is False."""
        if (t := self._ibis_table_or_none()) is None:
            return ibis.literal(False)
        elements    = t[_DATA].cast(self._store.s_json_type)[field_name].array[1:]
        matches     = [elements.contains(self._json_literal(v)) for v in self._store._json_value_forms([v for v in items if v is not None])]
        if None in items:
            matches.append(self._store._json_array_has_null(elements))
        return ibis.or_(*matches).fill_null(False)

    def _json_literal(self, value):
        return self._store._json_literal(json.dumps(value, separators = (',', ':'), default = self._json_encode_value))

    def _ibis_order_cols(self, name: str, trait = None) -> tuple:
        """Sort key(s) for ``name``. Typed/physical: one col. Untyped JSON: float, bool, str unwraps (null off-type)."""
        trait = trait or self.col_trait_dir.get(name)
        if name in self._collection_columns() or trait is not None:
            return (self._ibis_col(name, trait),)
        col = self._ibis_col(name, raw = True)
        return tuple(c(col) for t, c in self._store.json_caster_map.items() if t is not int)

    def _right_value(self, value, field_name: str | None = None):
        """Scalar RHS encoding from ``type(value)``: col serializers on physical columns, JSON wire serializers on blob path (never cast to JSON type)."""

        serializer_map = self._store.col_serializer_map if field_name in self._collection_columns() else self._store.json_serializer_map
        if fn := serializer_map.get(vt := type(value)):
            return fn(value)
        if vt in (dict, list):
            return json.dumps(value, separators = (',', ':'), default = self._json_encode_value)
        return value

    def _json_encode_value(self, v):
        if fn := self._store.json_serializer_map.get(type(v)):
            return fn(v)
        raise TypeError(f'Object of type {type(v).__name__} is not JSON serializable')

    def _make_row_tuple(self, doc: dict) -> tuple[str, int, dict, str | None]:
        id_val          = doc[_ID]
        rev             = doc.get(_REV, 0)
        col_vals: dict  = {}
        data: dict      = {}
        table_cols      = self._collection_columns()
        for k, v in doc.items():
            if k in (_ID, _REV):
                continue
            if k in self.col_trait_dir and k in table_cols:
                col_vals[k] = fn(v) if v is not None and (fn := self._store.col_serializer_map.get(self.col_trait_dir[k].serialize_to_types())) else v
                if v is None:
                    data[k] = None  #-- this way we can tell if the key was present when deserializing
            else:
                data[k] = v
        data_json = json.dumps(data, separators = (',', ':'), default = self._json_encode_value)
        return id_val, rev, col_vals, data_json

    def _decode_row(self, columns: Sequence[str], row: tuple) -> dict:
        """Map a physical row (polars / SQL RETURNING) to a traitable document dict."""
        col_doc     = {}
        json_doc    = {}
        for col, val in zip(columns, row, strict = True):
            if val is None:
                continue
            if col == _DATA:
                json_doc = self._store._decode_data(val)
                continue
            col_doc[col] = val
        return json_doc | col_doc

    def _hydrate(self, columns: Sequence[str], row: tuple, ts_fields: dict) -> dict:
        if not ts_fields:
            rev_idx = columns.index(_REV)
            return {_REV: row[rev_idx]}
        doc = self._decode_row(columns, row)
        return {_REV: doc[_REV], **{f: doc[f] for f in ts_fields if f in doc}}

    def _require_writable(self) -> None:
        if not self._writable:
            raise RuntimeError(f'{self._name!r} is read-only (no storable trait_dir)')

    def _ensure_columns(self, columns: dict):
        self._require_writable()
        self._store._ensure_columns(self._name, columns, self.col_trait_dir)

    def _prepare_write(self, doc: dict):
        self._store.ensure_table(self._name)
        ts_fields = doc.pop(TS_FIELDS_TAG, None) or {}
        # Promote columns for body keys and declared TS stamp fields.
        ensure_keys = {**doc, **dict.fromkeys(ts_fields)}
        self._ensure_columns(ensure_keys)

        # TS fields are stamped by the SQL server clock, never Python server_time():
        # as a column value SQL when the field is a real column, else merged into _data JSON.
        cols                                        = self._collection_columns()  # reflects columns just promoted by _ensure_columns
        ts_col_exprs: dict[str, tuple[str, list]]   = {}
        ts_for_json: dict                           = {}
        for field, kind in ts_fields.items():
            if field in cols:
                ts_col_exprs[field] = self._store._ts_col_sql_and_params(kind)
            else:
                ts_for_json[field] = kind

        id_val, rev_out, col_vals, data_json = self._make_row_tuple(doc)
        assert id_val, f'{type(self).__name__} requires a non-empty {_ID}'
        # Ordered column write specs: regular columns bind a value, TS columns stamp via SQL.
        col_specs: dict[str, tuple[str, list]] = {c: ('?', [v]) for c, v in col_vals.items()}
        col_specs.update(ts_col_exprs)
        return id_val, rev_out, ts_fields, col_specs, data_json, ts_for_json

    def save_new(self, serialized_traitable: dict, overwrite: bool = False) -> dict:
        id_val, rev, ts_fields, col_specs, data_json, ts_for_json   = self._prepare_write(serialized_traitable | {_REV: 1})
        data_sql, data_params                                       = self._data_sql_and_params(data_json, ts_for_json)
        column_names                                                = list(col_specs)
        value_sqls                                                  = [vs for vs, _ in col_specs.values()]
        col_params                                                  = [p for _, ps in col_specs.values() for p in ps]
        try:
            rows = self._execute(
                self._store._insert_sql(
                    self._name,
                    overwrite           = overwrite,
                    column_names        = column_names,
                    column_value_sqls   = value_sqls,
                    data_sql            = data_sql,
                ),
                [id_val, rev, *col_params, *data_params],
            )
        except Exception as e:
            self._store._handle_insert_error(e, self._name, id_val)
            raise
        assert rows, f'{type(self).__name__}.save_new: INSERT returned no row for {_ID}={id_val!r}'
        return self._hydrate([_ID, _REV, *column_names, _DATA], rows[0], ts_fields)

    def save(self, serialized_traitable: dict) -> dict:
        rev = serialized_traitable[_REV]
        if rev == 0:
            return self.save_new(serialized_traitable)

        undef = next((k[1:] for k in serialized_traitable if k.startswith('$')), None)
        if undef:
            raise RuntimeError(f'Use of undefined variable: {undef}')

        id_val, rev, ts_fields, col_specs, data_json, ts_for_json   = self._prepare_write(dict(serialized_traitable))
        data_sql, data_params                                       = self._data_sql_and_params(data_json, ts_for_json)
        # Store-side values are not a change by themselves: compare against the row's stored ones instead.
        chg_col_specs                                               = {c: spec for c, spec in col_specs.items() if c not in ts_fields}
        chg_data_sql, chg_data_params                               = self._data_sql_and_params(data_json, ts_for_json, stored = True)

        # Apply new values only when something actually changes (chg in WHERE).
        # Binds once for SET and once for the change predicate — not per CASE column.
        # UPDATE + no-op/conflict SELECT must be atomic: nest in a store transaction
        # when the caller is not already inside one (e.g. non-history StorableHelper).
        set_clauses = [f'{_REV} = {_REV} + 1', *(f'"{c}" = {vs}' for c, (vs, _) in col_specs.items()), f'{_DATA} = ({data_sql})']
        chg         = ' OR '.join((*(f'"{c}" IS DISTINCT FROM {vs}' for c, (vs, _) in chg_col_specs.items()), f'{_DATA} IS DISTINCT FROM ({chg_data_sql})'))
        ret_cols    = [_REV, _DATA, *col_specs]
        returning   = ', '.join([_REV, _DATA, *(f'"{c}"' for c in col_specs)])
        set_params  = [*(p for spec in col_specs.values() for p in spec[1]), *data_params]
        chg_params  = [*(p for spec in chg_col_specs.values() for p in spec[1]), *chg_data_params]

        with self._store.transaction():
            rows = self._execute(
                f'UPDATE {self._qname()} SET {", ".join(set_clauses)} WHERE {_ID} = ? AND {_REV} = ? AND ({chg}) RETURNING {returning}',
                [*set_params, id_val, rev, *chg_params],
            )
            if rows:
                result = self._hydrate(ret_cols, rows[0], ts_fields)
                assert result[_REV] == rev + 1
                return result

            # No row updated: either nothing changed (same rev) or optimistic-lock conflict.
            rows = self._execute(
                f'SELECT {returning} FROM {self._qname()} WHERE {_ID} = ? AND {_REV} = ?',
                [id_val, rev],
            )
            if not rows:
                raise RuntimeError(f'Revision conflict saving {id_val}: rev {rev} no longer current')
            result = self._hydrate(ret_cols, rows[0], ts_fields)
            assert result[_REV] == rev
            return result

    def delete(self, id_value: str) -> bool:
        if not self._collection_columns():
            # Cache reports no table. Re-verify against the catalog before giving up: a
            # stale empty entry would otherwise silently hide real rows from the DELETE.
            self._store._forget_collection_columns(self._name)
            if not self._collection_columns():
                return False
        rows = self._execute(f'DELETE FROM {self._qname()} WHERE {_ID} = ? RETURNING {_ID}', [id_value])
        return len(rows) > 0

    def create_index(self, name: str, trait_name: str | list[tuple[str, int]], **index_args) -> str:
        # Index DDL is dialect-specific; the store owns it so a store can override
        # indexing wholesale (JSON-path indexes, or a no-op on schemaless stores).
        self._require_writable()
        return self._store.create_index(self._name, name, trait_name, self.col_trait_dir, **index_args)

    def _ibis_table_or_none(self):
        """Ibis table, or None if missing (and drop a stale column cache after rollback)."""
        if not self._collection_columns():
            self._store._forget_collection_columns(self._name)  #-- look again next time: another process may create it
            return None
        try:
            return self._store._ibis_table(self._name)
        except TableNotFound:
            # CREATE TABLE rolled back (or table dropped) while @cache still held schema.
            self._store._forget_collection_columns(self._name)
            return None

    def _read(self, read: Callable) -> tuple[list[str], list[tuple]]:
        """Column names and rows from ``read(ibis table)``; none if there is no table.

        Another process may have dropped or recreated the table since its schema was cached: forget it and try once more.
        """
        for last_try in (False, True):
            if (t := self._ibis_table_or_none()) is None:
                break
            try:
                with self._store._read_context():
                    return read(t)
            except self._store.s_stale_schema_errors:
                if last_try:
                    raise
                self._store._forget_collection_columns(self._name)
        return [], []

    def _filtered(self, t, query: FilterExpr | None):
        pred = None if query is None else query.ibis(ibis_collection = self)
        return t if pred is None else t.filter(pred)

    def load(self, id_value: str) -> dict | None:
        def by_id(_):  #-- always the same SQL, which takes ibis far longer to build than the server to run
            cols        = list(self._collection_columns())
            col_list    = ', '.join(f'"{c}"' for c in cols)
            return cols, self._execute(f'SELECT {col_list} FROM {self._qname()} WHERE {_ID} = ?', [id_value])

        cols, rows = self._read(by_id)
        return self._decode_row(cols, rows[0]) if rows else None

    def id_exists(self, id_value: str) -> bool:
        _, rows = self._read(lambda t: self._store._fetch(t.filter(t._id == id_value).count()))
        return bool(rows) and rows[0][0] > 0

    def find(self, query: FilterExpr = None, _at_most: int = 0, _order: dict = None) -> Iterable:
        def read(t):
            t = self._filtered(t, query)
            if _order:
                t = t.order_by([col.asc() if d >= 0 else col.desc() for f, d in _order.items() for col in self._ibis_order_cols(f)])
            return self._store._fetch(t.limit(_at_most) if _at_most > 0 else t)

        cols, rows = self._read(read)
        for row in rows:
            yield self._decode_row(cols, row)

    def count(self, query: FilterExpr = None) -> int:
        _, rows = self._read(lambda t: self._store._fetch(self._filtered(t, query).count()))
        return rows[0][0] if rows else 0

    def max(self, trait_name: str, filter: FilterExpr = None) -> dict | None:
        for doc in self.find(filter, _at_most = 1, _order = {trait_name: -1}):
            return doc
        return None

    def min(self, trait_name: str, filter: FilterExpr = None) -> dict | None:
        for doc in self.find(filter, _at_most = 1, _order = {trait_name: 1}):
            return doc
        return None


class IbisStore(TsStore):
    """Abstract base for ibis-backed stores (DuckDB, Postgres, …).

    Concrete stores implement dialect hooks here; :class:`IbisCollection` is shared.
    """

    s_requires_schema                           = True
    s_supports_add_column_if_not_exists: bool   = False
    s_ddl_types: dict[type, str]                = {
        str: 'VARCHAR',
        int: 'BIGINT',
        float: 'DOUBLE',
        bool: 'BOOLEAN',
        datetime: 'TIMESTAMP',
        date: 'DATE',
        bytes: 'VARCHAR',
    }

    # JSON field → typed ibis expr (filter LHS on blob path).
    json_caster_map                             = {
        str: lambda col: ibis_ops.UnwrapJSONString(col).to_expr(),
        int: lambda col: ibis_ops.UnwrapJSONInt64(col).to_expr(),
        float: lambda col: ibis_ops.UnwrapJSONFloat64(col).to_expr(),
        bool: lambda col: ibis_ops.UnwrapJSONBoolean(col).to_expr(),
    }
    # Python value → native SQL bind (TIMESTAMP / DATE / b64 text in VARCHAR, …).
    col_serializer_map                          = {
        datetime: lambda v: v.replace(tzinfo = None),
        bytes: lambda v: b64encode(v).decode(),
    }
    # Python value → JSON wire (``_data`` blob and JSON-path filter RHS).
    json_serializer_map                         = col_serializer_map | {
        datetime: lambda v: v.replace(tzinfo = None).isoformat(),
    }
    # Dialect JSON type for structure comparisons (see :meth:`IbisCollection.ibis_compare_pair`).
    # Postgres overrides with ``binary=True`` so ibis emits JSONB, whose equality is semantic.
    s_json_type                                 = ibis_dtypes.JSON()

    # Driver errors of a read whose table or column is gone (see :meth:`IbisCollection._read`).
    s_stale_schema_errors: tuple                = ()

    # Max UTF-8 bytes for physical table/index identifiers (``None`` = unlimited).
    # Postgres sets 63 (NAMEDATALEN - 1); DuckDB leaves unlimited.
    s_max_ident_bytes: int | None               = None

    def __init__(self, hostname = None, dbname = None, username = None, password = None, **kwargs):
        """Bind Resource identity fields (same shape as :class:`~infra_10x.mongodb_store.MongoStore`).

        ``port`` / ``ssl`` arrive in ``kwargs`` from
        :meth:`~core_10x.resource.Resource.translate_kwargs`. Dialect-only options
        (e.g. Postgres ``sslmode``) stay on the subclass. Connection is opened via
        :meth:`_ibis_connect`.
        """
        super().__init__()
        self._collections: dict[str, IbisCollection]    = {}
        self.hostname                                   = hostname
        self.dbname                                     = dbname
        self.username                                   = username
        self.password                                   = password
        self.port                                       = kwargs.get(Resource.PORT_TAG)
        self.ssl                                        = bool(kwargs.get(Resource.SSL_TAG, False))
        self._ibis_con                                  = self._ibis_connect()
        self._con                                       = getattr(self._ibis_con, 'con', None)

    def __init_subclass__(cls, **kwargs):
        if 's_ddl_types' in cls.__dict__:
            parent_types = {}
            for base in cls.__bases__:
                if issubclass(base, IbisStore):
                    parent_types = dict(base.s_ddl_types)
                    break
            cls.s_ddl_types = {**parent_types, **cls.__dict__['s_ddl_types']}
        super().__init_subclass__(**kwargs)

    @classmethod
    def new_instance(cls, hostname = None, dbname = None, username = None, password = None, **kwargs) -> Self:
        """Factory used by :meth:`~core_10x.resource.Resource.instance` (Mongo-style identity args)."""
        return cls(hostname = hostname, dbname = dbname, username = username, password = password, **kwargs)

    def db_name(self) -> str | None:
        return self.dbname

    @abc.abstractmethod
    def _ibis_connect(self):
        """Open and return the dialect ibis backend (e.g. ``ibis.postgres.connect(...)``)."""

    @abc.abstractmethod
    def _execute(self, sql: str, params: list = ()) -> list[tuple]: ...

    def _read_context(self) -> AbstractContextManager:
        return nullcontext()

    def _fetch(self, expr) -> tuple[list[str], list[tuple]]:
        """Column names and rows of an ibis expression: ibis builds the SQL, the driver runs it.

        ``to_polars()`` on Postgres costs a transaction and a server-side cursor per read (6 round trips, not 1). Not
        :meth:`_execute`: the values are literals in the SQL, so there are no ``?`` binds to rewrite. Not ``_con.cursor()``:
        in DuckDB that is another connection, blind to the current transaction.
        """
        cur = self._con.execute(self._ibis_con.compile(expr))
        return [col[0] for col in cur.description], cur.fetchall()

    def _fit_ident(self, raw: str, *, prefix: str, tail_from: str | None = None) -> str:
        """Return ``raw`` if within :attr:`s_max_ident_bytes`, else a stable hashed identifier.

        Hashed form is ``{prefix}_{tail}_{sha256[:32]}`` truncated to the byte limit.
        ``tail_from`` (default ``raw``) supplies the readable middle segment.
        """
        max_n = self.s_max_ident_bytes
        if max_n is None or len(raw.encode('utf-8')) <= max_n:
            return raw
        digest  = hashlib.sha256(raw.encode('utf-8')).hexdigest()[:32]
        src     = tail_from if tail_from is not None else raw
        tail    = re.sub(r'[^A-Za-z0-9_]+', '_', src)[-20:].strip('_') or prefix
        return f'{prefix}_{tail}_{digest}'[:max_n]

    def _physical_table_name(self, collection_name: str) -> str:
        """Physical table name (logical name, or hashed when over :attr:`s_max_ident_bytes`)."""
        return self._fit_ident(collection_name, prefix = 'c')

    def _physical_index_name(self, collection_name: str, name: str) -> str:
        """Physical index identifier (namespaced by table so IF NOT EXISTS is per-collection).

        Always starts with ``i_`` so names remain valid when the collection name is a bare
        UUID (custom_collection) or other digit-leading string. Hashed when over
        :attr:`s_max_ident_bytes`.
        """
        safe_phys = re.sub(r'[^A-Za-z0-9_]', '_', self._physical_table_name(collection_name))
        safe_name = re.sub(r'[^A-Za-z0-9_]', '_', name)
        return self._fit_ident(f'i_{safe_phys}__{safe_name}', prefix = 'i', tail_from = safe_name)

    def _prepare_ibis_table(self, table):
        """Dialect hook before ibis→polars scans (e.g. cast JSONB ``_data`` to string)."""
        return table

    @cache
    def _ibis_table(self, collection_name: str):
        """Logical collection name → ibis Table (physical name + :meth:`_prepare_ibis_table`)."""
        phys = self._physical_table_name(collection_name)
        return self._prepare_ibis_table(self._ibis_con.table(phys))

    def _qname(self, collection_name: str) -> str:
        """Quoted table identifier for SQL (ANSI double quotes; dialect may override)."""
        name = self._physical_table_name(collection_name)
        return f'"{name.replace(chr(34), chr(34) * 2)}"'

    @abc.abstractmethod
    def _create_table_if_not_exists(self, collection_name: str) -> None: ...

    @abc.abstractmethod
    def _drop_table(self, collection_name: str) -> None: ...

    @abc.abstractmethod
    def _insert_sql(
        self,
        collection_name: str,
        *,
        overwrite: bool,
        column_names: Iterable[str],
        column_value_sqls: list[str],
        data_sql: str = '?',
    ) -> str:
        """Dialect-specific INSERT (or INSERT OR REPLACE) with RETURNING (always includes ``_data``)."""

    def _handle_insert_error(self, exc: BaseException, collection_name: str, id_val: str) -> None:
        """Map dialect constraint errors to :class:`TsDuplicateKeyError`; re-raise otherwise."""
        raise exc

    @abc.abstractmethod
    def _server_time_sql_expr(self) -> str:
        """SQL expression for a JSON-compatible server timestamp (dialect-specific)."""

    @abc.abstractmethod
    def _server_time_col_sql_expr(self) -> str:
        """SQL expression for a server timestamp as a native column value (dialect-specific)."""

    @abc.abstractmethod
    def _json_field_text_sql(self, field: str) -> str:
        """SQL text of the row's ``_data`` field ``field`` (NULL if absent)."""

    @abc.abstractmethod
    def _auth_user_sql_expr(self) -> str:
        """SQL expression for the acting user in JSON (dialect-specific; may be a bind ``?``)."""

    @abc.abstractmethod
    def _auth_user_sql_params(self) -> list:
        """Bind params for :meth:`_auth_user_sql_expr` (empty if the expr is pure SQL)."""

    @abc.abstractmethod
    def _json_ts_merge_sql(self, obj_parts: list[str]) -> str:
        """SQL expression that merges base JSON bind ``?`` with TS field pairs.

        ``obj_parts`` items are already ``'field', <sql_expr>`` fragments (time/user stamps).
        The expression must take one leading bind for the base JSON document.
        """

    @abc.abstractmethod
    def _decode_data(self, val) -> dict:
        """Convert a physical ``_data`` cell to a dict (shared decode path always sees a dict)."""

    def _ts_col_sql_and_params(self, kind: str) -> tuple[str, list]:
        """Value SQL (+ binds) that stamps a TS **column** server-side (``TS_TIME`` / ``TS_USER``)."""
        if kind == _TS_TIME:
            return self._server_time_col_sql_expr(), []
        return self._auth_user_sql_expr(), self._auth_user_sql_params()

    @cache
    def _collection_columns(self, collection_name: str) -> dict[str, type]:
        """Catalog lookup: column name → Python type. Empty dict if the table is missing.

        Cached via :func:`core_10x.global_cache.cache`. Callers that mutate schema must
        either update the returned dict in place (ADD COLUMN) or
        :meth:`_forget_collection_columns` (create after sticky empty / drop).
        """
        try:
            schema = self._ibis_table(collection_name).limit(0).to_polars().schema
        except TableNotFound:
            return {}
        return {name: dtype.to_python() for name, dtype in schema.items()}

    def _forget_collection_columns(self, collection_name: str) -> None:
        """Drop the ``@cache`` entries (column map, ibis Table) for ``collection_name`` (e.g. after CREATE / DROP)."""
        self._collection_columns.cache.pop((self, collection_name), None)
        self._ibis_table.cache.pop((self, collection_name), None)

    def _forget_all_collection_columns(self) -> None:
        """Drop all ``@cache`` column maps and ibis Tables for this store (e.g. after ROLLBACK of DDL)."""
        for entries in (self._collection_columns.cache, self._ibis_table.cache):
            for key in list(entries):
                if key[0] is self:
                    del entries[key]

    def _catalog_collection_names(self) -> Iterable[str]:
        return [n for n in self._ibis_con.list_tables() if _MARKER_COLUMNS <= self._collection_columns(n).keys()]

    def _json_value_forms(self, values: list) -> list:
        """The forms of ``values`` to compare with a stored JSON value."""
        return values

    def _json_literal(self, text: str):
        """JSON ``text`` as a literal to compare with a stored JSON value."""
        return ibis.literal(text).cast(self.s_json_type)

    def _json_array_has_null(self, elements):
        return elements.contains(ibis.literal('null').cast(self.s_json_type))

    def collection_names(self, regexp: str = None) -> list:
        """Collections that have a physical table, from the catalog (Mongo parity).

        Catalog-backed, not handle-backed: a freshly connected store must see collections
        written by an earlier process, or store-wide operations such as
        :meth:`~core_10x.ts_store.TsStore.copy_to` would silently copy nothing.
        """
        names = sorted(set(self._catalog_collection_names()))
        if regexp:
            pattern = re.compile(regexp)
            names   = [n for n in names if pattern.match(n)]
        return names

    def collection(self, collection_name: str, trait_dir: dict | None = None, *, create_if_needed: bool = False) -> IbisCollection:
        """Return a collection handle. Physical table is created on first write / index.

        ``trait_dir=None`` → read-only (no storable schema); ``{}`` → writable blob-only.
        ``create_if_needed=True`` (``save`` / schema setup) creates the table and lazily promotes
        ``col_trait_dir`` columns. See :meth:`IbisCollection.extend_trait_dir`.
        """
        if (coll := self._collections.get(collection_name)) is None:
            coll = self._collections[collection_name] = IbisCollection(self, collection_name, trait_dir)
        elif trait_dir is not None:
            # Bundle members (and other late openers): union column-eligible traits.
            coll.extend_trait_dir(trait_dir)
        if create_if_needed:
            self.ensure_table(collection_name)
            self._ensure_columns(collection_name, dict.fromkeys(coll.col_trait_dir), coll.col_trait_dir)
        return coll

    def delete_collection(self, collection_name: str) -> bool:
        """Drop the physical table (if any) and forget any cached handle / column map."""
        if known := collection_name in self._collections or bool(self._collection_columns(collection_name)):
            self._drop_table(collection_name)
            self._forget_collection_columns(collection_name)
            self._collections.pop(collection_name, None)
        return known

    def ensure_table(self, collection_name) -> None:
        """Create the physical table on first need (idempotent; Mongo-like lazy create)."""
        if self._collection_columns(collection_name):
            return
        self._create_table_if_not_exists(collection_name)
        self._forget_collection_columns(collection_name)
        assert self._collection_columns(collection_name), f'failed to create table {collection_name!r}'

    def _index_expr(self, collection_name: str, field: str) -> str | None:
        """SQL index key expression for ``field`` on ``collection_name``, or None if not indexable.

        Default: only physical columns are indexable. Dialects that can index JSON
        paths (e.g. Postgres ``_data->>'field'``) override this.
        """
        return f'"{field}"' if field in self._collection_columns(collection_name) else None

    def _ensure_columns(self, collection_name: str, keys: Iterable, col_trait_dir: dict) -> None:
        """Promote column-eligible fields to real SQL columns when the dialect allows."""
        if not self.s_supports_add_column_if_not_exists:
            return
        cols = self._collection_columns(collection_name)
        for key in keys:
            if key in cols or (trait := col_trait_dir.get(key)) is None:
                continue

            ddl = self.s_ddl_types.get(typ := trait.serialize_to_types(), 'VARCHAR')
            self._execute(f'ALTER TABLE {self._qname(collection_name)} ADD COLUMN IF NOT EXISTS "{key}" {ddl}')
            cols[key] = typ
            self._ibis_table.cache.pop((self, collection_name), None)

    def create_index(self, collection_name: str, name: str, trait_name: str | list[tuple[str, int]], col_trait_dir: dict, **index_args) -> str:
        """Create an index on ``collection_name`` using physical columns.

        Column-eligible traits are promoted first (so ``s_indices`` on first save works before any row write).
        Raises if a field cannot be a real column (JSON-only). Stores that index differently (JSON paths) or cannot index
        at all (schemaless) override this.
        """
        self.ensure_table(collection_name)
        fields = [f for f, _ in trait_name] if isinstance(trait_name, list) else [trait_name]
        # Promote index keys that are column-eligible but not yet ALTERed.
        self._ensure_columns(collection_name, dict.fromkeys(fields), col_trait_dir)

        def _require_expr(field: str) -> str:
            expr = self._index_expr(collection_name, field)
            if expr is None:
                raise ValueError(f'{type(self).__name__} cannot index {field!r} on {collection_name}: not a physical column')
            return expr

        if isinstance(trait_name, list):
            cols = ', '.join(f'{_require_expr(field)} {"DESC" if direction < 0 else "ASC"}' for field, direction in trait_name)
        else:
            cols = _require_expr(trait_name)

        unique      = 'UNIQUE ' if index_args.get('unique') else ''
        phys_idx    = self._physical_index_name(collection_name, name)
        qidx        = f'"{phys_idx.replace(chr(34), chr(34) * 2)}"'
        self._execute(f'CREATE {unique}INDEX IF NOT EXISTS {qidx} ON {self._qname(collection_name)} ({cols})')
        return name

    class Transaction(TsStore.Transaction):
        def __init__(self, store: IbisStore):
            self._nested = store.current_transaction() is not None
            if not self._nested:
                store._execute('BEGIN')
            super().__init__(store)

        def _do_commit(self) -> None:
            if not self._nested:
                self.store._execute('COMMIT')

        def _do_abort(self) -> None:
            if not self._nested:
                try:
                    self.store._execute('ROLLBACK')
                except Exception:
                    pass
                # CREATE TABLE / ALTER may have been rolled back; drop sticky schema cache.
                self.store._forget_all_collection_columns()
