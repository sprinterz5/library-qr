from fastapi import APIRouter, Request, Form, Query
from fastapi.responses import HTMLResponse, JSONResponse
from app.core.templates import templates
from app.core.database import db, save_reader_name
from app.core.config import MAX_DAYS
from app.core.utils import notify_activity, logger
from app.core.rpa import rpa
from app.core.admin_auth import client_ip
import datetime
import time

router = APIRouter()

# Card numbers differ only in the last 5 digits, so cap lookups per address.
# A desk serving a queue stays well below this.
_LOOKUP_LIMIT = 60
_LOOKUP_WINDOW = 600
_lookups: dict[str, list[float]] = {}


def _lookup_allowed(ip: str) -> bool:
    now = time.time()
    recent = [t for t in _lookups.get(ip, []) if now - t < _LOOKUP_WINDOW]
    allowed = len(recent) < _LOOKUP_LIMIT
    if allowed:
        recent.append(now)
    _lookups[ip] = recent
    return allowed

def reader_name(item: dict) -> str:
    fields = {f.get("code"): f.get("value") for f in item.get("fieldModels", [])}
    return f"{fields.get('FIRST_NAME') or ''} {fields.get('LAST_NAME') or ''}".strip()

@router.get("/rpa/health")
async def rpa_health():
    """Check RPA health status."""
    health = await rpa.health()
    return JSONResponse(health)

@router.get("/rpa/manual-login")
async def rpa_manual_login():
    """Open browser for manual login."""
    result = await rpa.manual_login()
    return JSONResponse(result)

@router.post("/rpa/issue")
async def rpa_issue(request: Request):
    """Issue a book via RPA. Accepts form data or JSON."""
    try:
        json_data = await request.json()
        reader_id = json_data.get("reader_id")
        barcode = json_data.get("barcode")
        loan_days = json_data.get("loan_days", 14)
    except:
        form_data = await request.form()
        reader_id = form_data.get("reader_id")
        barcode = form_data.get("barcode")
        loan_days = form_data.get("loan_days", 14)
        
        if reader_id:
            reader_id = int(reader_id)
        if loan_days:
            loan_days = int(loan_days)
        else:
            loan_days = 14
    
    if not reader_id or not barcode:
        return JSONResponse(
            {"ok": False, "message": "Missing required fields: reader_id and barcode"},
            status_code=400
        )
    
    if loan_days > MAX_DAYS:
        loan_days = MAX_DAYS
    if loan_days < 1:
        loan_days = 1
    
    result = await rpa.issue_item(barcode, reader_id, loan_days)
    return JSONResponse(result)

@router.post("/rpa/return")
async def rpa_return(request: Request):
    """Return a book via RPA. Accepts form data or JSON."""
    try:
        json_data = await request.json()
        barcode = json_data.get("barcode")
    except:
        form_data = await request.form()
        barcode = form_data.get("barcode")
    
    if not barcode:
        return JSONResponse(
            {"ok": False, "message": "Missing required field: barcode"},
            status_code=400
        )
    
    result = await rpa.return_item(barcode)
    return JSONResponse(result)

def _result(request: Request, ok: bool, title: str, message: str, status_code: int = 200):
    return templates.TemplateResponse(request, "scan_result.html", {"ok": ok, "title": title, "message": message}, status_code=status_code)

