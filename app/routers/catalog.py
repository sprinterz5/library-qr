"""Book search on the home page: the live eLibra catalogue, without the chat model."""
import asyncio
import logging
import time

from fastapi import APIRouter, Query
from fastapi.responses import JSONResponse

from app.core.opening_hours import opening_status
from app.routers.chatbot import _book_topic_terms, _search_elibra_catalog_once

router = APIRouter(prefix="/api", tags=["catalog"])
logger = logging.getLogger(__name__)

PAGE_SIZE = 10

# Most titles are in English, while many people type the topic in Russian or
# Kazakh. Beginnings of words, so that endings don't matter; first match wins.
_TOPICS = {
    "маркетинг": "marketing", "менеджмент": "management", "управлен": "management", "басқару": "management",
    "бухгалт": "accounting", "бухучет": "accounting", "аудит": "auditing", "финанс": "finance", "қаржы": "finance",
    "эконом": "economics", "предпринимат": "entrepreneurship", "кәсіпкер": "entrepreneurship", "бизнес": "business",
    "искусственн": "artificial intelligence", "жасанды": "artificial intelligence", "машинн": "machine learning",
    "программир": "programming", "бағдарламала": "programming", "питон": "python", "данны": "data", "кибер": "security",
    "математ": "mathematics", "статист": "statistics", "физик": "physics", "хими": "chemistry", "биолог": "biology",
    "инженер": "engineering", "архитект": "architecture", "строител": "construction", "дизайн": "design",
    "психолог": "psychology", "социолог": "sociology", "философ": "philosophy", "истори": "history", "тарих": "history",
    "политик": "politics", "право": "law", "құқық": "law", "логистик": "logistics", "туризм": "tourism",
    "образован": "education", "педагог": "education", "исследован": "research", "зерттеу": "research",
    "академическ": "academic writing", "английск": "english", "ағылшын": "english", "медиа": "media", "журналист": "journalism",
}


def _english_topics(query: str) -> list[str]:
    words = query.casefold().split()
    found = [english for start, english in _TOPICS.items() if any(w.startswith(start) for w in words)]
    return list(dict.fromkeys(found + _book_topic_terms(query)))
_CACHE_SECONDS = 120
_cache: dict[tuple[str, int], tuple[float, list[dict]]] = {}


async def _find(term: str, page: int) -> list[dict]:
    key = (term.casefold(), page)
    hit = _cache.get(key)
    if hit and time.monotonic() - hit[0] < _CACHE_SECONDS:
        return hit[1]
    books = await asyncio.wait_for(_search_elibra_catalog_once(term, PAGE_SIZE, page), timeout=12)
    if len(_cache) >= 200:
        _cache.pop(next(iter(_cache)))
    _cache[key] = (time.monotonic(), books)
    return books


@router.get("/hours")
def hours():
    return opening_status()


@router.get("/catalog/search")
async def catalog_search(q: str = Query(default="", max_length=100), page: int = Query(default=1, ge=1, le=50)):
    query = " ".join(q.split())
    if len(query) < 2:
        return {"ok": True, "books": [], "more": False, "used": query}
    used = query
    topics = [t for t in _english_topics(query) if t.casefold() != query.casefold()]
    try:
        books = await _find(query, page)
        if not books and page == 1:
            # Titles are mostly in English: try the topic in English.
            for term in topics[:3]:
                books = await _find(term, 1)
                if books:
                    used = term
                    break
    except Exception as error:
        logger.warning("Catalogue search failed: %r", error)
        return JSONResponse({"ok": False, "error": "The catalogue is not responding. Please try again in a minute."}, status_code=502)
    fields = ("title", "author", "year", "classification_number", "available_count", "url")
    return {
        "ok": True,
        "books": [{f: (b.get(f).rstrip(" ,") if f in ("title", "author") else b.get(f)) for f in fields} for b in books],
        "more": len(books) == PAGE_SIZE,
        "used": used,
        # Few results in Russian or Kazakh: offer the English topic too.
        "also": topics[0] if books and used == query and not query.isascii() and topics else "",
    }
