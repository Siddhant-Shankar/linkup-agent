"""PageStore: the pages fetched in one run, and every URL the run has seen.

A URL is "seen" when it came back in a search result or was fetched. The verifier only accepts
citations to seen URLs, and checks quotes against the stored page text.
"""
from __future__ import annotations

import hashlib
from datetime import date
from urllib.parse import urlsplit, urlunsplit

from .types import Page


def parse_date(value: str | None) -> date | None:
    """A Linkup publishedAt ('2026-11-17', '2026-11-17T09:30:00Z', ...) as a date, else None."""
    if not isinstance(value, str) or len(value) < 10:
        return None
    try:
        return date.fromisoformat(value[:10])
    except ValueError:
        return None


def norm_url(url: str) -> str:
    """Normalise a URL for comparison: lowercase scheme and host, drop fragment, 'www.', trailing slash."""
    u = urlsplit(url.strip())
    host = u.netloc.lower().removeprefix("www.")
    path = u.path.rstrip("/") or ""
    return urlunsplit((u.scheme.lower() or "https", host, path, u.query, ""))


class PageStore:
    def __init__(self) -> None:
        self._pages: dict[str, Page] = {}
        self._seen: set[str] = set()
        self.snippets: dict[str, str] = {}   # url -> search snippet, for citations to search results
        self.dates: dict[str, date] = {}     # url -> publishedAt from a search result

    def put(self, url: str, text: str, render_js: bool = False) -> Page:
        page_id = hashlib.sha1(f"{url}\n{text}".encode("utf-8")).hexdigest()[:16]
        page = Page(page_id=page_id, url=url, text=text, render_js=render_js)
        self._pages[norm_url(url)] = page
        self._seen.add(norm_url(url))
        return page

    def get(self, url: str) -> Page | None:
        return self._pages.get(norm_url(url))

    def mark_seen(self, urls: list[str] | set[str]) -> None:
        self._seen.update(norm_url(u) for u in urls)

    def add_snippet(self, url: str, snippet: str, published_at: str | None = None) -> None:
        key = norm_url(url)
        self._seen.add(key)
        if snippet and len(snippet) > len(self.snippets.get(key, "")):
            self.snippets[key] = snippet
        d = parse_date(published_at)
        if d is not None and (key not in self.dates or d > self.dates[key]):
            self.dates[key] = d

    def published(self, url: str) -> date | None:
        """The publish date a search result gave for this URL, if any (decision 29)."""
        return self.dates.get(norm_url(url))

    def was_seen(self, url: str) -> bool:
        return norm_url(url) in self._seen

    def text_for(self, url: str) -> str | None:
        """The text a quote can be checked against: the fetched page, else the search snippet."""
        page = self.get(url)
        if page is not None:
            return page.text
        return self.snippets.get(norm_url(url))

    def texts_for(self, url: str) -> list[str]:
        """Every text a quote for this URL may match: the fetched page and the search snippet."""
        out = []
        page = self.get(url)
        if page is not None and page.text:
            out.append(page.text)
        snip = self.snippets.get(norm_url(url))
        if snip:
            out.append(snip)
        return out

    @property
    def pages(self) -> list[Page]:
        return list(self._pages.values())
