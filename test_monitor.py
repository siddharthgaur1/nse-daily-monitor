"""One runnable check: python test_monitor.py"""

import json
import tempfile
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import monitor
from monitor import _gaps, _holidays, _ohlc_broken, _pending_days, compare, measure


def bar(**kw):
    base = dict(symbol="ACME", series="EQ", isin="INE000A01001", open=100.0, high=110.0,
                low=95.0, close=105.0, last=105.0, prev_close=100.0, volume=1000,
                turnover=105000.0, trades=50)
    return SimpleNamespace(**{**base, **kw})


def test_ohlc():
    assert not _ohlc_broken(bar())
    assert _ohlc_broken(bar(high=90.0))            # high below low
    assert _ohlc_broken(bar(high=104.0))           # high below close
    assert _ohlc_broken(bar(low=101.0))            # low above open
    assert not _ohlc_broken(bar(high=None))        # missing bounds are not violations
    assert not _ohlc_broken(bar(open=None, close=None))


def test_measure():
    m = measure(date(2026, 8, 19), [bar(), bar(symbol="B", close=99.0), bar(symbol="C", close=None)])
    assert m["rows"] == 3 and m["symbols"] == 3
    assert m["advances"] == 1 and m["declines"] == 1   # the null close counts as neither
    assert m["null_close_rate"] == round(1 / 3, 6)


def test_compare():
    history = [{"date": "x", "symbols": 2000} for _ in range(10)]
    full = measure(date(2026, 8, 19), [bar(symbol=f"S{i}") for i in range(1900)])
    thin = measure(date(2026, 8, 19), [bar(symbol=f"S{i}") for i in range(400)])

    assert compare(full, history) == []
    assert any("truncated" in f for f in compare(thin, history))
    assert compare(thin, history[:3]) == []   # too little history to judge breadth
    assert compare(thin, []) == []

    assert any("OHLC" in f for f in compare(measure(date(2026, 8, 19), [bar(high=90.0)]), []))
    assert any("zero equity rows" in f for f in compare(measure(date(2026, 8, 19), []), []))


def test_exit_codes():
    """An outage is not a data failure, and bad input is neither."""
    class Unreachable:
        def __init__(self, root):
            pass

        def fetch_day(self, day):
            raise RuntimeError("connection reset by peer")

    original = monitor.Downloader
    monitor.Downloader = Unreachable
    try:
        # A far-future date is absent from any history, so this reaches the fetch.
        assert monitor.main(["2099-01-04"]) == 75
    finally:
        monitor.Downloader = original

    assert monitor.main(["notadate"]) == 2
    assert monitor.main(["--force"]) == 2


def test_late_run_records_the_day_it_missed():
    """Monday's run starting on Tuesday morning must still record Monday."""
    class Tuesday(date):
        @classmethod
        def today(cls):
            return date(2026, 12, 8)

    class Archive:
        down = set()

        def __init__(self, root):
            pass

        def fetch_day(self, day):
            if day in self.down:
                raise RuntimeError("connection reset by peer")
            return None if day == date(2026, 12, 8) else "zip"   # Tuesday is not out yet

    pending = _pending_days([{"date": "2026-12-04"}], date(2026, 12, 8))
    assert pending[-2:] == [date(2026, 12, 7), date(2026, 12, 8)]
    assert date(2026, 12, 4) not in pending and all(d.weekday() < 5 for d in pending)

    saved = {k: getattr(monitor, k) for k in ("date", "Downloader", "read_zip", "METRICS", "LOOKBACK_DAYS")}
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "metrics.jsonl"
        path.write_text(json.dumps({"date": "2026-12-04", "symbols": 1}) + "\n")
        broken = {"on": False}
        try:
            monitor.date, monitor.Downloader, monitor.METRICS = Tuesday, Archive, path
            monitor.LOOKBACK_DAYS = 6
            monitor.read_zip = lambda _: [bar(high=90.0) if broken["on"] else bar()]

            def dates():
                return [json.loads(line)["date"] for line in path.read_text().splitlines()]

            # One day unreachable: the rest are recorded and it stays pending.
            Archive.down = {date(2026, 12, 3)}
            assert monitor.main([]) == 75
            assert dates() == ["2026-12-04", "2026-12-02", "2026-12-07"]

            # Next run picks it up; a failed check is reported once, not twice.
            Archive.down, broken["on"] = set(), True
            assert monitor.main([]) == 1
            assert dates()[-1] == "2026-12-03"
            assert monitor.main([]) == 0
            assert len(dates()) == 4
        finally:
            for key, value in saved.items():
                setattr(monitor, key, value)


def test_gaps():
    """Only a day that should have a record by now is reported, and it stays reported."""
    history = [{"date": d} for d in ("2026-12-01", "2026-12-04", "2026-12-08")]
    holidays = {"2026-12-02"}
    # Thursday the 3rd is lost. Monday the 7th is still within three days.
    assert _gaps(history, holidays, date(2026, 12, 9)) == [date(2026, 12, 3)]
    assert _gaps(history, holidays, date(2026, 12, 10)) == [date(2026, 12, 3), date(2026, 12, 7)]
    # Months later it has left the retry window but is still lost.
    assert _gaps(history, holidays, date(2027, 6, 1))[0] == date(2026, 12, 3)
    assert _gaps([], holidays, date(2026, 12, 9)) == []


def test_holiday_file():
    """Every date parses and is a weekday, and none is a day NSE published for."""
    holidays = _holidays(monitor.HOLIDAYS)
    assert holidays and all(date.fromisoformat(d).weekday() < 5 for d in holidays)
    assert not holidays & {h["date"] for h in monitor._history(monitor.METRICS)}


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_"):
            fn()
            print(f"ok  {name}")
