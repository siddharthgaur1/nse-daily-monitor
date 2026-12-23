# nse-daily-monitor

[![Portfolio](https://img.shields.io/badge/↩-siddharthgaur1-111827?style=flat-square)](https://github.com/siddharthgaur1)
[![daily-check](https://github.com/siddharthgaur1/nse-daily-monitor/actions/workflows/daily.yml/badge.svg)](https://github.com/siddharthgaur1/nse-daily-monitor/actions/workflows/daily.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

A daily data-quality check on the NSE equity bhavcopy, running on a schedule
since August 2026.

**Last record:** 2026-12-22 · [run history](../../actions)

That date is rewritten by the pipeline itself on every commit. A dead schedule
is silent by construction, so if this is more than a few days stale the cron has
stopped and nothing will have said so.

Every weekday it fetches the file for each recent day it has no record of yet,
normally just that day's, through
[nse-warehouse](https://github.com/siddharthgaur1/nse-warehouse), measures it,
compares the measurements against the trailing sixty records of its own history,
and appends a record to `metrics.jsonl`. When a check fails it opens an issue
against this repository with the failing assertion.

**No exchange data is redistributed.** `metrics.jsonl` holds derived counts and
rates only -- row and symbol totals, null rates, bound-violation counts, breadth
-- never a reconstructable quote. That is a deliberate constraint inherited from
nse-warehouse, not an oversight.

![Equity rows per daily record, 2026-07-08 to 2026-09-11, every check passing](docs/check-history.png)

*Equity rows per record in `metrics.jsonl` (derived counts only; shaded = seeded backfill), as of 2026-09-11. Regenerate: `python scripts/make_readme_chart.py`.*

## What it checks

| Check | Fails when |
|---|---|
| Publish integrity | NSE served a file that parsed to zero equity rows |
| OHLC bounds | `high < low`, or high below open/close, or low above them |
| Null close rate | above 1% of rows |
| Breadth | symbol count below half the trailing median -- a truncated file |

Holidays are not failures: NSE returns 404 and the run exits clean. A network
refusal exits 75 and the second cron of the day retries rather than filing a
false alarm.

## Late runs

GitHub starts scheduled runs hours late, sometimes after midnight UTC. Until
2026-12-23 the monitor asked only for "today", so such a run asked for a day that
had not traded yet, got a 404, and logged a holiday. Eight weekdays between
2026-11-23 and 2026-12-14 went unrecorded that way while every run stayed green.

A run now checks every weekday of the last 45 days that has no record, so a late,
dropped or refused run is made up by the next one. Days recorded late are
appended after newer ones: sort by date before reading `metrics.jsonl` as a
series. Holidays have no record, so they are re-requested until they leave the
window.

## Lost days

A trading day still without a record after three days opens an issue labelled
`missing-day`, which lists every lost day and closes itself once none is left.
Holidays come from [`nse_holidays.txt`](nse_holidays.txt), which needs NSE's new
list once a year. An unlisted holiday opens an issue that adding the date closes.

This check runs inside the daily workflow, so it cannot report that the schedule
itself has stopped.

## Revisions

Records are keyed on `(date, revision)`. If NSE republishes a corrected
bhavcopy after the day's run, `python monitor.py <date> --force` re-downloads
it and appends a new revision rather than editing the original. The file stays
append-only; a reader takes the highest revision for a date.

## The first 30 records are a seeded backfill

`metrics.jsonl` opens with 30 trading days (2026-07-08 to 2026-08-18) measured
locally in one pass before the pipeline went live, so the coverage check has a
baseline from its first scheduled run instead of after six weeks of collecting
one. Everything from 2026-08-19 onward is a scheduled run. The seeded rows are
identical in shape to the scheduled ones -- same code path, same `revision: 0`.

The step from ~3,190 to ~3,340 rows on 2026-08-17 is NSE, not the backfill
boundary: that day's bhavcopy added 164 EQ symbols absent from every earlier
file (2 of them appear on 2026-07-08, 07-31 and 08-13), and they stayed
(142 still present on 2026-09-25). Most are thinly traded -- median 29 trades on
the first day. No check fired, correctly: breadth only fails on a drop below
half the trailing median.

## If the commits stop, the schedule dies quietly

GitHub disables scheduled workflows in repositories with no activity for 60
days. The daily metrics commit is that activity, so a healthy pipeline keeps
itself alive. A pipeline that silently stops committing takes the cron down
with it about two months later, and nothing announces it. If `metrics.jsonl`
has a gap of more than a few days, check that the schedule is still enabled
before debugging anything else.

## Commits here are from a bot

The daily metrics commits are authored by `github-actions[bot]`, so they do not
appear on anyone's contribution graph. That is deliberate. The evidence this
repo offers is the [Actions run history](../../actions) and the append-only
`metrics.jsonl` -- both of which stand on their own, and neither of which is
improved by attributing machine output to a person.

## Running it locally

```
pip install "nse-warehouse @ git+https://github.com/siddharthgaur1/nse-warehouse"
python monitor.py            # every recent weekday not yet recorded
python monitor.py 2026-08-18 # a specific day
python monitor.py 2026-08-18 --force  # re-measure a corrected republish
python monitor.py --gaps     # trading days with no record; fetches nothing
python test_monitor.py       # offline; builds its fixtures in-process
```
