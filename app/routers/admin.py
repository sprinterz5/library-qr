from fastapi import APIRouter, Request, Form, File, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from urllib.parse import urlencode
from app.core.templates import templates
from app.core.database import db, save_reader_name
from app.routers.api import reader_name
from app.core.admin_auth import COOKIE, client_ip, is_admin, pin_ok, record_failure, set_session, too_many_failures
from app.core.rpa import rpa
import csv
import datetime
import io
import calendar
import os
from pathlib import Path
import uuid

router = APIRouter()

# Uploads live in data/ (mounted from the host), not in the image: a rebuild
# must not wipe them. Served at the same /static/uploads URL (see app/main.py).
VIP_UPLOAD_DIR = Path(os.getenv("UPLOADS_DIR", "data/uploads")) / "vip_guests"
VIP_UPLOAD_URL = "/static/uploads/vip_guests"
ALLOWED_VIP_IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".gif"}
MIN_EVENT_YEAR = 2025
MAX_LABELS_FILE = 10 * 1024 * 1024

@router.get("/admin", response_class=HTMLResponse)
async def admin_root():
    return RedirectResponse("/admin/returns", status_code=303)

@router.get("/admin/login", response_class=HTMLResponse)
def admin_login_page(request: Request, next: str = "/admin/returns", error: str = ""):
    if is_admin(request):
        return RedirectResponse(_safe_next(next), status_code=303)
    return templates.TemplateResponse(request, "admin/login.html", {"next": _safe_next(next), "error": error})

@router.post("/admin/login")
async def admin_login(request: Request, pin: str = Form(""), next: str = Form("/admin/returns")):
    ip = client_ip(request)
    target = _safe_next(next)
    if too_many_failures(ip):
        return RedirectResponse("/admin/login?" + urlencode({"next": target, "error": "locked"}), status_code=303)
    if not pin_ok(pin.strip()):
        record_failure(ip)
        return RedirectResponse("/admin/login?" + urlencode({"next": target, "error": "wrong"}), status_code=303)
    response = RedirectResponse(target, status_code=303)
    set_session(response, request)
    return response

@router.post("/admin/logout")
async def admin_logout():
    response = RedirectResponse("/admin/login", status_code=303)
    response.delete_cookie(COOKIE, path="/")
    return response

def _safe_next(target: str) -> str:
    """Only local admin paths after login — never //host or a full URL."""
    return target if target.startswith("/admin") and not target.startswith("/admin/login") else "/admin/returns"

@router.get("/admin/returns", response_class=HTMLResponse)
def admin_returns(request: Request):

    with db() as c:
        rows = c.execute("""
            SELECT r.*, n.name AS reader_name FROM return_requests r
            LEFT JOIN reader_names n ON n.card_barcode = r.card_barcode
            WHERE r.status='PENDING' ORDER BY r.id DESC
        """).fetchall()
    
    return templates.TemplateResponse(request, "admin/returns.html", {"rows": rows})

@router.get("/admin/readers/{card}/name")
async def admin_reader_name(card: str):
    """Look the reader up in eLibra once; after that the name comes from the database."""
    result = await rpa.search_readers(card, n=10)
    if not result.get("ok"):
        return JSONResponse({"ok": False, "error": "eLibra is not responding"}, status_code=502)
    for item in result.get("results", []):
        fields = {f.get("code"): f.get("value") for f in item.get("fieldModels", [])}
        if fields.get("LIBRARY_CARD_BARCODE") == card:
            name = reader_name(item)
            if name:
                save_reader_name(card, name)
                return {"ok": True, "name": name}
    return JSONResponse({"ok": False, "error": "Not found in eLibra"}, status_code=404)

