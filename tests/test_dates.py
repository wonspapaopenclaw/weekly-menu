"""Regression tests for date parsing + weekday mapping. Run:  python tests/test_dates.py"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from ocr import _parse_day_offset, _parse_explicit_date, monday_of_today

CASES = [
    # (raw, year_hint, expected)
    ("2026-12-25", 2026, "2026-12-25"),   # dashed ISO — the bug that dropped 금요일
    ("2026/12/25", 2026, "2026-12-25"),
    ("2026.12.25", 2026, "2026-12-25"),
    ("12/25", 2026, "2026-12-25"),
    ("12-25", 2026, "2026-12-25"),
    ("12.25", 2026, "2026-12-25"),
    ("20261225", 2026, "2026-12-25"),
    ("2026-2-3", 2026, "2026-02-03"),
    ("12/32", 2026, None),                # invalid day
    ("", 2026, None),
    (None, 2026, None),
    ("2026년 12월 25일", 2026, None),      # unsupported -> unplaced, user fixes
]
for raw, yh, want in CASES:
    got = _parse_explicit_date(raw, yh)
    assert got == want, f"_parse_explicit_date({raw!r}) = {got!r}, want {want!r}"

DAY_CASES = [
    ("월", 0), ("일", 6), ("수요일", 2), ("12/23 (수)", 2), ("", None), ("xyz", None),
]
for raw, want in DAY_CASES:
    got = _parse_day_offset(raw)
    assert got == want, f"_parse_day_offset({raw!r}) = {got!r}, want {want!r}"

# monday_of_today is this week's Monday, weekday()==0
import datetime

m = datetime.date.fromisoformat(monday_of_today())
assert m.weekday() == 0, f"monday_of_today -> {m}"

print(f"OK: {len(CASES)} date cases + {len(DAY_CASES)} day cases + monday_of_today")
