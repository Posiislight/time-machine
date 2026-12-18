"""Virtual demo clock. Nothing in the demo reads the machine's real time."""
from datetime import datetime, timedelta, timezone

# Thursday 26 Nov 2026, 3:30 PM Eastern (EST, UTC-5). "Tomorrow at 9 AM ET" is therefore Friday 27 Nov 09:00 EST.
START_UTC = datetime(2026, 11, 26, 20, 30, 0, tzinfo=timezone.utc)
TZ_NAME = 'America/New_York'


def _nth_sunday(year, month, n):
    day = datetime(year, month, 1)
    first = (6 - day.weekday()) % 7          # weekday(): Monday=0 .. Sunday=6
    return 1 + first + 7 * (n - 1)


def eastern_offset_hours(utc):
    """US Eastern offset for a UTC instant: DST from the 2nd Sunday of March 02:00 local to the 1st Sunday of November 02:00 local."""
    utc = utc.astimezone(timezone.utc)
    year = utc.year
    start = datetime(year, 3, _nth_sunday(year, 3, 2), 7, 0, tzinfo=timezone.utc)    # 02:00 EST == 07:00 UTC
    end = datetime(year, 11, _nth_sunday(year, 11, 1), 6, 0, tzinfo=timezone.utc)    # 02:00 EDT == 06:00 UTC
    return -4 if start <= utc < end else -5


def to_eastern(iso_utc):
    """ISO UTC string -> ISO string with its US Eastern offset, e.g. 2026-11-27T09:00:00-05:00."""
    utc = datetime.fromisoformat(iso_utc).astimezone(timezone.utc)
    offset = eastern_offset_hours(utc)
    local = utc + timedelta(hours=offset)
    return local.replace(tzinfo=timezone(timedelta(hours=offset))).isoformat()


def from_eastern(year, month, day, hour, minute=0):
    """A wall-clock Eastern time -> UTC ISO string, honouring daylight saving."""
    for offset in (-4, -5):
        candidate = datetime(year, month, day, hour, minute, tzinfo=timezone(timedelta(hours=offset)))
        if eastern_offset_hours(candidate) == offset:
            return candidate.astimezone(timezone.utc).isoformat()
    raise ValueError('Nonexistent Eastern time')


def tomorrow_nine_et(now_iso_utc):
    """The instruction "tomorrow at 9 AM Eastern", resolved against the virtual clock, as a UTC ISO string."""
    local = datetime.fromisoformat(to_eastern(now_iso_utc))
    day = local.date() + timedelta(days=1)
    return from_eastern(day.year, day.month, day.day, 9, 0)


def label_et(iso_utc):
    local = datetime.fromisoformat(to_eastern(iso_utc))
    zone = 'EDT' if local.utcoffset() == timedelta(hours=-4) else 'EST'
    return local.strftime('%a %b %d, %I:%M:%S %p ').replace(' 0', ' ') + zone


def add_seconds(iso_utc, seconds):
    return (datetime.fromisoformat(iso_utc) + timedelta(seconds=seconds)).isoformat()
