from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse
from app.core.templates import templates
from app.core.config import CARDCODE_PREFIX
from app.core.admin_auth import set_scan_session

router = APIRouter()

@router.get("/scan", response_class=HTMLResponse)
def scan(request: Request):
    response = templates.TemplateResponse(request, "scan.html", {"cardcode_prefix": CARDCODE_PREFIX})
    set_scan_session(response, request)
    response.headers["Cache-Control"] = "no-store"
    return response
