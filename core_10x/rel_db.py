from __future__ import annotations

import importlib
from contextlib import ExitStack, contextmanager
from typing import TYPE_CHECKING, Literal

from core_10x.resource import REL_DB, Resource, ResourceSpec

if TYPE_CHECKING:
    import ibis.expr.types as ir
    import polars as pl


class RelDb(Resource, resource_type = REL_DB):
    """Re-entrant: the outermost ``with`` opens and closes the connection, nested ones share it.

    Instances are cached per URI, so blocks nest even when each gets its own from ``instance_from_uri``.
    On DuckDB any query, a nested block's included, silently cuts off a result still being streamed (``to_pyarrow_batches()``).
    """

    s_instance_kwargs_map   = Resource.s_instance_kwargs_map | {
        Resource.PROTOCOL_TAG: (Resource.PROTOCOL_TAG, None),
    }

    s_batch: ExitStack      = None   #-- closes the connections the current batch() holds

    def __init__(self, uri: str):
        self._uri           = uri
        self._connection    = None
        self._depth         = 0     #-- of nested ``with`` blocks

    @classmethod
    def new_instance(cls, **kwargs) -> RelDb:
        return cls(ResourceSpec(cls, kwargs).uri())

    @staticmethod
    @contextmanager
    def batch():
        """Keeps each connection opened inside it until it ends, so many short ``with`` blocks on a RelDb connect once.

        It opens nothing itself. Nested batches join the outermost one. Process-wide, as the connections are: use it in one thread.
        ``insert()`` raises for a RelDb already used in the batch; a connection the server drops is not reopened before the batch ends.
        """
        if RelDb.s_batch is not None:
            yield
            return

        with ExitStack() as stack:
            RelDb.s_batch = stack
            try:
                yield
            finally:
                RelDb.s_batch = None

    def __enter__(self):
        self.begin_using()
        return self

    def on_enter(self):
        if not self._depth:
            try:
                ibis = importlib.import_module('ibis')
            except ModuleNotFoundError as e:
                raise ModuleNotFoundError('ibis is required for RelDb connections.') from e
            self._connection = ibis.connect(self._uri)
            if RelDb.s_batch is not None:
                self._depth += 1    #-- the batch's own hold
                RelDb.s_batch.callback(self.on_exit)
        self._depth += 1    #-- last: a failed connect is followed by no on_exit()

    def on_exit(self):
        self._depth -= 1
        if not self._depth:
            connection, self._connection = self._connection, None
            connection.disconnect()

    def query(self, table_name: str, _throw: bool = True, **kwargs) -> ir.Table | None:
        """Return an ibis Table for the given table, for further ibis manipulation.

        If the table does not exist, raises TableNotFound when _throw=True (default),
        or returns None when _throw=False.
        """
        if self._connection is None:
            raise RuntimeError('RelDb must be used as a context manager for querying.')
        from ibis.common.exceptions import TableNotFound

        try:
            return self._connection.table(table_name, **kwargs)
        except TableNotFound:
            if _throw:
                raise
            return None

    def insert(self, table_name: str, df: pl.DataFrame, if_exists: Literal['replace', 'append', 'fail'] = 'fail') -> None:
        """Insert a polars DataFrame into a table via Polars ADBC.

        if_exists: 'fail' (default) raises if the table exists;
                   'replace' drops and recreates; 'append' adds rows.
        """
        if self._connection is not None:
            raise RuntimeError('RelDb must not be used as a context manager for insert; call insert() outside the with block and the batch().')
        df.write_database(table_name, self._uri, engine = 'adbc', if_table_exists = if_exists)

    def drop_table(self, table_name: str) -> None:
        if self._connection is None:
            raise RuntimeError('RelDb must be used as a context manager.')
        self._connection.drop_table(table_name)
