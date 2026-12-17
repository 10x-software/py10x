from __future__ import annotations

import json
from typing import TYPE_CHECKING

import duckdb
import ibis
import ibis.expr.datatypes as ibis_dtypes
from core_10x.ts_store import TsDuplicateKeyError

from infra_10x.ibis_store import (
    _DATA,
    _ID,
    _REV,
    IbisStore,
)

if TYPE_CHECKING:
    from collections.abc import Iterable
    from datetime import datetime


@ibis.udf.scalar.builtin(name = 'json')
def _duckdb_json(text: ibis_dtypes.JSON) -> ibis_dtypes.JSON:
    """DuckDB's ``json()``: parses JSON text and writes it back the way DuckDB writes JSON."""


class DuckDbStore(IbisStore, resource_name = 'DUCK_DB'):
    """In-memory DuckDB-backed store for testing."""

    s_with_auth                         = False
    s_supports_add_column_if_not_exists = True
    s_stale_schema_errors               = (duckdb.CatalogException, duckdb.BinderException)

    def __init__(self, hostname = None, dbname = None, username = None, password = None, **kwargs):
        super().__init__(hostname = hostname, dbname = dbname, username = username, password = password, **kwargs)
        if self.username is None:
            self.username = 'test_user'

    def _ibis_connect(self):
        # In-memory DuckDB; ignores host/credentials
        return ibis.duckdb.connect()

    def _execute(self, sql: str, params: list = ()) -> list[tuple]:
        return self._con.execute(sql, params).fetchall()

    def _create_table_if_not_exists(self, collection_name: str) -> None:
        # _data is always present and NOT NULL; empty blob is stored as '{}'.
        self._con.execute(
            f'CREATE TABLE IF NOT EXISTS {self._qname(collection_name)} ({_ID} VARCHAR PRIMARY KEY, {_REV} INTEGER NOT NULL, {_DATA} VARCHAR NOT NULL)'
        )

    def _drop_table(self, collection_name: str) -> None:
        self._con.execute(f'DROP TABLE IF EXISTS {self._qname(collection_name)}')

    def _insert_sql(
        self,
        collection_name: str,
        *,
        overwrite: bool,
        column_names: Iterable[str],
        column_value_sqls: list[str],
        data_sql: str = '?',
    ) -> str:
        verb = 'INSERT OR REPLACE' if overwrite else 'INSERT'
        # Materialize once: may be a dict (keys) or other one-shot iterable.
        col_names = list(column_names)
        assert len(col_names) == len(column_value_sqls), (
            f'_insert_sql: column_names ({len(col_names)}) and column_value_sqls ({len(column_value_sqls)}) length mismatch'
        )
        cols        = [_ID, _REV, *col_names, _DATA]
        value_exprs = ['?', '?', *column_value_sqls, data_sql]
        # Column names are Python identifiers; quote non-system cols for SQL keywords (e.g. by).
        col_sql     = ', '.join(c if c in (_ID, _REV, _DATA) else f'"{c}"' for c in cols)
        values_sql  = ', '.join(value_exprs)
        return f'{verb} INTO {self._qname(collection_name)} ({col_sql}) VALUES ({values_sql}) RETURNING {col_sql}'

    def _handle_insert_error(self, exc: BaseException, collection_name: str, id_val: str) -> None:
        if isinstance(exc, duckdb.ConstraintException):
            raise TsDuplicateKeyError(collection_name, {_ID: id_val}) from exc
        raise exc

    def _server_time_col_sql_expr(self) -> str:
        # Server clock as a native (naive) TIMESTAMP for a real column.
        return 'CAST(current_timestamp AS TIMESTAMP)'

    def _server_time_sql_expr(self) -> str:
        # Server clock in JSON; ISO-like string for datetime_trait round-trip.
        return f"strftime({self._server_time_col_sql_expr()}, '%Y-%m-%dT%H:%M:%S.%f')"

    def _json_field_text_sql(self, field: str) -> str:
        return f"json_extract_string({_DATA}, '$.{field}')"

    def _auth_user_sql_expr(self) -> str:
        # DuckDB current_user is the engine role ('duckdb'), not Resource username — bind app identity.
        return '?'

    def _auth_user_sql_params(self) -> list:
        return [self.auth_user()]

    def _json_ts_merge_sql(self, obj_parts: list[str]) -> str:
        merge = f'json_object({", ".join(obj_parts)})'
        return f'json_merge_patch(CAST(? AS JSON), {merge})'

    def _decode_data(self, val) -> dict:
        # VARCHAR JSON text cell → dict for the shared _decode_row path.
        return json.loads(val) if val else {}

    def _json_value_forms(self, values: list) -> list:
        # DuckDB compares JSON as text, so 10 would not match a stored 10.0, as it does in Mongo and in jsonb.
        whole = lambda v: isinstance(v, (int, float)) and not isinstance(v, bool) and float(v).is_integer()
        return [form for v in values for form in ((int(v), float(v)) if whole(v) else (v,))]

    def _json_literal(self, text: str):
        # DuckDB compares JSON as text and writes é, 1e-07 and \x1f unlike Python: rewrite the literal with DuckDB's writer.
        return _duckdb_json(super()._json_literal(text))

    def _json_array_has_null(self, elements):
        # DuckDB reads a JSON null element as SQL NULL, which contains() cannot find.
        return elements.filter(lambda element: element.isnull()).length() > 0

    @classmethod
    def standard_key(cls, *args, username = None, **kwargs) -> tuple:
        return super().standard_key(*args, **kwargs)

    @classmethod
    def is_running_with_auth(cls, host_name: str, port: int = None) -> tuple:
        return True, cls.s_with_auth

    def auth_user(self) -> str | None:
        return self.username

    def server_time(self) -> datetime:
        return self._con.execute(f'SELECT {self._server_time_col_sql_expr()}').fetchone()[0].replace(tzinfo = None)
