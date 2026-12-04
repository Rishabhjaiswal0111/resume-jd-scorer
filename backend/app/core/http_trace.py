"""Every request to an outside service becomes one `api_calls` row (ADR-0011).

`traced_client()` builds an httpx client whose transport records each request after its
answer: service, operation, status / error reason, duration, YouTube quota units, and the
call context (who and why, app/core/call_context.py). The row is written in its own short
transaction; a failure to record is logged and never breaks the call.

Never stored: the query string as a whole (it carries the API key). Only the path and a few
named, harmless parameters (the search text, how many ids) go into `detail`.
"""

import json
import time
from dataclasses import dataclass
from typing import Any

import httpx
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.call_context import current
from app.core.logging import get_logger
from app.core.timing import elapsed_ms

log = get_logger(__name__)

# Parameters safe and useful to keep (never "key", tokens, ...).
_KEEP_PARAMS = (
    "q",
    "part",
    "action",
    "search",
    "srsearch",
    "titles",
    "type",
    "maxResults",
    "query",  # JSearch
    "date_posted",
    "country",
)
YOUTUBE_PATHS = {
    # path -> (operation, quota units). Both cost 1 unit (search from its own daily bucket);
    # a refused call still costs it (YouTube's quota docs, read 2026-11-26).
    "/youtube/v3/search": ("search.list", 1),
    "/youtube/v3/videos": ("videos.list", 1),
    "/youtube/v3/channels": ("channels.list", 1),
}


@dataclass(frozen=True)
class Described:
    service: str
    operation: str
    units: int | None
    detail: dict[str, Any]


def describe(request: httpx.Request) -> Described:
    """What a request is, in the report's words."""
    url = request.url
    host = url.host
    params = url.params
    detail: dict[str, Any] = {k: params[k][:200] for k in _KEEP_PARAMS if k in params}
    if "id" in params:  # videos.list: how many ids, not the ids themselves
        detail["ids"] = len([i for i in params["id"].split(",") if i])
    if host == "www.googleapis.com" and url.path in YOUTUBE_PATHS:
        operation, units = YOUTUBE_PATHS[url.path]
        return Described("youtube", operation, units, detail)
    if host == "news.google.com":
        return Described("google_news", "rss_search", None, detail)
    if host.endswith(("wikidata.org", "wikipedia.org")):
        operation = params.get("action") or url.path.rsplit("/", 2)[-2] or url.path
        return Described("wikimedia", f"{host.split('.')[-2]}:{operation}", None, detail)
    if host == "api.openwebninja.com" and url.path.startswith("/jsearch/"):
        # 1 credit a page (num_pages=1 always); the ledger is jsearch_calls (ADR-0017).
        return Described("jsearch", url.path.removeprefix("/jsearch/"), 1, detail)
    if host.endswith("openrouter.ai"):
        return Described("openrouter", url.path, None, detail)
    return Described(host, f"{request.method} {url.path[:100]}", None, detail)


def _error_reason(response: httpx.Response) -> str | None:
    """Google APIs say why in the body: {"error": {"errors": [{"reason": "quotaExceeded"}]}}."""
    try:
        body = json.loads(response.content)
    except (ValueError, UnicodeDecodeError):
        return None
    error = body.get("error") if isinstance(body, dict) else None
    if not isinstance(error, dict):
        return None
    for item in error.get("errors") or []:
        if isinstance(item, dict) and item.get("reason"):
            return str(item["reason"])[:64]
    return None


class TracedTransport(httpx.AsyncBaseTransport):
    def __init__(
        self,
        inner: httpx.AsyncBaseTransport,
        sessionmaker: async_sessionmaker[AsyncSession] | None = None,
    ) -> None:
        self._inner = inner
        self._sessionmaker = sessionmaker

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        started = time.perf_counter()
        try:
            response = await self._inner.handle_async_request(request)
        except httpx.TimeoutException:
            await self._record(request, None, "timeout", started)
            raise
        except httpx.HTTPError as error:
            await self._record(request, None, f"network:{type(error).__name__}"[:64], started)
            raise
        outcome = "ok"
        if response.status_code >= 400:
            await response.aread()  # small error bodies; read once, kept for the caller
            outcome = _error_reason(response) or f"http_{response.status_code}"
        elif response.status_code >= 300:
            outcome = f"http_{response.status_code}"
        await self._record(request, response.status_code, outcome, started)
        return response

    async def aclose(self) -> None:
        await self._inner.aclose()

    async def _record(
        self, request: httpx.Request, status: int | None, outcome: str, started: float
    ) -> None:
        from app.db.models import ApiCall  # the models import call_context; avoid a cycle

        try:
            what = describe(request)
            ctx = current()
            row = ApiCall(
                service=what.service,
                operation=what.operation[:120],
                method=request.method,
                host=request.url.host[:255],
                path=request.url.path[:2000],
                detail=what.detail,
                status_code=status,
                outcome=outcome,
                units=what.units,
                duration_ms=elapsed_ms(started),
                trigger=ctx.trigger,
                origin=ctx.origin,
                user_id=ctx.user_id,
                job_id=ctx.job_id,
                prep_fetch_id=ctx.prep_fetch_id,
                context=ctx.extra,
            )
            sessionmaker = self._sessionmaker
            if sessionmaker is None:
                from app.db.session import get_sessionmaker

                sessionmaker = get_sessionmaker()
            async with sessionmaker() as session:
                session.add(row)
                await session.commit()
        except Exception:
            log.exception("api_call_not_recorded", host=request.url.host)


def traced_client(
    *,
    transport: httpx.AsyncBaseTransport | None = None,
    sessionmaker: async_sessionmaker[AsyncSession] | None = None,
    **kwargs: Any,
) -> httpx.AsyncClient:
    """An httpx client that records every request it sends. `transport`: tests pass a fake."""
    inner = transport or httpx.AsyncHTTPTransport()
    return httpx.AsyncClient(transport=TracedTransport(inner, sessionmaker), **kwargs)
