# whenparse — deadlines that refuse to guess

**Code Olympics Winter Championship 2026 · Precision lane · solo entry**

[![tests](https://github.com/phuoclh123/whenparse-code-olympics/actions/workflows/tests.yml/badge.svg)](https://github.com/phuoclh123/whenparse-code-olympics/actions/workflows/tests.yml)

**[▶ Watch the 12-second demo (demo.mp4)](demo.mp4)** — parse, refuse, `--audit`, and the test suite, all real terminal output.

![demo: parse, refuse, DST overlap, tests](demo.svg)

## Judge script (20 seconds, copy-paste, expected output included)

```bash
python3 whenparse.py "next friday 5pm Asia/Ho_Chi_Minh" --now 2026-12-20T23:35:00Z --explain
# 2026-12-25T17:00:00+07:00        (steps printed to stderr; exit 0)

python3 whenparse.py "31/12/2026"
# error: slash date '31/12/2026' is ambiguous (day-first or month-first?)...  (exit 1)

python3 whenparse.py "2026-11-01 01:30 America/New_York"
# error: ... happens twice ... Re-run with --fold earlier or --fold later.   (exit 1)

python3 whenparse.py --audit examples/deadlines.txt --now 2026-12-20T23:35:00Z
# OK/REFUSED per line; audit: 3/5 deadlines unambiguous, 2 refused   (exit 1)

python3 -m unittest discover -s tests   # 109 tests, one command, no installs
```

That is the whole product: **a deadline parser whose innovation is a
refusal contract.** Other parsers guess `01/02`, `CST`, or a DST-erased
wall time and return a confident wrong instant. For a filing, a court
date, or a hackathon deadline, a silent wrong guess is worse than an
error — so whenparse refuses, names the reason, exits non-zero, and can
print the exact steps behind every accepted parse (`--explain`).

| Rubric | Proof you can run, not a claim |
|---|---|
| Functionality 30 | ISO/`T…Z`, named dates, weekdays, business days + holidays, period edges, nth-weekday, offsets, batch, `--audit` deadline files, JSON — table below |
| Discipline 30 | Every refusal above is a named test; hostile input (NUL, control chars, >500 chars, huge counts, year overflow) refused, never crashes |
| Code quality 20 | One stdlib-only file, `--now` injection makes relative parsing a pure function, fixed-seed property tests |
| Innovation 20 | Refusal contract + explainability: ambiguity is a first-class, tested output, not an exception path |

## Run it (30 seconds, Python 3.9+, zero dependencies)

> **Windows note:** Windows Python ships no IANA timezone database, so
> named zones (`Europe/London`) need the one platform package
> `pip install tzdata`. Everything else — including fixed offsets like
> `+07:00` — runs with nothing installed, and if tzdata is missing the
> error says exactly that instead of blaming the zone name. CI runs the
> full suite on Ubuntu **and** Windows, Python 3.9–3.13 (badge above).

```bash
python3 whenparse.py "next friday 17:00 Asia/Ho_Chi_Minh" --explain
python3 whenparse.py "in 3 business days" --tz Europe/London --holidays examples/holidays.txt
python3 whenparse.py "end of month" --format json
printf 'tomorrow 09:30\n01/02/2026\n' | python3 whenparse.py --batch   # 2nd line is refused
python3 whenparse.py --audit examples/deadlines.txt   # audit a whole deadline file
```

## Audit a deadline file (`--audit`)

One deadline per line, optional `label | expression`, `#` comments and
blank lines skipped. Unlike `--batch`, audit never stops at the first
bad line: it reports **every** line as `OK` with its instant or
`REFUSED` with the named reason, then a summary
(`audit: 3/5 deadlines unambiguous, 2 refused`). Exit `0` only if every
line is unambiguous, `1` if any line is refused, `2` if the file cannot
be read. `--format json` gives the same report machine-readably;
`--audit -` reads stdin. This is the refusal contract applied to a
whole filing calendar: ambiguous deadlines are found before they are
missed, not after.

Use `--now 2026-12-20T23:35:00Z` to pin the reference moment and make any
example reproducible. Exit codes: `0` parsed, `1` expression refused,
`2` bad flags/files.

## Run the tests (one command)

```bash
python3 -m unittest discover -s tests -v
```

109 tests, standard library only, no network, fixed random seeds so a
failure reproduces exactly.

## What it accepts

| Form | Example | Meaning |
|---|---|---|
| ISO date | `2026-12-21 18:00 UTC`, `2026-12-21T18:00+07:00` | date-only means 00:00; `T…Z`/offset pins the instant |
| Named date | `21 Dec 2026`, `December 21, 2026` | unambiguous month names |
| Relative day | `today`, `tomorrow 09:30`, `yesterday` | against `--now` |
| Weekday | `next friday`, `last fri`, `sunday` | `next` on that weekday = +7; bare = upcoming, today counts |
| Counted offset | `in 3 business days`, `2 hours ago`, `in 1 month` | clock time preserved |
| Period edge | `end of month`, `start of next month`, `end of Feb 2028` | end-of = 23:59:59 unless a clock is given |
| Nth weekday | `last friday of Jan 2027`, `first monday of next month` | |
| Date offset | `2026-12-21 - 1 business days` | `+`/`-` days, weeks, business days |
| Timezone | trailing IANA name, `UTC`, or `+07:00` | otherwise `--tz` (default UTC) |
| Clock | `17:30`, `5:30 pm`, `5pm`, `noon`, `midnight` | seconds kept; bare `5` refused |

Business days skip Saturday/Sunday plus any dates in `--holidays`
(one ISO date per line, `#` comments allowed — see `examples/holidays.txt`).

## What it refuses, on purpose (each with a named reason)

- **Slash dates** `31/12/2026` — day-first or month-first? The error echoes your exact input. Use ISO.
- **Timezone abbreviations** `EST`, `CST` — different offsets in different
  countries. (Refused even though IANA lists fixed EST/MST.) Use
  `America/New_York` or `-05:00`.
- **DST gaps** — `2026-03-08 02:30 America/New_York` never happens;
  clocks jump over it.
- **DST overlaps** — `2026-11-01 01:30 America/New_York` happens twice;
  re-run with `--fold earlier` or `--fold later` (they differ by 3600s,
  and a test proves it).
- **Impossible dates/times** — `2026-02-29`, `30 Feb`, `24:00`, `12:60`,
  leap second `23:59:60`, `13:00 pm`.
- **Hostile bulk** — empty input, NUL bytes, >500 characters,
  `in 999999999 days`, year overflow past 9999.
- **Zero offsets** — `in 0 days` is refused; say `today`.

Month arithmetic clamps and says so in `--explain`:
31 Jan + 1 month → 28 Feb (29 in a leap year), never 3 Mar.

## Design decisions

1. **Refusal is a feature.** The Precision lane rewards correctness under
   hostile input, so every ambiguity above is a test, not a footnote.
2. **DST is detected by round-trip**, not by trusting `fold`: a wall time
   is converted to UTC and back; zero round-trips = gap, two distinct
   offsets = overlap.
3. **`--now` injection everywhere.** Relative expressions are pure
   functions of (expression, now, zone, holidays), which is what makes
   109 deterministic tests possible.
4. **One file, standard library only** (`zoneinfo` for IANA zones), so a
   judge can read the whole program and run it from a clean checkout
   with nothing to install.
5. **Explainability over cleverness.** `--explain` prints each decision
   (zone source, weekday resolution, clamping, fold choice) to stderr,
   keeping stdout machine-readable.

## Known limits (stated, not hidden)

- English keywords only; no `next friday week`, no time ranges, no
  recurring schedules (`every monday`).
- `in 1 month` from 31 Jan clamps to 28 Feb; adding another month from
  there gives 28 Mar, not 31 Mar. This is documented behaviour, tested.
- Holiday calendars are user-supplied; no country database is bundled.
- Sub-second precision and leap seconds are refused, not truncated.
- `in N hours` is instant arithmetic across DST; `in N days` is calendar arithmetic (wall clock kept). Both are tested.

## AI tools disclosure

Built during the 18–21 Dec 2026 window with an AI coding assistant
(Muse) used for implementation and test generation, directed and
reviewed by the entrant. Two test failures during development
(abbreviation `EST` being a real IANA fixed zone, and unknown-zone
errors) were fixed in the parser rather than weakening the tests.
The entrant can explain every part of the code; the design contract
above is the entrant's brief to the assistant.

## Layout

```
whenparse.py            the whole program (library + CLI)
tests/test_whenparse.py 109 edge-case tests, one command
examples/holidays.txt   sample holiday file for business days
demo.svg                terminal demo with real output
demo.mp4                12s video demo, real output (linked at the top)
.github/workflows/      CI: Ubuntu + Windows, Python 3.9-3.13
scripts/make_video.py   renders demo.mp4 (12s video, real output; needs Pillow+ffmpeg)
examples/deadlines.txt  sample deadline file for --audit (2 lines deliberately ambiguous)
```
