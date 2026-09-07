"""DOI -> verified structured reference metadata via the free, keyless
CrossRef REST API. Mirrors Zotero's own approach for its EPUB path
(regex-scan extracted text for an embedded DOI, then resolve it against
an external source) rather than trying to parse full bibliographic detail
out of loosely-formatted extracted reference text -- see reference_agent.py
for the regex-heuristic fallback used when no DOI is present at all.
"""

import logging
import re

import httpx

logger = logging.getLogger(__name__)

# Same pattern Zotero's EPUB recognizer uses (lezer-latex investigation
# aside, this one's from recognizeDocument.js): a DOI is "10." + a 4+
# digit registrant code + "/" + a suffix that stops at whitespace or a
# trailing sentence-ending character often glued on by extraction.
DOI_RE = re.compile(r'\b10\.[0-9]{4,}/[^\s&"\']*[^\s&"\'.,)]')

CROSSREF_TIMEOUT = 6.0


def extract_doi(text: str) -> str | None:
    m = DOI_RE.search(text or "")
    return m.group(0) if m else None


def _crossref_date_to_csl(date_parts_field) -> dict | None:
    if not date_parts_field or not date_parts_field.get("date-parts"):
        return None
    return {"date-parts": date_parts_field["date-parts"]}


async def lookup_doi(doi: str) -> dict | None:
    """Returns a CSL-JSON-shaped dict on success, or None on any failure
    (network error, unknown DOI, malformed response) -- callers should
    fall back to their own extracted/parsed data, never block on this."""
    url = f"https://api.crossref.org/works/{doi}"
    try:
        async with httpx.AsyncClient(timeout=CROSSREF_TIMEOUT) as client:
            resp = await client.get(url, headers={"User-Agent": "AutoLaTeX/1.0 (mailto:support@example.com)"})
        if resp.status_code != 200:
            return None
        msg = resp.json().get("message")
        if not msg:
            return None
    except Exception:
        logger.info("CrossRef lookup failed for DOI %s", doi, exc_info=True)
        return None

    authors = [
        {"family": a.get("family", ""), "given": a.get("given", "")}
        for a in msg.get("author", []) if a.get("family")
    ]
    container = msg.get("container-title") or []
    issued = (
        _crossref_date_to_csl(msg.get("issued"))
        or _crossref_date_to_csl(msg.get("published-print"))
        or _crossref_date_to_csl(msg.get("published-online"))
    )
    titles = msg.get("title") or []

    result = {
        "type": "article-journal",
        "title": titles[0] if titles else "",
        "DOI": msg.get("DOI", doi),
    }
    if authors:
        result["author"] = authors
    if container:
        result["container-title"] = container[0]
    if issued:
        result["issued"] = issued
    if msg.get("volume"):
        result["volume"] = msg["volume"]
    if msg.get("issue"):
        result["issue"] = msg["issue"]
    if msg.get("page"):
        result["page"] = msg["page"]
    if msg.get("publisher"):
        result["publisher"] = msg["publisher"]

    return result if result.get("title") else None