@router.post("/admin/returns/{req_id}/{action}")
async def admin_returns_action(req_id: int, action: str):
    """approve: return the book in eLibra, and close the request only if that worked.
    approve-manual: close it without eLibra (the librarian already returned it there).
    reject: close it without returning anything."""
    action = action.lower()
    if action not in ("approve", "approve-manual", "reject"):
        return JSONResponse({"ok": False, "error": "Invalid action"}, status_code=400)

    with db() as c:
        req = c.execute("SELECT * FROM return_requests WHERE id=?", (req_id,)).fetchone()

    if not req:
        return JSONResponse({"ok": False, "error": "Request not found"}, status_code=404)
    if req["status"] != "PENDING":
        return JSONResponse({"ok": False, "error": f"Already {req['status'].lower()}"}, status_code=409)

    if action == "approve":
        rpa_result = await rpa.return_item(req["barcode"])
        if not rpa_result.get("ok"):
            # The book is still on the reader's account: keep the request in the list.
            return JSONResponse(
                {"ok": False, "elibra_failed": True, "error": rpa_result.get("message") or "eLibra did not confirm the return"},
                status_code=502,
            )

    status = "REJECTED" if action == "reject" else "APPROVED"
    approved_by = "admin (manual)" if action == "approve-manual" else "admin"
    now = datetime.datetime.utcnow().isoformat()
    with db() as c:
        c.execute(
            "UPDATE return_requests SET status=?, approved_at=?, approved_by=? WHERE id=? AND status='PENDING'",
            (status, now, approved_by, req_id),
        )
    return JSONResponse({"ok": True, "status": status})

@router.get("/admin/search", response_class=HTMLResponse)
def admin_search(request: Request):
    return templates.TemplateResponse(request, "admin/search.html", {})

@router.get("/admin/labels", response_class=HTMLResponse)
def admin_labels(request: Request):
    return templates.TemplateResponse(request, "admin/labels.html", {})

@router.post("/admin/labels/barcodes")
def admin_labels_barcodes(file: UploadFile = File(...)):
    """Barcodes from an eLibra Excel export (the "Item barcode" column)."""
    from openpyxl import load_workbook

    content = file.file.read(MAX_LABELS_FILE + 1)
    if len(content) > MAX_LABELS_FILE:
        return JSONResponse({"ok": False, "error": "The file is larger than 10 MB."}, status_code=413)
    try:
        rows = load_workbook(io.BytesIO(content), read_only=True, data_only=True).active.iter_rows(values_only=True)
        column, barcodes = None, []
        for row in rows:
            if column is None:
                names = [str(v or "").strip().lower() for v in row]
                column = next((i for i, n in enumerate(names) if n == "item barcode"), None)
                if column is None:
                    column = next((i for i, n in enumerate(names) if n == "barcode"), None)
                continue
            value = row[column] if column < len(row) else None
            if isinstance(value, float) and value.is_integer():
                value = int(value)
            if value is not None and str(value).strip():
                barcodes.append(str(value).strip())
    except Exception:
        return JSONResponse({"ok": False, "error": "Could not read this file. Save it as .xlsx and try again."}, status_code=400)
    if column is None:
        return JSONResponse({"ok": False, "error": "There is no “Item barcode” column in this file."}, status_code=400)
    return JSONResponse({"ok": True, "barcodes": barcodes})

@router.get("/admin/stats", response_class=HTMLResponse)
def admin_stats(request: Request):
        
    with db() as c:
        # Stats counts
        total_issued = c.execute("SELECT COUNT(*) FROM issued_books").fetchone()[0]
        total_approved = c.execute("SELECT COUNT(*) FROM return_requests WHERE status='APPROVED'").fetchone()[0]
        total_pending = c.execute("SELECT COUNT(*) FROM return_requests WHERE status='PENDING'").fetchone()[0]
        total_rejected = c.execute("SELECT COUNT(*) FROM return_requests WHERE status='REJECTED'").fetchone()[0]
        
        # Lists
        issued_books = c.execute("SELECT * FROM issued_books ORDER BY id DESC LIMIT 50").fetchall()
        all_returns = c.execute("SELECT * FROM return_requests ORDER BY id DESC LIMIT 50").fetchall()
        
    return templates.TemplateResponse(request, "admin/stats.html", {
        "total_issued": total_issued,
        "total_approved": total_approved,
        "total_pending": total_pending,
        "total_rejected": total_rejected,
        "issued_books": issued_books,
        "all_returns": all_returns
    })

