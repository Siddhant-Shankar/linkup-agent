"""Async client for Linkup /search and /fetch. The agent's only web access.

No budget logic here: tools.py admits each call through the Ledger first and traces it.
Retries twice on 429 and 5xx (and on network errors), with a short backoff.
"""
from __future__ import annotations

import asyncio
import os
import time
from dataclasses import dataclass

import httpx

from .types import Hit

BASE_URL = "https://api.linkup.so/v1"
RETRY_STATUS = {429, 500, 502, 503, 504}


class LinkupError(RuntimeError):
    pass


@dataclass(frozen=True)
class SearchResult:
    hits: list[Hit]
    ms: int


@dataclass(frozen=True)
class FetchResult:
    text: str
    ms: int
    render_js: bool


class LinkupClient:
    def __init__(self, api_key: str | None = None, timeout: float = 45.0, retries: int = 2,
                 base_url: str = BASE_URL, transport: httpx.AsyncBaseTransport | None = None):
        key = api_key or os.environ.get("LINKUP_API_KEY")
        if not key:
            raise LinkupError("LINKUP_API_KEY is not set")
        self.retries = retries
        self._http = httpx.AsyncClient(
            base_url=base_url, timeout=timeout, transport=transport,
            headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
        )

    async def aclose(self) -> None:
        await self._http.aclose()

    async def __aenter__(self) -> LinkupClient:
        return self

    async def __aexit__(self, *exc) -> None:
        await self.aclose()

    async def _post(self, path: str, body: dict) -> dict:
        last: Exception | None = None
        for attempt in range(self.retries + 1):
            try:
                r = await self._http.post(path, json=body)
            except (httpx.TimeoutException, httpx.TransportError) as e:
                last = e
            else:
                if r.status_code < 400:
                    return r.json()
                last = LinkupError(f"{path} HTTP {r.status_code}: {r.text[:300]}")
                if r.status_code not in RETRY_STATUS:
                    raise last
            if attempt < self.retries:
                await asyncio.sleep(0.5 * 2 ** attempt)
        raise LinkupError(f"{path} failed after {self.retries + 1} tries: {last!r}") from last

    async def search(self, query: str, depth: str = "standard", *, max_results: int = 8,
                     from_date: str | None = None, to_date: str | None = None,
                     include_domains: list[str] | None = None,
                     exclude_domains: list[str] | None = None) -> SearchResult:
        body: dict = {"q": query, "depth": depth, "outputType": "searchResults", "maxResults": max_results}
        if from_date:
            body["fromDate"] = from_date
        if to_date:
            body["toDate"] = to_date
        if include_domains:
            body["includeDomains"] = include_domains
        if exclude_domains:
            body["excludeDomains"] = exclude_domains
        t0 = time.perf_counter()
        data = await self._post("/search", body)
        ms = int((time.perf_counter() - t0) * 1000)
        hits = []
        for x in data.get("results") or []:
            url = x.get("url")
            if not url:
                continue
            hits.append(Hit(url=url, title=x.get("name") or "", snippet=x.get("content") or "",
                            published_at=x.get("publishedAt") or x.get("published_at")))
        return SearchResult(hits=hits[:max_results], ms=ms)

    async def fetch(self, url: str, render_js: bool = False) -> FetchResult:
        t0 = time.perf_counter()
        data = await self._post("/fetch", {"url": url, "renderJs": render_js})
        ms = int((time.perf_counter() - t0) * 1000)
        return FetchResult(text=data.get("markdown") or "", ms=ms, render_js=render_js)
