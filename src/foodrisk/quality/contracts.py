"""Data contracts: say what a valid row looks like, split good rows from bad, keep the reason."""

from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd


@dataclass(frozen=True)
class Column:
    name: str
    kind: str  # "str", "float", "int", "datetime"
    nullable: bool = False
    min: float | None = None
    max: float | None = None
    allowed: tuple | None = None


@dataclass(frozen=True)
class Contract:
    name: str
    columns: tuple[Column, ...]
    unique: tuple[str, ...] = field(default_factory=tuple)


@dataclass
class Validation:
    good: pd.DataFrame
    quarantined: pd.DataFrame  # original rows plus a _reason column

    @property
    def n_good(self) -> int:
        return len(self.good)

    @property
    def n_bad(self) -> int:
        return len(self.quarantined)


def _numeric(s: pd.Series) -> pd.Series:
    return pd.to_numeric(s, errors="coerce")


def validate(df: pd.DataFrame, contract: Contract) -> Validation:
    """Every row is either good or quarantined with the FIRST reason it failed. Nothing is dropped
    silently: len(good) + len(quarantined) == len(df)."""
    missing = [c.name for c in contract.columns if c.name not in df.columns]
    if missing:
        raise ValueError(f"{contract.name}: missing columns {missing}")
    reason = pd.Series("", index=df.index, dtype=object)

    def flag(mask: pd.Series, text: str) -> None:
        mask = mask & (reason == "")
        reason[mask] = text

    for col in contract.columns:
        s = df[col.name]
        null = s.isna() | (s.astype(str).str.strip() == "")
        if not col.nullable:
            flag(null, f"{col.name}: missing")
        if col.kind in ("float", "int"):
            num = _numeric(s)
            flag(~null & num.isna(), f"{col.name}: not a number")
            if col.kind == "int":
                flag(num.notna() & (num % 1 != 0), f"{col.name}: not a whole number")
            if col.min is not None:
                flag(num.notna() & (num < col.min), f"{col.name}: below {col.min}")
            if col.max is not None:
                flag(num.notna() & (num > col.max), f"{col.name}: above {col.max}")
        elif col.kind == "datetime":
            flag(~null & pd.to_datetime(s, errors="coerce", utc=True).isna(), f"{col.name}: not a date")
        if col.allowed is not None:
            flag(~null & ~s.isin(col.allowed), f"{col.name}: value not allowed")
    for key in contract.unique:
        # a duplicate is judged only among rows that passed every other check, so a broken first
        # copy cannot cause a valid later copy to be rejected
        ok = reason == ""
        dup = pd.Series(False, index=df.index)
        dup[ok] = df[ok].duplicated(subset=[key], keep="first")
        flag(dup, f"{key}: duplicate")
    bad = reason != ""
    q = df[bad].copy()
    q["_reason"] = reason[bad]
    return Validation(good=df[~bad].copy(), quarantined=q)