@router.get("/admin/events", response_class=HTMLResponse)
def admin_events(request: Request):
        
    with db() as c:
        events = c.execute("SELECT * FROM events WHERE type != 'BOOK_CLUB' ORDER BY event_date, id").fetchall()
        book_club_events = c.execute("SELECT * FROM events WHERE type = 'BOOK_CLUB' ORDER BY event_date, id").fetchall()
        vip_guests = c.execute("SELECT * FROM vip_guests ORDER BY visit_date DESC, created_at DESC").fetchall()
        settings_rows = c.execute("SELECT key, value FROM book_club_settings").fetchall()
        book_club_settings = {row["key"]: row["value"] for row in settings_rows}
        reg_rows = c.execute("SELECT * FROM event_signups ORDER BY created_at, id").fetchall()

    # Registrations (site form + older Microsoft Forms import), by event.
    registrations = {}
    for r in reg_rows:
        registrations.setdefault(r["event_id"], []).append(r)
    event_ids = {e["id"] for e in events} | {e["id"] for e in book_club_events}
    unmatched = [r for r in reg_rows if r["event_id"] not in event_ids]

    now = datetime.datetime.now().isoformat()

    def split(rows):
        """Upcoming first (undated ones on top), then past ones, latest first."""
        past = [e for e in rows if e["event_date"] and (e["event_end_date"] or e["event_date"]) < now]
        past_ids = {e["id"] for e in past}
        return [e for e in rows if e["id"] not in past_ids], past[::-1]

    return templates.TemplateResponse(request, "admin/events.html", {
        "library_lists": split(events),
        "book_club_lists": split(book_club_events),
        "events": events,
        "book_club_events": book_club_events,
        "vip_guests": vip_guests,
        "book_club_settings": book_club_settings,
        "registrations": registrations,
        "unmatched_registrations": unmatched,
    })

@router.post("/admin/book-club/settings")
async def admin_book_club_settings_update(
    title: str = Form(...),
    subtitle: str = Form(""),
    instagram_url: str = Form(""),
    email: str = Form(""),
    contact_title: str = Form(""),
    contact_text: str = Form("")
):

    settings = {
        "title": title.strip() or "Book Club's Page",
        "subtitle": subtitle.strip(),
        "instagram_url": instagram_url.strip(),
        "email": email.strip(),
        "contact_title": contact_title.strip() or "Need More Information?",
        "contact_text": contact_text.strip(),
    }

    with db() as c:
        for key, value in settings.items():
            c.execute(
                """
                INSERT INTO book_club_settings (key, value)
                VALUES (?, ?)
                ON CONFLICT(key) DO UPDATE SET value=excluded.value
                """,
                (key, value)
            )

    return HTMLResponse(f'<meta http-equiv="refresh" content="0;url=/admin/events" />')

class EventDateError(ValueError):
    pass

def _event_dates(event_date: str, event_end_date: str, month: str, year: str) -> tuple[str, str]:
    """(start, end) from the form: an exact date and time, or a month and year
    stored as the last day of that month at 23:59. Empty strings if not given."""
    if event_date:
        try:
            start = datetime.datetime.fromisoformat(event_date)
            end = datetime.datetime.fromisoformat(event_end_date) if event_end_date else None
        except ValueError:
            raise EventDateError("Invalid event date.")
        if start.year < MIN_EVENT_YEAR:
            raise EventDateError(f"Event date must be {MIN_EVENT_YEAR} or later.")
        if end and end < start:
            raise EventDateError("The event ends before it starts.")
        return event_date, event_end_date
    if month or year:
        if not (month and year):
            raise EventDateError("Please select both month and year.")
        try:
            y, m = int(year), int(month)
            last_day = calendar.monthrange(y, m)[1]
        except ValueError:
            raise EventDateError("Invalid event month or year.")
        if y < MIN_EVENT_YEAR:
            raise EventDateError(f"Event year must be {MIN_EVENT_YEAR} or later.")
        return f"{y:04d}-{m:02d}-{last_day:02d}T23:59", ""
    return "", ""

