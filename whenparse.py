#!/usr/bin/env python3
"""whenparse — a strict deadline-expression parser.

Precision lane, Code Olympics Winter Championship 2026.

Design rule: never guess. Ambiguous input (slash dates, timezone
abbreviations, DST overlaps) is rejected with a named reason instead of
being silently resolved the wrong way. Every successful parse can print
the exact steps it took (--explain), so a human can audit the result.
"""
from __future__ import annotations

import argparse
import calendar
import json
import re
import sys
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError, available_timezones

MAX_N = 100_000          # largest count accepted in "in N units"
MAX_INPUT = 500          # characters; longer input is hostile, not a deadline
WEEKDAYS = {name: i for i, name in enumerate(
    ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"])}
WEEKDAYS.update({name[:3]: i for name, i in list(WEEKDAYS.items())})
MONTHS = {name: i + 1 for i, name in enumerate(
    ["january", "february", "march", "april", "may", "june", "july",
     "august", "september", "october", "november", "december"])}
MONTHS.update({name[:3]: i for name, i in list(MONTHS.items())})
MONTHS["sept"] = 9
UNITS = {"second": "seconds", "minute": "minutes", "hour": "hours", "day": "days",
         "week": "weeks", "month": "months", "year": "years"}
# Lower-cased IANA name -> canonical spelling, so "asia/ho_chi_minh" works
# but a made-up zone still fails loudly.
ZONES = {z.lower(): z for z in available_timezones()}


class ParseError(ValueError):
    """Input we refuse to guess at. The message always names the reason."""


@dataclass
class Result:
    moment: datetime
    steps: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        m = self.moment
        return {"iso": m.isoformat(), "unix": int(m.timestamp()),
                "utc": m.astimezone(timezone.utc).isoformat(),
                "timezone": str(m.tzinfo), "weekday": m.strftime("%A"),
                "steps": self.steps}


def resolve_zone(name: str):
    """Return a tzinfo for UTC/GMT/Z, a fixed offset, or an IANA name."""
    if name.upper() in ("UTC", "GMT", "Z"):
        return timezone.utc
    m = re.fullmatch(r"([+-])(\d{2}):?(\d{2})", name)
    if m:
        sign = 1 if m.group(1) == "+" else -1
        hours, minutes = int(m.group(2)), int(m.group(3))
        if hours > 14 or minutes > 59 or (hours == 14 and minutes):
            raise ParseError(f"UTC offset {name!r} is outside the real range -14:00..+14:00")
        return timezone(sign * timedelta(hours=hours, minutes=minutes))
    if re.fullmatch(r"[A-Z]{2,5}", name):
        # Refused even though IANA lists fixed EST/MST: in the wild these
        # abbreviations mean different offsets in different countries.
        raise ParseError(
            f"timezone abbreviation {name!r} is ambiguous (EST/CST mean different "
            "offsets in different countries); use an IANA name like America/New_York "
            "or a fixed offset like -05:00")
    canonical = ZONES.get(name.lower())
    if canonical is None:
        raise ParseError(f"unknown timezone {name!r}; use an IANA name like Europe/London")
    try:
        return ZoneInfo(canonical)
    except ZoneInfoNotFoundError as exc:
        # Windows Python ships no IANA database; some minimal Linux images
        # lack the system tzdata package. Say so plainly instead of
        # pretending the zone name is wrong. Fixed offsets need no database.
        raise ParseError(
            f"timezone database not found for {canonical!r}: this Python "
            "has no IANA tzdata (on Windows run 'pip install tzdata'; on "
            "Linux install the system tzdata package). Fixed offsets like "
            "+07:00 work without it.") from exc


def attach(day: date, clock: time, zone, fold: str | None, steps: list[str]) -> datetime:
    """Attach a zone to a wall-clock time, refusing DST gaps and overlaps.

    A wall time can occur zero times (spring-forward gap) or twice
    (fall-back overlap). Both are detected by round-tripping through UTC;
    neither is silently accepted.
    """
    naive = datetime.combine(day, clock)
    candidates = []
    for f in (0, 1):
        aware = naive.replace(tzinfo=zone, fold=f)
        back = aware.astimezone(timezone.utc).astimezone(zone).replace(tzinfo=None)
        if back == naive and all(aware.utcoffset() != c.utcoffset() for c in candidates):
            candidates.append(aware)
    if not candidates:
        raise ParseError(
            f"{naive:%Y-%m-%d %H:%M} does not exist in {zone}: clocks jump over it "
            "(daylight-saving gap). Pick a time outside the gap.")
    if len(candidates) == 2:
        if fold is None:
            raise ParseError(
                f"{naive:%Y-%m-%d %H:%M} happens twice in {zone} (daylight-saving "
                "overlap). Re-run with --fold earlier or --fold later.")
        chosen = candidates[0] if fold == "earlier" else candidates[1]
        steps.append(f"DST overlap resolved with --fold {fold} (UTC offset {chosen:%z})")
        return chosen
    return candidates[0]


def add_months(day: date, months: int, steps: list[str]) -> date:
    """Calendar month arithmetic; Jan 31 + 1 month clamps to Feb 28/29."""
    total = (day.year * 12 + day.month - 1) + months
    year, month = divmod(total, 12)
    month += 1
    if not 1 <= year <= 9999:
        raise ParseError("resulting year is outside 1..9999")
    last = calendar.monthrange(year, month)[1]
    if day.day > last:
        steps.append(f"day {day.day} does not exist in {year}-{month:02d}; clamped to {last}")
    return date(year, month, min(day.day, last))


def add_business_days(day: date, count: int, holidays: set[date]) -> date:
    """Move count business days (Mon-Fri, minus holidays). Sign-aware."""
    if count == 0:
        return day
    step = 1 if count > 0 else -1
    remaining = abs(count)
    while remaining:
        try:
            day += timedelta(days=step)
        except OverflowError as exc:
            raise ParseError("resulting date is outside the supported range") from exc
        if day.weekday() < 5 and day not in holidays:
            remaining -= 1
    return day


def parse_clock(text: str) -> time:
    """Parse HH:MM[:SS] (24h), H:MM am/pm, noon, or midnight. Strictly."""
    low = text.lower()
    if low == "noon":
        return time(12, 0)
    if low == "midnight":
        return time(0, 0)
    m = re.fullmatch(r"(\d{1,2})(?::(\d{2})(?::(\d{2}))?)?\s*(am|pm)?", low)
    if not m or (m.group(2) is None and m.group(4) is None):
        # Bare "5" is not a clock; "5pm" is unambiguous and accepted.
        raise ParseError(f"cannot read time {text!r}; use HH:MM (24h), H:MM am/pm, or 5pm")
    hour = int(m.group(1))
    minute, second = int(m.group(2) or 0), int(m.group(3) or 0)
    suffix = m.group(4)
    if minute > 59:
        raise ParseError(f"minute {minute} is impossible in time {text!r}")
    if second > 59:
        raise ParseError(f"second {second} is not accepted (leap seconds are refused, not guessed)")
    if suffix:
        if not 1 <= hour <= 12:
            raise ParseError(f"hour {hour} cannot be combined with {suffix!r}")
        hour = hour % 12 + (12 if suffix == "pm" else 0)
    elif hour > 23:
        raise ParseError(f"hour {hour} is impossible; 24:00 is refused, use 00:00 of the next day")
    return time(hour, minute, second)


def checked_date(year: int, month: int, day: int, original: str) -> date:
    try:
        return date(year, month, day)
    except ValueError as exc:
        raise ParseError(f"{original!r} is not a real calendar date: {exc}") from exc


class Parser:
    def __init__(self, now: datetime, default_zone, fold: str | None,
                 holidays: set[date]):
        self.now = now
        self.zone = default_zone
        self.fold = fold
        self.holidays = holidays
        self.steps: list[str] = []
        self.target_zone = default_zone
        self.resolved_instant: datetime | None = None

    # -- top level ------------------------------------------------------
    def parse(self, text: str) -> Result:
        if not isinstance(text, str) or not text.strip():
            raise ParseError("empty expression")
        if len(text) > MAX_INPUT:
            raise ParseError(f"expression is {len(text)} characters; limit is {MAX_INPUT}")
        if any(ord(c) < 32 and c not in "\t\n" for c in text):
            raise ParseError("expression contains a control character (incl. NUL)")
        expr = " ".join(text.strip().split())
        slash = re.search(r"\d{1,2}/\d{1,2}/\d{2,4}", expr)
        if slash:
            raise ParseError(
                f"slash date {slash.group(0)!r} is ambiguous (day-first or "
                "month-first?); use ISO YYYY-MM-DD or '1 Feb 2026'")
        if re.search(r"\d{1,2}:\d{2}:\d{2}\.\d+", expr):
            raise ParseError("sub-second precision is refused, not truncated")
        iso = self._parse_iso_t(expr)
        if iso is not None:
            return iso
        zone, expr = self._take_zone(expr)
        self.target_zone = zone
        # Relative words ("today", "in 3 days") are read in the target
        # zone's calendar, not the default zone's.
        self.now = self.now.astimezone(zone)
        expr, offset = self._take_offset(expr)
        day, clock = self._parse_body(expr)
        if offset is not None:
            day = self._apply_offset(day, offset)
            self.resolved_instant = None
        if self.resolved_instant is not None:
            moment = self.resolved_instant
        else:
            moment = attach(day, clock, zone, self.fold, self.steps)
        self.steps.append(f"zone {zone}, UTC offset {moment:%z}")
        return Result(moment, self.steps)

    def _parse_iso_t(self, expr: str) -> Result | None:
        """Strict ISO 8601 with T: 2026-12-21T18:00[:00][Z|+07:00].

        With an offset/Z the instant is already pinned, so no DST
        guessing is possible. Without one it is a wall time in the
        default zone and still goes through the DST gap/overlap check.
        """
        m = re.fullmatch(
            r"(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})(?::(\d{2}))?"
            r"(Z|[+-]\d{2}:?\d{2})?", expr)
        if not m:
            if "T" in expr and re.match(r"\d{4}-\d{2}-\d{2}T", expr):
                raise ParseError(
                    f"malformed ISO timestamp {expr!r}; use "
                    "YYYY-MM-DDTHH:MM[:SS][Z|+HH:MM]")
            return None
        day = checked_date(int(m.group(1)), int(m.group(2)), int(m.group(3)), expr)
        clock = parse_clock(f"{m.group(4)}:{m.group(5)}:{m.group(6) or '00'}")
        self.steps.append(f"ISO 8601 timestamp {expr}")
        if m.group(7):
            zone = resolve_zone(m.group(7))
            moment = datetime.combine(day, clock, tzinfo=zone)
            self.steps.append(f"offset pinned in expression: {m.group(7)}")
        else:
            zone = self.zone
            moment = attach(day, clock, zone, self.fold, self.steps)
            self.steps.append(f"no offset in expression; wall time in {zone}")
        self.steps.append(f"zone {moment.tzinfo}, UTC offset {moment:%z}")
        return Result(moment, self.steps)

    def _take_zone(self, expr: str):
        """Strip a trailing timezone token if present."""
        parts = expr.rsplit(" ", 1)
        if len(parts) == 2:
            tail = parts[1]
            if "/" in tail and tail.lower() not in ZONES:
                resolve_zone(tail)  # raises "unknown timezone", by design
            if (re.fullmatch(r"[A-Z]{2,5}", tail) and tail.upper() not in ("UTC", "GMT")
                    and tail.lower() not in MONTHS and tail.lower() not in WEEKDAYS
                    and tail.lower() not in ("am", "pm", "noon")):
                resolve_zone(tail)  # abbreviations refused even if IANA lists EST/MST
            if (tail.lower() in ZONES or tail.upper() in ("UTC", "GMT", "Z")
                    or re.fullmatch(r"[+-]\d{2}:?\d{2}", tail)
                    or re.fullmatch(r"[A-Z]{2,5}", tail) and tail.isupper()
                    and tail.lower() not in MONTHS and tail.lower() not in WEEKDAYS):
                zone = resolve_zone(tail)  # raises for abbreviations, by design
                self.steps.append(f"timezone taken from expression: {tail}")
                return zone, parts[0]
        self.steps.append(f"timezone defaulted to {self.zone}")
        return self.zone, expr

    def _take_offset(self, expr: str):
        """Strip a trailing '+ 3 business days' / '- 2 days' offset."""
        m = re.search(r"\s([+-])\s*(\d+)\s+(business\s+days?|days?|weeks?)$", expr, re.I)
        if not m:
            return expr, None
        count = int(m.group(2))
        if count > MAX_N:
            raise ParseError(f"offset {count} exceeds the limit of {MAX_N}")
        sign = 1 if m.group(1) == "+" else -1
        return expr[:m.start()], (sign * count, m.group(3).lower())

    def _apply_offset(self, day: date, offset) -> date:
        count, unit = offset
        self.steps.append(f"offset {count:+d} {unit}")
        if unit.startswith("business"):
            return add_business_days(day, count, self.holidays)
        days = count * (7 if unit.startswith("week") else 1)
        try:
            return day + timedelta(days=days)
        except OverflowError as exc:
            raise ParseError("resulting date is outside the supported range") from exc

    # -- body -----------------------------------------------------------
    def _parse_body(self, expr: str) -> tuple[date, time]:
        low = expr.lower()
        # Relative: "in 3 days", "in a business day", "2 hours ago" (time kept)
        m = re.fullmatch(r"in\s+(\d+|a|an)\s+(business\s+days?|[a-z]+)", low)
        if m:
            return self._relative(m.group(1), m.group(2), +1)
        m = re.fullmatch(r"(\d+|a|an)\s+(business\s+days?|[a-z]+)\s+ago", low)
        if m:
            return self._relative(m.group(1), m.group(2), -1)

        clock, rest = self._take_clock(expr)
        low = rest.lower()

        if low in ("today", "tomorrow", "yesterday"):
            delta = {"today": 0, "tomorrow": 1, "yesterday": -1}[low]
            day = self.now.date() + timedelta(days=delta)
            self.steps.append(f"{low} relative to {self.now.date()} -> {day}")
            return day, clock or time(0, 0)

        m = re.fullmatch(r"(next|last|this)?\s*([a-z]+)", low)
        if m and m.group(2) in WEEKDAYS:
            return self._weekday(m.group(1), WEEKDAYS[m.group(2)]), clock or time(0, 0)

        m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", rest)
        if m:
            day = checked_date(int(m.group(1)), int(m.group(2)), int(m.group(3)), rest)
            self.steps.append(f"ISO date {day}")
            return day, clock or time(0, 0)

        m = re.fullmatch(r"(\d{1,2})\s+([a-z]+)\s+(\d{4})", low)
        if m and m.group(2) in MONTHS:
            day = checked_date(int(m.group(3)), MONTHS[m.group(2)], int(m.group(1)), rest)
            self.steps.append(f"day-month-year date {day}")
            return day, clock or time(0, 0)

        m = re.fullmatch(r"([a-z]+)\s+(\d{1,2}),?\s+(\d{4})", low)
        if m and m.group(1) in MONTHS:
            day = checked_date(int(m.group(3)), MONTHS[m.group(1)], int(m.group(2)), rest)
            self.steps.append(f"month-day-year date {day}")
            return day, clock or time(0, 0)

        m = re.fullmatch(r"(start|end)\s+of\s+(this\s+|next\s+|last\s+)?(month|year|week)", low)
        if m:
            return self._period_edge(m.group(1), (m.group(2) or "this").strip(),
                                     m.group(3), clock)

        m = re.fullmatch(r"(start|end)\s+of\s+([a-z]+)\s+(\d{4})", low)
        if m and m.group(2) in MONTHS:
            year, month = int(m.group(3)), MONTHS[m.group(2)]
            if m.group(1) == "start":
                return date(year, month, 1), clock or time(0, 0)
            last = calendar.monthrange(year, month)[1]
            self.steps.append(f"last day of {year}-{month:02d} is {last}")
            return date(year, month, last), clock or time(23, 59, 59)

        m = re.fullmatch(
            r"(first|last)\s+([a-z]+)\s+of\s+(?:([a-z]+)\s+(\d{4})|(this|next|last)\s+month)", low)
        if m and m.group(2) in WEEKDAYS and (m.group(3) is None or m.group(3) in MONTHS):
            return self._nth_weekday(m, clock)

        raise ParseError(
            f"cannot parse {expr!r}. Supported: ISO dates, '21 Dec 2026 18:00', "
            "'tomorrow 09:30', 'next friday', 'in 3 business days', 'end of month', "
            "'last friday of Jan 2027', each with an optional IANA timezone.")

    def _take_clock(self, expr: str):
        """Split off a trailing clock time, if the tail looks like one."""
        m = re.search(
            r"\s(\d{1,2}:\d{2}(?::\d{2})?(?:\s*[ap]m)?|\d{1,2}\s*[ap]m|noon|midnight)$",
            expr, re.I)
        if not m:
            return None, expr
        return parse_clock(m.group(1)), expr[:m.start()]

    def _relative(self, count_text: str, unit_text: str, sign: int) -> tuple[date, time]:
        count = 1 if count_text in ("a", "an") else int(count_text)
        if count == 0:
            raise ParseError("'in 0 days' is refused; say 'today' if that is what you mean")
        if count > MAX_N:
            raise ParseError(f"count {count} exceeds the limit of {MAX_N}")
        unit = unit_text.rstrip("s")
        today = self.now.date()
        if unit_text.startswith("business"):
            day = add_business_days(today, sign * count, self.holidays)
            self.steps.append(f"{sign * count:+d} business days from {today} -> {day} "
                              f"({len(self.holidays)} holidays loaded)")
            return day, self.now.time().replace(microsecond=0)
        if unit not in UNITS:
            raise ParseError(f"unknown unit {unit_text!r}; use seconds, minutes, hours, "
                             "days, weeks, months, years or business days")
        if unit in ("month", "year"):
            months = count * (12 if unit == "year" else 1)
            day = add_months(today, sign * months, self.steps)
            self.steps.append(f"{sign * count:+d} {unit}s from {today} -> {day}")
            return day, self.now.time().replace(microsecond=0)
        if unit in ("day", "week"):
            # Calendar arithmetic: wall-clock time is preserved across DST.
            days = sign * count * (7 if unit == "week" else 1)
            try:
                day = today + timedelta(days=days)
            except OverflowError as exc:
                raise ParseError("resulting date is outside the supported range") from exc
            self.steps.append(f"{today} {days:+d} calendar days -> {day}, clock kept")
            return day, self.now.time().replace(microsecond=0)
        delta = timedelta(**{UNITS[unit]: sign * count})
        try:
            # Sub-day units are instant arithmetic: "in 3 hours" across a
            # DST jump means 3 real hours, not 3 wall-clock hours. Doing
            # it in UTC and converting back pins the instant exactly,
            # even if the result lands in a fall-back overlap hour.
            instant = (self.now.astimezone(timezone.utc) + delta).astimezone(
                self.target_zone)
        except OverflowError as exc:
            raise ParseError("resulting moment is outside the supported range") from exc
        self.steps.append(
            f"{self.now.isoformat()} {sign * count:+d} {unit}s (instant arithmetic)")
        self.resolved_instant = instant.replace(microsecond=0)
        return instant.date(), instant.time().replace(microsecond=0)

    def _weekday(self, qualifier: str | None, target: int) -> date:
        today = self.now.date()
        forward = (target - today.weekday()) % 7
        if qualifier == "next":
            delta = forward or 7            # "next friday" on a Friday = +7
        elif qualifier == "last":
            delta = -((today.weekday() - target) % 7 or 7)
        elif qualifier == "this":
            delta = forward                 # today counts
        else:
            delta = forward                 # bare weekday = upcoming, today counts
            qualifier = "(bare, upcoming)"
        day = today + timedelta(days=delta)
        self.steps.append(f"{qualifier} {calendar.day_name[target]} from {today} -> {day}")
        return day

    def _period_edge(self, edge: str, which: str, period: str, clock):
        today = self.now.date()
        shift = {"this": 0, "next": 1, "last": -1}[which]
        if period == "month":
            anchor = add_months(date(today.year, today.month, 1), shift, self.steps)
            if edge == "start":
                return anchor, clock or time(0, 0)
            last = calendar.monthrange(anchor.year, anchor.month)[1]
            day = date(anchor.year, anchor.month, last)
            self.steps.append(f"end of {anchor:%Y-%m} -> {day}")
            return day, clock or time(23, 59, 59)
        if period == "year":
            year = today.year + shift
            if not 1 <= year <= 9999:
                raise ParseError("resulting year is outside 1..9999")
            day = date(year, 1, 1) if edge == "start" else date(year, 12, 31)
            return day, clock or (time(0, 0) if edge == "start" else time(23, 59, 59))
        monday = today - timedelta(days=today.weekday()) + timedelta(weeks=shift)
        day = monday if edge == "start" else monday + timedelta(days=6)
        self.steps.append(f"week runs Monday..Sunday; {edge} -> {day}")
        return day, clock or (time(0, 0) if edge == "start" else time(23, 59, 59))

    def _nth_weekday(self, m, clock):
        which, target = m.group(1), WEEKDAYS[m.group(2)]
        if m.group(3):
            year, month = int(m.group(4)), MONTHS[m.group(3)]
        else:
            shift = {"this": 0, "next": 1, "last": -1}[m.group(5)]
            anchor = add_months(date(self.now.year, self.now.month, 1), shift, self.steps)
            year, month = anchor.year, anchor.month
        if which == "first":
            first = date(year, month, 1)
            day = first + timedelta(days=(target - first.weekday()) % 7)
        else:
            last = date(year, month, calendar.monthrange(year, month)[1])
            day = last - timedelta(days=(last.weekday() - target) % 7)
        self.steps.append(f"{which} {calendar.day_name[target]} of {year}-{month:02d} -> {day}")
        return day, clock or time(0, 0)


def load_holidays(path: str) -> set[date]:
    holidays: set[date] = set()
    with open(path, encoding="utf-8") as handle:
        for number, line in enumerate(handle, 1):
            text = line.split("#", 1)[0].strip()
            if not text:
                continue
            try:
                holidays.add(date.fromisoformat(text))
            except ValueError as exc:
                raise ParseError(f"{path}:{number}: {text!r} is not an ISO date") from exc
    return holidays


def parse(text: str, now: datetime | None = None, zone_name: str = "UTC",
          fold: str | None = None, holidays: set[date] | None = None) -> Result:
    zone = resolve_zone(zone_name)
    if now is None:
        now = datetime.now(zone)
    elif now.tzinfo is None:
        now = now.replace(tzinfo=zone)
    return Parser(now.astimezone(zone), zone, fold, holidays or set()).parse(text)


def audit_lines(lines, now=None, zone_name="UTC", fold=None, holidays=None):
    """Audit deadline lines: report every line, never stop at the first bad one.

    Blank lines and #-comments are skipped. A line may carry a label:
    ``court filing | 21 Dec 2026 18:00 Asia/Ho_Chi_Minh``. Returns a list
    of dicts with line number, label, expression, and either the parsed
    ISO instant or the named refusal reason.
    """
    report = []
    for number, raw in enumerate(lines, 1):
        text = raw.strip()
        if not text or text.startswith("#"):
            continue
        label, sep, expr = text.partition("|")
        if not sep:
            label, expr = "", text
        label, expr = label.strip(), expr.strip()
        entry = {"line": number, "label": label, "expression": expr}
        if not expr:
            entry.update(ok=False, error="empty expression after label")
        else:
            try:
                result = parse(expr, now=now, zone_name=zone_name,
                               fold=fold, holidays=holidays)
                entry.update(ok=True, iso=result.moment.isoformat(),
                             unix=int(result.moment.timestamp()))
            except ParseError as exc:
                entry.update(ok=False, error=str(exc))
        report.append(entry)
    return report


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        prog="whenparse",
        description="Parse a deadline expression strictly; refuse to guess.")
    ap.add_argument("expression", nargs="?", help="e.g. 'next friday 17:00 Asia/Ho_Chi_Minh'")
    ap.add_argument("--now", help="reference moment, ISO 8601 (default: current time)")
    ap.add_argument("--tz", default="UTC", help="default IANA timezone (default: UTC)")
    ap.add_argument("--fold", choices=("earlier", "later"),
                    help="which occurrence to take when a wall time happens twice (DST)")
    ap.add_argument("--holidays", help="file of ISO dates, one per line, for business days")
    ap.add_argument("--format", choices=("iso", "unix", "human", "json"), default="iso")
    ap.add_argument("--explain", action="store_true", help="print the parse steps")
    ap.add_argument("--batch", action="store_true",
                    help="read one expression per line from stdin")
    ap.add_argument("--audit", metavar="FILE",
                    help="audit a deadline file (one per line, optional "
                         "'label | expression'); '-' reads stdin. Reports "
                         "every line; exit 1 if any line is refused")
    args = ap.parse_args(argv)

    try:
        zone = resolve_zone(args.tz)
        now = None
        if args.now:
            raw_now = args.now[:-1] + "+00:00" if args.now.endswith(("Z", "z")) else args.now
            try:
                now = datetime.fromisoformat(raw_now)
            except ValueError:
                raise ParseError(
                    f"--now {args.now!r} is not an ISO 8601 moment; "
                    "use e.g. --now 2026-12-20T23:35:00Z") from None
            if now.tzinfo is None:
                now = now.replace(tzinfo=zone)
        holidays = load_holidays(args.holidays) if args.holidays else set()
    except (ParseError, ValueError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    if args.audit:
        try:
            if args.audit == "-":
                audit_input = sys.stdin.read().splitlines()
            else:
                with open(args.audit, encoding="utf-8") as handle:
                    audit_input = handle.read().splitlines()
        except OSError as exc:
            print(f"error: cannot read audit file: {exc}", file=sys.stderr)
            return 2
        report = audit_lines(audit_input, now=now, zone_name=args.tz,
                             fold=args.fold, holidays=holidays)
        refused = [e for e in report if not e["ok"]]
        if args.format == "json":
            print(json.dumps({"total": len(report),
                              "ok": len(report) - len(refused),
                              "refused": len(refused),
                              "entries": report}, indent=2))
        else:
            for e in report:
                name = f"{e['label']}: " if e["label"] else ""
                if e["ok"]:
                    print(f"OK      line {e['line']}: {name}{e['iso']}")
                else:
                    print(f"REFUSED line {e['line']}: {name}{e['expression']!r} -- {e['error']}")
            print(f"audit: {len(report) - len(refused)}/{len(report)} deadlines unambiguous"
                  + (f", {len(refused)} refused" if refused else ""))
        return 1 if refused else 0
    lines = [line.rstrip("\n") for line in sys.stdin] if args.batch else [args.expression]
    if not args.batch and not args.expression:
        ap.print_usage(sys.stderr)
        return 2
    status = 0
    for line in lines:
        if args.batch and not line.strip():
            continue
        try:
            result = parse(line, now=now, zone_name=args.tz,
                           fold=args.fold, holidays=holidays)
        except ParseError as exc:
            print(f"error: {exc}", file=sys.stderr)
            status = 1
            continue
        if args.format == "json":
            print(json.dumps(result.as_dict(), indent=2))
        elif args.format == "unix":
            print(int(result.moment.timestamp()))
        elif args.format == "human":
            print(result.moment.strftime("%A %d %B %Y, %H:%M:%S %Z (UTC%z)"))
        else:
            print(result.moment.isoformat())
        if args.explain:
            for step in result.steps:
                print(f"  - {step}", file=sys.stderr)
    return status


if __name__ == "__main__":
    raise SystemExit(main())
