"""Daily NSE data-quality monitor.

Fetches one trading day's bhavcopy through nse-warehouse, measures it, compares
the result against this repo's own trailing metrics history, and appends the
record. No exchange data is redistributed -- only derived counts and rates are
committed, which is what keeps this consistent with nse-warehouse's README.

The history file is the baseline. That is why there is no warehouse build in CI
and no second copy of the quality suite: one day's file plus sixty days of
committed numbers is enough to catch a truncated or malformed publish.

Records are keyed on (date, revision): a day NSE republishes with corrections
is re-measured with `--force`, appending a new revision rather than editing the
original. The history is append-only, so a reader takes the highest revision.

Run without a date, it checks every weekday of the last LOOKBACK_DAYS that has
no record yet, not just today. GitHub starts scheduled runs hours late, often
after midnight UTC, and a run that only asked for "today" then skipped the day
it was meant to measure and reported a holiday.

`--gaps` fetches nothing. It prints each weekday that should have a record by now
and does not, so the workflow can open an issue for it.

Exit codes:
    0   healthy, or nothing published (holiday), or already recorded
    1   a check failed -- the workflow opens an issue
    2   bad arguments -- not a data-quality failure, so no issue is filed
    75  source unavailable (EX_TEMPFAIL) -- the later cron run retries
"""

from __future__ import annotations

import json
import statistics
import sys
from datetime import date, timedelta
from pathlib import Path

from nse_warehouse.build import read_zip
from nse_warehouse.fetch import Downloader

METRICS = Path("metrics.jsonl")
DATA = Path("data")
HOLIDAYS = Path("nse_holidays.txt")

LOOKBACK_DAYS = 45      # how far back a dateless run looks for unrecorded weekdays
GAP_AFTER_DAYS = 3      # days a weekday may go unrecorded before it counts as lost
WINDOW = 60             # trailing records used as the baseline
BREADTH_FLOOR = 0.5     # symbol count under this fraction of the median = truncated file
NULL_CLOSE_CEILING = 0.01

EX_TEMPFAIL = 75


def _ohlc_broken(bar) -> bool:
    """Same rule as nse_warehouse.quality.ohlc_consistency, one bar at a time."""
    if bar.high is None or bar.low is None:
        return False
    hi_o = bar.open if bar.open is not None else bar.high
    hi_c = bar.close if bar.close is not None else bar.high
    lo_o = bar.open if bar.open is not None else bar.low
    lo_c = bar.close if bar.close is not None else bar.low
    return bar.high < bar.low or bar.high < max(hi_o, hi_c) or bar.low > min(lo_o, lo_c)


def measure(day: date, bars) -> dict:
    """Derived metrics for one day. Nothing here reproduces a row of source data."""
    n = len(bars)
    moved = [b for b in bars if b.close is not None and b.prev_close]
    return {
        "date": day.isoformat(),
        "rows": n,
        "symbols": len({b.symbol for b in bars}),
        "series": len({b.series for b in bars}),
        "null_close_rate": round(sum(b.close is None for b in bars) / n, 6) if n else 0.0,
        "null_volume_rate": round(sum(b.volume is None for b in bars) / n, 6) if n else 0.0,
        "null_isin_rate": round(sum(b.isin is None for b in bars) / n, 6) if n else 0.0,
        "ohlc_violations": sum(_ohlc_broken(b) for b in bars),
        "zero_volume_with_turnover": sum(
            not b.volume and bool(b.turnover) for b in bars
        ),
        "turnover": round(sum(b.turnover or 0.0 for b in bars), 2),
        "advances": sum(b.close > b.prev_close for b in moved),
        "declines": sum(b.close < b.prev_close for b in moved),
    }


def compare(current: dict, history: list[dict]) -> list[str]:
    """Failure descriptions. Empty list means healthy."""
    failures = []
    if current["rows"] == 0:
        failures.append("NSE published a file that parsed to zero equity rows")
    if current["ohlc_violations"]:
        failures.append(f"{current['ohlc_violations']} bars violate OHLC bounds")
    if current["null_close_rate"] > NULL_CLOSE_CEILING:
        failures.append(
            f"null close rate {current['null_close_rate']:.2%} exceeds "
            f"{NULL_CLOSE_CEILING:.0%}"
        )

    # ponytail: trailing median only. PSI/KS on the return distribution if a
    # subtler drift than "the file is half missing" ever turns out to matter.
    baseline = [h["symbols"] for h in history[-WINDOW:] if h.get("symbols")]
    if len(baseline) >= 5:
        median = statistics.median(baseline)
        if current["symbols"] < median * BREADTH_FLOOR:
            failures.append(
                f"symbol count {current['symbols']} is below half the trailing "
                f"median of {median:.0f} -- likely a truncated file"
            )
    return failures