def _form_error(message: str) -> HTMLResponse:
    return HTMLResponse(
        f'<meta name="viewport" content="width=device-width, initial-scale=1">'
        f'<div style="font-family:system-ui;max-width:460px;margin:60px auto;padding:0 16px">'
        f'<h3>{message}</h3><p><a href="javascript:history.back()">← Back to the form</a></p></div>',
        status_code=400,
    )

EVENT_TYPES = ("WORKSHOP", "TRAINING", "SESSION", "ANNOUNCEMENT")

@router.post("/admin/events/add")
@router.post("/admin/book-club/events/add")
async def admin_events_add(
    request: Request,
    title: str = Form(...),
    type: str = Form("WORKSHOP"),
    description: str = Form(""),
    location: str = Form(""),
    date_display: str = Form(""),
    event_date: str = Form(""),
    event_end_date: str = Form(""),
    event_month_value: str = Form(""),
    event_year_value: str = Form(""),
    registration_link: str = Form(""),  # Optional override
    color: str = Form("var(--primary)")
):
    if request.url.path.startswith("/admin/book-club/"):
        type = "BOOK_CLUB"
    elif type not in EVENT_TYPES:
        return _form_error("Unknown event type.")
    try:
        start, end = _event_dates(event_date, event_end_date, event_month_value, event_year_value)
    except EventDateError as error:
        return _form_error(str(error))
    # Without a date a library event would never show up on the site.
    if not start and type in ("WORKSHOP", "TRAINING", "SESSION"):
        return _form_error("Please choose a date, or at least a month and year.")

    with db() as c:
        c.execute(
            "INSERT INTO events (title, type, description, location, date_display, event_date, event_end_date, registration_link, color, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (title.strip(), type, description.strip(), location.strip(), date_display.strip(), start, end,
             registration_link.strip(), color, datetime.datetime.utcnow().isoformat())
        )
    return RedirectResponse("/admin/events", status_code=303)

@router.post("/admin/events/edit/{event_id}")
async def admin_events_edit(
    event_id: int,
    title: str = Form(...),
    type: str = Form("WORKSHOP"),
    description: str = Form(""),
    location: str = Form(""),
    date_display: str = Form(""),
    event_date: str = Form(""),
    event_end_date: str = Form(""),
    event_month_value: str = Form(""),
    event_year_value: str = Form(""),
    registration_link: str = Form(""),
    color: str = Form("var(--primary)")
):
    """Change an event in place: its ID stays, so people stay registered."""
    with db() as c:
        old = c.execute("SELECT * FROM events WHERE id=?", (event_id,)).fetchone()
    if not old:
        return _form_error("This event no longer exists.")
    if old["type"] == "BOOK_CLUB":
        type = "BOOK_CLUB"
    elif type not in EVENT_TYPES:
        return _form_error("Unknown event type.")
    try:
        start, end = _event_dates(event_date, event_end_date, event_month_value, event_year_value)
    except EventDateError as error:
        return _form_error(str(error))
    if not start and type in ("WORKSHOP", "TRAINING", "SESSION"):
        return _form_error("Please choose a date, or at least a month and year.")

    title, date_display = title.strip(), date_display.strip()
    # The old text names the old date: drop it when only the date was changed.
    moved = (start[:16], end[:16]) != ((old["event_date"] or "")[:16], (old["event_end_date"] or "")[:16])
    if moved and date_display == (old["date_display"] or "").strip():
        date_display = ""

    with db() as c:
        c.execute(
            "UPDATE events SET title=?, type=?, description=?, location=?, date_display=?, event_date=?, event_end_date=?, "
            "registration_link=?, color=? WHERE id=?",
            (title, type, description.strip(), location.strip(), date_display, start, end,
             registration_link.strip(), color, event_id)
        )
        c.execute("UPDATE event_signups SET event_title=? WHERE event_id=? AND event_title=?",
                  (title, event_id, old["title"]))
    return RedirectResponse(f"/admin/events#event-{event_id}", status_code=303)

