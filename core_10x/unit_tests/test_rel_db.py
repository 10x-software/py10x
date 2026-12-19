import sys

import polars as pl
import pytest
from core_10x.rel_db import RelDb
from core_10x.testlib.fixtures import temp_duck_db_uri


def test_rel_db_spec_from_uri_roundtrips_windows_path():
    # duckdb://C://... (drive letter as netloc) must roundtrip on every platform
    # so CI catches parse_uri / uri() regressions before they reach Windows runners.
    uri = 'duckdb://C://Users/foo/test.db'
    assert RelDb.spec_from_uri(uri).uri() == uri


def test_rel_db_spec_from_uri_parses_uri_components():
    spec = RelDb.spec_from_uri('pgtest://user:pass@localhost:5432/test_db')

    assert spec.resource_class is RelDb
    assert spec.kwargs[RelDb.PROTOCOL_TAG] == 'pgtest'
    assert spec.kwargs[RelDb.HOSTNAME_TAG] == 'localhost'
    assert spec.kwargs[RelDb.DBNAME_TAG] == 'test_db'
    assert spec.kwargs[RelDb.USERNAME_TAG] == 'user'
    assert spec.kwargs[RelDb.PASSWORD_TAG] == 'pass'
    assert spec.kwargs[RelDb.PORT_TAG] == 5432
    assert spec.uri() == 'pgtest://user:pass@localhost:5432/test_db'


@pytest.fixture
def temp_duckdb(temp_duck_db_uri):  # noqa: F811
    return RelDb.instance_from_uri(temp_duck_db_uri)


def test_rel_db_query_and_insert(temp_duckdb):
    source_df = pl.DataFrame({'a': [1, 2, 3], 'b': ['x', 'y', 'z']})

    db = temp_duckdb

    db.insert('test_data', source_df)

    # Verify in a fresh connection that the ADBC write was persisted.
    with db:
        result_df = db.query('test_data').to_polars()

    assert result_df.equals(source_df)


def test_rel_db_query_returns_none_for_missing_table(temp_duckdb):
    db = temp_duckdb
    with db:
        result = db.query('nonexistent_table', _throw = False)
    assert result is None


def test_rel_db_insert_replace(temp_duckdb):
    db              = temp_duckdb
    original_df     = pl.DataFrame({'a': [1, 2, 3], 'b': ['x', 'y', 'z']})
    replacement_df  = pl.DataFrame({'a': [10, 20], 'b': ['p', 'q']})

    db.insert('test_data', original_df)
    db.insert('test_data', replacement_df, if_exists = 'replace')
    with db:
        result_df = db.query('test_data').to_polars()

    assert result_df.equals(replacement_df)


def test_rel_db_insert_append(temp_duckdb):
    db          = temp_duckdb
    first_df    = pl.DataFrame({'a': [1, 2], 'b': ['x', 'y']})
    second_df   = pl.DataFrame({'a': [3, 4], 'b': ['z', 'w']})

    db.insert('test_data', first_df)
    db.insert('test_data', second_df, if_exists = 'append')
    with db:
        result_df = db.query('test_data').to_polars()

    expected_df = pl.concat([first_df, second_df])
    assert result_df.equals(expected_df)


def test_rel_db_drop_table(temp_duckdb):
    db = temp_duckdb
    df = pl.DataFrame({'a': [1, 2, 3]})

    # Insert via ADBC in one block, drop via ibis in the next; DuckDB requires
    # the ADBC connection to be closed before ibis can observe the committed table.
    db.insert('test_data', df)
    with db:
        db.drop_table('test_data')
    with db:
        result = db.query('test_data', _throw = False)

    assert result is None


def test_rel_db_query_raises_without_context_manager(temp_duckdb):
    db = temp_duckdb
    with pytest.raises(RuntimeError, match = 'context manager'):
        db.query('prices')


def test_rel_db_insert_raises_with_context_manager(temp_duckdb):
    db = temp_duckdb
    df = pl.DataFrame({'a': [1]})
    with pytest.raises(RuntimeError, match = 'context manager'), db:
        db.insert('test_data', df)


def test_rel_db_drop_table_raises_without_context_manager(temp_duckdb):
    db = temp_duckdb
    with pytest.raises(RuntimeError, match = 'context manager'):
        db.drop_table('prices')


def test_rel_db_instance_from_uri(temp_duckdb):
    source_df = pl.DataFrame({'val': [42]})

    db = temp_duckdb
    db.insert('t', source_df)

    db2 = RelDb.instance_from_uri(db._uri)
    with db2:
        result_df = db2.query('t').to_polars()

    assert result_df.equals(source_df)


def test_rel_db_connection_closed_after_context_exit(temp_duckdb):
    db = temp_duckdb
    with db:
        pass
    # After exit, _connection must be cleaned up.
    assert db._connection is None


def test_rel_db_nested_blocks_share_the_outermost_connection(temp_duckdb):
    db = temp_duckdb
    with db:
        connection = db._connection
        with RelDb.instance_from_uri(db._uri) as inner:
            assert inner is db
            assert inner._connection is connection
            assert inner.query('prices').count().to_pyarrow().as_py() == 2

        assert db._connection is connection
        assert db.query('prices').count().to_pyarrow().as_py() == 2

    assert db._connection is None


def test_rel_db_nested_block_that_raises_keeps_the_outer_connection(temp_duckdb):
    db = temp_duckdb
    with db:
        with pytest.raises(ValueError, match = 'inner'), db:
            raise ValueError('inner')

        assert db.query('prices').count().to_pyarrow().as_py() == 2

    assert db._connection is None


def test_rel_db_insert_raises_after_a_nested_block(temp_duckdb):
    db = temp_duckdb
    with db:
        with db:
            pass
        with pytest.raises(RuntimeError, match = 'context manager'):
            db.insert('test_data', pl.DataFrame({'a': [1]}))


def test_rel_db_reconnects_after_a_failed_connect(temp_duckdb, monkeypatch):
    import ibis

    def refuse(uri):
        raise ConnectionError('refused')

    db = temp_duckdb
    with monkeypatch.context() as m:
        m.setattr(ibis, 'connect', refuse)
        with pytest.raises(ConnectionError, match = 'refused'):
            db.on_enter()

    with db:
        assert db.query('prices').count().to_pyarrow().as_py() == 2

    assert db._connection is None


def test_rel_db_batch_keeps_the_connection_between_blocks(temp_duckdb):
    db = temp_duckdb
    with RelDb.batch():
        assert db._connection is None   #-- opens nothing itself
        with db:
            connection = db._connection
        with RelDb.batch(), db:         #-- joins the outer batch
            assert db._connection is connection
        assert db._connection is connection

        with pytest.raises(RuntimeError, match = 'context manager'):
            db.insert('test_data', pl.DataFrame({'a': [1]}))

    assert db._connection is None
    db.insert('test_data', pl.DataFrame({'a': [1]}))
    with db:
        assert db._connection is not connection
    assert db._connection is None


def test_rel_db_batch_closes_its_connections_when_it_raises(temp_duckdb):
    db = temp_duckdb
    with pytest.raises(ValueError, match = 'stop'), RelDb.batch():
        with db:
            pass
        raise ValueError('stop')

    assert db._connection is None
    assert RelDb.s_batch is None


def test_rel_db_batch_leaves_a_connection_opened_before_it(temp_duckdb):
    db = temp_duckdb
    with db:
        with RelDb.batch(), db:
            pass
        assert db.query('prices').count().to_pyarrow().as_py() == 2

    assert db._connection is None