@router.post("/submit", response_class=HTMLResponse)
async def submit(
    request: Request,
    action: str = Form(...),
    barcode: str = Form(...),
    reader_id: str = Form(""),
    card_barcode: str = Form(""),
    loan_days: str = Form("14"),
):
    await notify_activity("submit", request, {"action": action, "barcode": barcode, "reader_id": reader_id})
    action = (action or "").strip().lower()
    barcode = (barcode or "").strip()
    reader_id = (reader_id or "").strip()
    card_barcode = (card_barcode or "").strip()

    try:
        loan_days_int = int((loan_days or str(MAX_DAYS)).strip() or MAX_DAYS)
    except:
        loan_days_int = MAX_DAYS

    if loan_days_int > MAX_DAYS:
        loan_days_int = MAX_DAYS
    if loan_days_int < 1:
        loan_days_int = 1

    if action not in ("issue", "return") or not barcode:
        return _result(request, False, "Nothing was sent", "Scan the book or type its barcode first.", 400)

    if action == "return":
        rid = int(reader_id) if reader_id.isascii() and reader_id.isdigit() else None
        now = datetime.datetime.utcnow().isoformat()

        with db() as c:
            c.execute(
                "INSERT INTO return_requests(barcode, reader_id, card_barcode, status, created_at, created_ip, created_ua) VALUES(?,?,?,?,?,?,?)",
                (barcode, rid, card_barcode if card_barcode else None, "PENDING", now, client_ip(request), request.headers.get("user-agent", "")),
            )

        return _result(request, True, "Return request sent", "Hand the book to the librarian. The return is confirmed once they have it.")

    if action == "issue" and not card_barcode:
        return _result(request, False, "Nothing was sent", "Enter the last 5 digits of your card first.", 400)

    rid = None
    if reader_id:
        try:
            rid = int(reader_id)
        except:
            pass
            
    # Use card_barcode if available as cleaner way to identify reader?
    # Original logic used reader_query=reader_query_for_rpa where reader_query_for_rpa = card_barcode
    reader_query_for_rpa = card_barcode
    logger.info(f"Using card_barcode (reader code) from form: {card_barcode[:10]}...")
    
    r_issue_result = await rpa.issue_item(barcode, rid or 0, loan_days=loan_days_int, reader_query=reader_query_for_rpa)
    
    ok = r_issue_result.get("ok", False)
    if ok:
        now = datetime.datetime.utcnow().isoformat()
        with db() as c:
            c.execute(
                "INSERT INTO issued_books(barcode, reader_id, card_barcode, loan_days, issued_at, issued_by_ip, issued_by_ua) VALUES(?,?,?,?,?,?,?)",
                (
                    barcode,
                    rid,
                    card_barcode,
                    loan_days_int,
                    now,
                    client_ip(request),
                    request.headers.get("user-agent", "")
                )
            )
        return _result(request, True, "Book issued", str(r_issue_result.get("message") or "Book issued successfully"))
    else:
        return _result(request, False, "The book was not issued", str(r_issue_result.get("message") or "Issue failed"))

@router.get("/diag/issue")
async def diag_issue(reader_id: int, barcode: str, loan_days: int = 2):
    result = await rpa.issue_item(barcode, reader_id, loan_days=loan_days)
    return {
        "step": "issue_item_rpa",
        "ok": result.get("ok"),
        "message": result.get("message") or "Issue completed",
        "barcode": barcode,
        "reader_id": reader_id
    }

@router.get("/diag/return")
async def diag_return(barcode: str):
    result = await rpa.return_item(barcode)
    return {
        "step": "return_item_rpa",
        "ok": result.get("ok"),
        "message": result.get("message") or "Return completed",
        "barcode": barcode
    }

@router.get("/api/readers/search")
async def api_readers_search(q: str = Query(..., min_length=2)):
    result = await rpa.search_readers(q, n=4)
    if result.get("ok"):
        return {"http": {"status_code": 200}, "elibra": result.get("results", [])}
    else:
        return {"http": {"status_code": 500}, "elibra": [], "error": result.get("error", "Search failed")}

@router.get("/api/readers/search-by-cardcode")
async def api_readers_search_by_cardcode(request: Request, cardcode: str = Query(..., min_length=5, max_length=13)):
    if not _lookup_allowed(client_ip(request)):
        return JSONResponse({"ok": False, "error": "Too many lookups, try again in a few minutes"}, status_code=429)
    result = await rpa.search_readers(cardcode, n=10)
    if result.get("ok"):
        results = result.get("results", [])
        for item in results:
            fm = item.get("fieldModels", [])
            card = next((f.get("value") for f in fm if f.get("code") == "LIBRARY_CARD_BARCODE"), None)
            if card == cardcode:
                # Only what the scan page shows: no email or other profile fields.
                shown = [f for f in fm if f.get("code") in ("FIRST_NAME", "LAST_NAME", "LIBRARY_CARD_BARCODE")]
                name = reader_name(item)
                if name:
                    save_reader_name(cardcode, name)
                return {"ok": True, "result": {"parentId": item.get("parentId"), "fieldModels": shown}}
        return {"ok": False, "error": "Reader not found with this cardcode"}
    else:
        return {"ok": False, "error": result.get("error", "Search failed")}
