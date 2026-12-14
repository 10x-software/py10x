"""BbgMdReader with blp.bdh replaced: no Bloomberg session is needed, only the optional `bbg` extra (xbbg + blpapi)."""

import pytest
from core_10x.testlib.strict import need
from xxfin.bbg.bbg_base_md_adapters import BbgMdAdapter
from xxfin.bbg.bbg_md_reader import BbgMdReader
from xxfin.md_source import MdProvider
from xxfin.unit_tests.test_md_source import md_date, md_db, sofr_5y  #-- md_date and md_db are fixtures


def _bbg_dependencies_available() -> bool:
    try:
        import blpapi
        import xbbg
        return True
    except ImportError:
        return False


@pytest.fixture
def bdh(monkeypatch):
    """Replaces blp.bdh with one that serves `answers`: {(ticker, date): PX_LAST}; no entry gives an empty frame."""
    need(_bbg_dependencies_available(), 'xbbg/blpapi not installed (optional `bbg` extra)')
    import pandas as pd
    from xbbg import blp

    answers = {}

    def _bdh(tickers, flds = None, start_date = None, end_date = None, **kwargs):
        assert (flds, start_date) == ('PX_LAST', end_date)
        key = (tickers, start_date)
        return pd.DataFrame({'PX_LAST': [answers[key]]}) if key in answers else pd.DataFrame()

    monkeypatch.setattr(blp, 'bdh', _bdh)
    return answers


def test_fetch_gives_the_record_of_px_last(bdh, md_date):  # noqa: F811
    bdh[('USOSFR5 Curncy', md_date)] = 3.84
    assert BbgMdReader().fetch('USOSFR5 Curncy', md_date) == dict(PX_LAST = 3.84)


def test_fetch_gives_none_for_an_empty_answer_and_for_a_nan(bdh, md_date):  # noqa: F811
    assert BbgMdReader().fetch('USOSFR5 Curncy', md_date) is None

    bdh[('USOSFR5 Curncy', md_date)] = float('nan')
    assert BbgMdReader().fetch('USOSFR5 Curncy', md_date) is None


def test_fetch_refuses_a_snapshot_value(bdh, md_date):  # noqa: F811
    with pytest.raises(AssertionError, match = 'carries its pricing source'):
        BbgMdReader().fetch('USOSFR5 Curncy', md_date, 'CMPL')


def test_a_provider_with_the_reader_fills_a_quote(bdh, md_db, md_date):  # noqa: F811
    bdh[('USOSFR5 Curncy', md_date)] = 3.84

    provider = MdProvider(
        name            = 'Test BBG Live',
        adapter_base    = BbgMdAdapter,
        reader          = BbgMdReader(),
        snapshots       = dict(CLOSE = None),
        _update         = True,
    )

    q = sofr_5y()
    assert provider.ingest(q, md_date, 'CLOSE') == []
    assert q.quote == 0.0384
