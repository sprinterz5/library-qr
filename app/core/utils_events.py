import calendar
import datetime

def get_event_registration_link(event) -> str | None:
    """
    Registration link for an event: its own override link if set, otherwise the site form.
    
    Args:
        event: A dictionary or sqlite3.Row object containing 'title' and 'id'.
        
    Returns:
        A URL, or None for announcements (nothing to register for).
    """
    # 1. Custom Override (Google Forms, external link, etc.)
    # Handle dict vs Row access safely
    event_type = event["type"] if isinstance(event, dict) else (event["type"] if "type" in event.keys() else "")
    
    # Announcements should not have registration links
    if event_type and str(event_type).upper() == "ANNOUNCEMENT":
        return None

    reg_link = event["registration_link"] if isinstance(event, dict) else (event["registration_link"] if "registration_link" in event.keys() else None)
    
    if reg_link and str(reg_link).strip():
        return str(reg_link).strip()

    # 2. Registration on the site itself (app/routers/registrations.py)
    event_id = event["id"] if isinstance(event, dict) else event["id"]
    return f"/events/{event_id}/register"


def is_month_only(event) -> bool:
    """Events with just a month are stored as its last day, 23:59."""
    try:
        d = datetime.datetime.fromisoformat(event["event_date"] or "")
    except ValueError:
        return False
    return (d.hour, d.minute) == (23, 59) and d.day == calendar.monthrange(d.year, d.month)[1]


def event_when(event) -> str:
    """Date as visitors read it: the librarian's own text, or one built from the date."""
    if event["date_display"]:
        return event["date_display"]
    try:
        start = datetime.datetime.fromisoformat(event["event_date"] or "")
    except ValueError:
        return event["event_date"] or "Date to be announced"
    if is_month_only(event):
        return f"{start:%B %Y}, date to be confirmed"
    text = f"{start:%a}, {start.day} {start:%b %Y}, {start:%H:%M}"
    try:
        end = datetime.datetime.fromisoformat(event["event_end_date"] or "")
    except ValueError:
        return text
    if end.date() == start.date():
        return f"{text}-{end:%H:%M}"
    return f"{start.day} {start:%b} - {end.day} {end:%b %Y}"


def local_time(utc_text) -> str:
    """Issue and return times are stored in UTC; show them in local time."""
    try:
        d = datetime.datetime.fromisoformat(utc_text or "")
    except ValueError:
        return utc_text or ""
    return d.replace(tzinfo=datetime.timezone.utc).astimezone().strftime("%Y-%m-%d %H:%M")


def days_since(utc_text) -> int:
    try:
        d = datetime.datetime.fromisoformat(utc_text or "")
    except ValueError:
        return 0
    return max(0, (datetime.datetime.now(datetime.timezone.utc) - d.replace(tzinfo=datetime.timezone.utc)).days)