@router.post("/admin/events/delete/{event_id}")
async def admin_events_delete(event_id: int):

    with db() as c:
        c.execute("DELETE FROM events WHERE id=?", (event_id,))

    return JSONResponse({"ok": True})

@router.post("/admin/vip-guests/add")
async def admin_vip_guests_add(
    request: Request,
    name: str = Form(...),
    visit_date: str = Form(...),
    photo: UploadFile = File(...)
):

    original_name = photo.filename or ""
    extension = Path(original_name).suffix.lower()
    if extension not in ALLOWED_VIP_IMAGE_EXTENSIONS:
        return HTMLResponse("<h3>Unsupported image format. Use JPG, PNG, WEBP, or GIF.</h3>", status_code=400)

    contents = await photo.read()
    if not contents:
        return HTMLResponse("<h3>Please upload a photo.</h3>", status_code=400)
    if len(contents) > 5 * 1024 * 1024:
        return HTMLResponse("<h3>Photo is too large. Maximum size is 5MB.</h3>", status_code=400)

    VIP_UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    filename = f"{uuid.uuid4().hex}{extension}"
    destination = VIP_UPLOAD_DIR / filename
    destination.write_bytes(contents)

    now = datetime.datetime.utcnow().isoformat()
    photo_url = f"{VIP_UPLOAD_URL}/{filename}"
    with db() as c:
        c.execute(
            "INSERT INTO vip_guests (name, visit_date, photo_url, created_at) VALUES (?, ?, ?, ?)",
            (name.strip(), visit_date, photo_url, now)
        )

    return HTMLResponse(f'<meta http-equiv="refresh" content="0;url=/admin/events" />')

@router.post("/admin/vip-guests/delete/{guest_id}")
async def admin_vip_guests_delete(guest_id: int):

    with db() as c:
        guest = c.execute("SELECT * FROM vip_guests WHERE id=?", (guest_id,)).fetchone()
        if guest:
            c.execute("DELETE FROM vip_guests WHERE id=?", (guest_id,))

    if guest and guest["photo_url"].startswith(VIP_UPLOAD_URL + "/"):
        photo_path = VIP_UPLOAD_DIR / Path(guest["photo_url"]).name
        try:
            os.remove(photo_path)
        except OSError:
            pass

    return JSONResponse({"ok": True})


@router.post("/admin/registrations/delete/{signup_id}")
async def admin_registration_delete(signup_id: int):
    with db() as c:
        c.execute("DELETE FROM event_signups WHERE id=?", (signup_id,))
    return JSONResponse({"ok": True})


@router.get("/admin/events/{event_id}/registrations.csv")
def admin_registrations_csv(event_id: int):
    """Opens in Excel: UTF-8 with BOM so Cyrillic and Kazakh names survive."""
    with db() as c:
        event = c.execute("SELECT title FROM events WHERE id=?", (event_id,)).fetchone()
        rows = c.execute(
            "SELECT name, email, created_at, source FROM event_signups WHERE event_id=? ORDER BY created_at, id",
            (event_id,),
        ).fetchall()
    out = io.StringIO()
    out.write("\ufeff")
    w = csv.writer(out)
    w.writerow(["Name", "Email", "Registered", "Source"])
    for r in rows:
        w.writerow([r["name"], r["email"], (r["created_at"] or "").replace("T", " "), r["source"]])
    title = (event["title"] if event else f"event-{event_id}")
    safe = "".join(ch if ch.isalnum() else "-" for ch in title)[:60].strip("-") or f"event-{event_id}"
    return Response(
        out.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="registrations-{event_id}-{safe}.csv"'},
    )