def _history(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def _pending_days(history: list[dict], today: date) -> list[date]:
    """Weekdays up to today with no record, oldest first.

    Holidays never get a record, so they are asked for again until they leave
    the window. That is a handful of 404s per run, and it means a day is only
    given up on after weeks of NSE having nothing for it.
    """
    recorded = {h["date"] for h in history}
    days = (today - timedelta(days=n) for n in range(LOOKBACK_DAYS, -1, -1))
    return [d for d in days if d.weekday() < 5 and d.isoformat() not in recorded]


def _holidays(path: Path) -> set[str]:
    lines = (line.strip() for line in path.read_text(encoding="utf-8").splitlines())
    # fromisoformat so that a typo stops the run instead of hiding a lost day.
    return {
        date.fromisoformat(line.split()[0]).isoformat()
        for line in lines
        if line and not line.startswith("#")
    }


def _gaps(history: list[dict], holidays: set[str], today: date) -> list[date]:
    """Weekdays that are neither recorded nor holidays and are at least GAP_AFTER_DAYS old.

    Counts from the first record, not from LOOKBACK_DAYS ago: a day that leaves
    the retry window is still lost, and must not look recovered.
    """
    if not history:
        return []
    known = {h["date"] for h in history} | holidays
    first = date.fromisoformat(min(h["date"] for h in history))
    span = (today - timedelta(days=GAP_AFTER_DAYS) - first).days
    days = (first + timedelta(days=n) for n in range(span + 1))
    return [d for d in days if d.weekday() < 5 and d.isoformat() not in known]


def _check_day(downloader: Downloader, day: date, history: list[dict]) -> int:
    """Measure and record one day. Appends the record to history as well."""
    try:
        path = downloader.fetch_day(day)
    except Exception as exc:  # network refusal, rate limit, exhausted retries
        print(f"{day}: source unavailable -- {exc}")
        return EX_TEMPFAIL

    if path is None:
        print(f"{day}: nothing published (holiday, or not out yet)")
        return 0

    record = measure(day, read_zip(path))
    record["revision"] = sum(h["date"] == day.isoformat() for h in history)
    # Only earlier days are baseline. Sorted because a day recorded late sits
    # after newer ones in the file.
    earlier = sorted(
        (h for h in history if h["date"] < day.isoformat()), key=lambda h: h["date"]
    )
    failures = compare(record, earlier)
    record["failures"] = failures

    # Written before the failure is reported, so a failing check still leaves a
    # committed record of itself. The metrics and the alert are independent.
    with METRICS.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record) + "\n")
    history.append(record)

    print(json.dumps(record, indent=2))
    for failure in failures:
        print(f"FAIL: {day}: {failure}")
    return 1 if failures else 0


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv == ["--gaps"]:
        for day in _gaps(_history(METRICS), _holidays(HOLIDAYS), date.today()):
            print(f"{day} {day:%a}")
        return 0
    force = "--force" in argv
    argv = [a for a in argv if a != "--force"]
    try:
        requested = date.fromisoformat(argv[0]) if argv else None
    except ValueError:
        # Bad input is not a data-quality failure. Exiting 2 keeps it out of the
        # issue tracker and lands it in the workflow's unexpected-exit guard.
        print(f"usage: monitor.py [YYYY-MM-DD] [--force] | --gaps  (got {argv[0]!r})")
        return 2
    if force and requested is None:
        print("usage: --force needs a date: monitor.py YYYY-MM-DD --force")
        return 2

    history = _history(METRICS)
    if requested is None:
        days = _pending_days(history, date.today())
        if not days:
            print("nothing to do: every recent weekday is already recorded")
            return 0
    elif not force and any(h["date"] == requested.isoformat() for h in history):
        # Use --force to re-measure a day NSE has since republished.
        print(f"{requested}: already recorded (--force to re-measure)")
        return 0
    else:
        days = [requested]

    downloader = Downloader(DATA)
    if force:
        # A corrected republish has to be re-downloaded; fetch_day returns the
        # cached ZIP otherwise and would just re-measure the stale file.
        downloader.path_for(requested).unlink(missing_ok=True)

    codes = [_check_day(downloader, day, history) for day in days]
    # A failed check outranks an outage: it is recorded, so no later run would
    # report it, whereas an unavailable day stays pending and is retried.
    if 1 in codes:
        return 1
    return EX_TEMPFAIL if EX_TEMPFAIL in codes else 0


if __name__ == "__main__":
    raise SystemExit(main())
