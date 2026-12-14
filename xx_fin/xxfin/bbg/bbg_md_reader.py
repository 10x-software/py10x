from __future__ import annotations

import math
from datetime import date

from core_10x.traitable import T

from xxfin.md_source import MdReader


class BbgMdReader(MdReader):
    """Reads from Bloomberg itself through xbbg (the optional `bbg` extra); the machine needs a Bloomberg session."""

    field: str = T('PX_LAST')   // 'the BBG field a record holds'

    def fetch(self, ticker: str, md_date: date, snapshot_value = None) -> dict:
        """
        The ticker's value of field on md_date as the record {field: value}; None if Bloomberg gives no value.
        snapshot_value must be None: a BBG ticker carries its pricing source.
        """
        from xbbg import blp    #-- optional, the `bbg` extra

        if snapshot_value is not None:
            raise AssertionError(f'{ticker}: a BBG ticker carries its pricing source, snapshot_value = {snapshot_value}')

        field   = self.field
        df      = blp.bdh(ticker, field, start_date = md_date, end_date = md_date)
        if df.empty:
            return None

        value = float(df.iloc[0, 0])
        return None if math.isnan(value) else {field: value}
