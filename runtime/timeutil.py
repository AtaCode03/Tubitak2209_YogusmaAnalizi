from datetime import datetime, timedelta, timezone

TR = timezone(timedelta(hours=3), 'TRT')


def to_tr(iso_text):
    value = datetime.fromisoformat(iso_text)
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(TR)


def format_tr(iso_text, fmt='%d.%m.%Y %H:%M:%S'):
    return to_tr(iso_text).strftime(fmt)


def utc_bounds(first, last):
    start = datetime.combine(first, datetime.min.time(), tzinfo=TR)
    stop = datetime.combine(last + timedelta(days=1), datetime.min.time(), tzinfo=TR)
    return start.astimezone(timezone.utc), stop.astimezone(timezone.utc)
