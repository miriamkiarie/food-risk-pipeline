from datetime import UTC, datetime, timedelta

import pandas as pd
import pytest

from foodrisk.quality.contracts import Column, Contract, validate
from foodrisk.quality.freshness import check_freshness

C = Contract("t", (Column("id", "str"), Column("price", "float", min=0.01, max=1000),
                   Column("n", "int", nullable=True), Column("kind", "str", allowed=("a", "b"))), unique=("id",))


def test_good_and_bad_rows_are_split_with_reasons_and_nothing_lost():
    df = pd.DataFrame({"id": ["1", "2", "3", "3", "4", None],
                       "price": [5.0, -1.0, 7.0, 8.0, "abc", 2.0],
                       "n": [1, 2, 2.5, None, 1, 1], "kind": ["a", "a", "z", "a", "a", "a"]})
    v = validate(df, C)
    assert v.n_good + v.n_bad == len(df)
    # row 2 (index 2) is bad, but the second "3" (index 3) is a valid copy and is kept
    assert v.good["id"].tolist() == ["1", "3"]
    reasons = v.quarantined["_reason"].to_dict()
    assert reasons == {1: "price: below 0.01", 2: "n: not a whole number",
                       4: "price: not a number", 5: "id: missing"}


def test_duplicate_key_keeps_first_only():
    df = pd.DataFrame({"id": ["x", "x"], "price": [1.0, 1.0], "n": [1, 1], "kind": ["a", "a"]})
    v = validate(df, C)
    assert v.n_good == 1 and v.quarantined["_reason"].iloc[0] == "id: duplicate"


def test_missing_column_is_an_error_not_a_silent_pass():
    with pytest.raises(ValueError):
        validate(pd.DataFrame({"id": ["1"]}), C)


NOW = datetime(2026, 12, 17, 12, tzinfo=UTC)


def test_freshness_fresh_stale_unknown():
    lim = timedelta(hours=24)
    assert check_freshness(NOW - timedelta(hours=3), lim, NOW)["status"] == "fresh"
    assert check_freshness(NOW - timedelta(hours=30), lim, NOW)["status"] == "stale"
    assert check_freshness(None, lim, NOW)["status"] == "unknown"
    assert check_freshness(NOW - timedelta(hours=24), lim, NOW)["status"] == "fresh"  # exactly at limit


def test_freshness_rejects_naive_times():
    with pytest.raises(ValueError):
        check_freshness(datetime(2026, 1, 1), timedelta(hours=1), NOW)
