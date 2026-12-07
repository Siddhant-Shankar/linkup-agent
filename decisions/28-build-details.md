# Decision 28: Four build details from the first build session

Decided 2026-12-06 (Sidhant accepted all four, as written in HANDOFF.md).

These came up while building M0 and are small, but each one changes what the code does or what the benchmark can rely on.

## 1. Python is pinned to 3.12

- BUILD.md says 3.12, though 3.14 is installed on the laptop. uv installed 3.12.15, and the Docker image will use 3.12 too.
- The anthropic SDK (2.17) uses `httpx2` internally. Our Linkup client uses plain `httpx`, kept separate.

## 2. Linkup's search filters work, and results carry dates

- Checked live: `maxResults`, `fromDate` and `includeDomains` all work, and each result carries `publishedAt`.
- So the "current or latest" check (decision 27, T4) can rely on a dated search with `fromDate` 12 months back, and the model sees each hit's date.

## 3. A fifth citation status: `value_not_in_quote`

- Decision 24's `citation_status` enum had four values. We add `value_not_in_quote`: the quote is on the page, but it doesn't contain the value's digits.
- That is a different failure from a quote that isn't on the page at all, and the disagreement labels (decision 15) need to tell them apart.
- No migration exists yet, so adding it now costs nothing. The enum in the first Alembic migration will have five values.

## 4. A quote may cite a search snippet, not only a fetched page

- `PageStore.text_for(url)` returns the fetched page if there is one, else the longest search snippet seen for that URL. The verifier checks quotes against that text.
- At low effort there are only 2 fetches, and in the probes most answers came straight from search results.
- The URL still has to have been seen in this run, and the quote still has to be on the text we hold, so nothing unchecked gets through.
