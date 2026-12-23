"""Strict capture walltimes; no timezone or precision inference."""
import re
from datetime import datetime


def parse_capture_date(value: str | None) -> datetime | None:
    if not isinstance(value, str):
        return None
    if re.fullmatch(r"[0-9]{4}:[0-9]{2}:[0-9]{2} [0-9]{2}:[0-9]{2}:[0-9]{2}", value):
        fmt = "%Y:%m:%d %H:%M:%S"
    elif re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}[T ][0-9]{2}:[0-9]{2}:[0-9]{2}", value):
        fmt = "%Y-%m-%dT%H:%M:%S" if "T" in value else "%Y-%m-%d %H:%M:%S"
    else:
        return None
    try:
        return datetime.strptime(value, fmt)
    except ValueError:
        return None


def is_same_walltime(first: str | None, second: str | None) -> bool:
    """Whether two dates show the same walltime to the second; a fraction or a zone after it does not count."""
    date = parse_capture_date(first[:19]) if isinstance(first, str) else None
    return date is not None and isinstance(second, str) and date == parse_capture_date(second[:19])


def format_capture_date(value: datetime) -> str:
    return f"{value.year:04d}:{value.month:02d}:{value.day:02d} {value.hour:02d}:{value.minute:02d}:{value.second:02d}"


def format_time_correction(seconds: int) -> str:
    """A signed walltime correction as compact text: ``+3m``, ``-9h41m``, ``+1d2h0m5s`` -> ``+1d2h5s``, ``0s``.

    Units are days, hours, minutes and seconds; zero units are left out and a zero
    correction reads ``0s``. The API carries it as ``time_correction``, beside the integer
    ``time_correction_seconds``, and XMP as ``facet:TimeCorrection``.
    """
    if seconds == 0:
        return "0s"
    sign = "-" if seconds < 0 else "+"
    rest = abs(int(seconds))
    parts = []
    for unit, size in (("d", 86400), ("h", 3600), ("m", 60), ("s", 1)):
        amount, rest = divmod(rest, size)
        if amount:
            parts.append(f"{amount}{unit}")
    return sign + "".join(parts)


def time_correction_seconds(camera: str | None, corrected: str | None) -> int | None:
    """``corrected - camera`` in whole seconds, or ``None`` when either is not a full walltime.

    Both values are local walltimes with no zone, so this is plain walltime arithmetic.
    """
    before, after = parse_capture_date(camera), parse_capture_date(corrected)
    if before is None or after is None:
        return None
    return int((after - before).total_seconds())


def time_correction(camera: str | None, corrected: str | None) -> str | None:
    """``corrected - camera`` as correction text, or ``None`` when either is not a full walltime."""
    seconds = time_correction_seconds(camera, corrected)
    return None if seconds is None else format_time_correction(seconds)
