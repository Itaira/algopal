"""Walk-forward splitting: rolling in-sample / out-of-sample windows over a DatetimeIndex."""
from __future__ import annotations

import pandas as pd


def split(index: pd.DatetimeIndex, train_years: int = 3, test_years: int = 1) -> list[tuple[slice, slice]]:
    """Return (train_slice, test_slice) pairs of positional slices, rolled by test_years."""
    idx = pd.DatetimeIndex(index)
    if len(idx) == 0:
        return []
    folds = []
    start = idx[0]
    while True:
        train_end = start + pd.DateOffset(years=train_years)
        test_end = train_end + pd.DateOffset(years=test_years)
        if train_end > idx[-1]:
            break
        tr = slice(idx.searchsorted(start), idx.searchsorted(train_end))
        te = slice(idx.searchsorted(train_end), idx.searchsorted(test_end))
        if te.stop - te.start < 20:
            break
        folds.append((tr, te))
        start = start + pd.DateOffset(years=test_years)
    return folds
