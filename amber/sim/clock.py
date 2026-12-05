"""Simulated time. Day 1 = the project's sim_start. Business days are Mon-Fri (no holiday calendar yet)."""
import re
from datetime import date, datetime, time, timedelta

LABEL = re.compile(r"^day (\d+) (\d{2}):(\d{2})$")


def from_label(label: str, sim_start: date) -> datetime:
    m = LABEL.match(label.strip())
    if not m:
        raise ValueError(f"bad sim time {label!r}; use 'day N HH:MM'")
    return datetime.combine(sim_start + timedelta(days=int(m[1]) - 1), time(int(m[2]), int(m[3])))


def day_label(sim_start: date, t: datetime) -> str:
    return f"day {(t.date() - sim_start).days + 1} {t:%H:%M}"


def add_business_days(t: datetime, n: int) -> datetime:
    d = t
    while n > 0:
        d += timedelta(days=1)
        if d.weekday() < 5:
            n -= 1
    return d
