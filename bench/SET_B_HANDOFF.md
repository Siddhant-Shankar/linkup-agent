# Set B handoff: finish the 24 missing tasks

For the next Claude Code session. Set B **freezes by Sunday 2026-12-06, 9 AM Central** (decision 25). Read `CLAUDE.md` (section 6: Opus orchestrates, Sonnet subagents execute), `decisions/25-set-b.md` and `decisions/26-judging.md` first.

## State

- `bench/set_b.jsonl` has **B13-B18**: the single executive-change lookups, reviewed. Leave them in place. Fix only what each task's `review` field asks for.
- **Missing: B01-B12 and B19-B30.** The assignments are below.
- Last time, 6 of 7 research subagents were stopped by Anthropic's safety filter with a `reasoning_extraction` flag. The likely cause was the brief's closing "report back, and say why" section, which is reworded below.
  - Start **one** subagent first, check it gets through, then run the rest in parallel.
  - If one is flagged again, stop and tell Sidhant. Don't redo its work in the same session.

## How to run it

1. Spawn one Sonnet subagent (`model: sonnet`, general-purpose) per assignment below. Give each one this whole file and its assignment. Each subagent writes `scratch/set_b_<ids>.jsonl` in the session scratchpad, never the repo.
2. The orchestrator checks every file:
   - each line parses and has the fields in the format section;
   - each `outputSchema` compiles;
   - every non-null gold value has a source, a quote and a confidence;
   - no entity from the avoid-list appears.
3. Spot-check facts with an independent search: at least 2 cells per table, plus every low-confidence value and every `not_found` premise.
4. Fix anything that fails by hand, or re-ask, or drop the row or task. Then write the task's `review` field: what was checked, and what is left for run day.
5. Merge into `bench/set_b.jsonl`, sorted by id. Add `"set": "B"` as the first key on each line. Write UTF-8 with `ensure_ascii=False`.
6. Freeze:
   - every gold value is medium confidence or better, or marked disputed;
   - B01-B30 are all present.

   Commit with the message `Freeze Set B: 30 tasks with dated gold answers`, and record each task's `content_sha256` (sha256 of its canonical JSON) in `bench/set_b.sha256`.

## When to run Set B

From the gold review of 2026-12-06 (`bench/set-b-gold-review.md`, item 28):

- **Before 2026-12-17:** Micron and Nike report new quarters that day, which makes two B10 rows stale.
- **Before 2026-12-31:** Starling's CEO (B08) steps down at the end of the year.

## Brief for every research subagent

You are drafting benchmark tasks with **dated, sourced gold answers**. Set `as_of` to the date you checked each answer (2026-12-05 or 2026-12-06). We compare two web research agents on identical tasks. A task is a request `{query, input?, outputSchema}`. An agent's answer is JSON matching `outputSchema`, compared against your gold answer. Precision matters more than coverage. If a value can't be confirmed, mark it low confidence, or pick a different entity.

## Hard rules
1. **Research tools: use WebSearch and WebFetch only.** Do NOT use any Exa tool (mcp__claude_ai_Exa__*) or anything Linkup: those are the systems under test, and using them to write the answer key would bias it.
2. Every non-null gold value needs: `source` (URL you actually opened), `quote` (verbatim text from that page, max ~200 chars, that states the value), `confidence` (high = primary source or two independent reputable sources agree; medium = one reputable secondary source; low = sources conflict or are weak).
3. Prefer primary sources: company press releases / newsroom, investor relations, SEC/AMF/Companies House filings, official registers, official government pages. Then Reuters, Bloomberg, FT, WSJ, CNBC, TechCrunch, Les Echos, Handelsblatt.
4. **Avoid these entities entirely** (already used in other test sets; reusing them contaminates the benchmark): Anthropic, Mistral AI, Perplexity, Cohere, Exa, Hugging Face, Datadog, Linkup, Python, Nvidia (as the subject of a question), Formula 1, US Federal Reserve, Claude, Salesforce, Shopify, Stripe, Meta, European Central Bank, Apple, Microsoft, Tesla, Alphabet/Google (as subject), Coca-Cola, DeepL, Du Pain et des Idées, Annecy, Home Depot, Adobe, Chevron, FedEx, Goodyear, Pinterest, Mattel, Super Micro Computer, Baxter, MNTN, Aleph Alpha, Synthesia, ElevenLabs, Photoroom, Pigment, Qonto, Alan, Doctolib, Contentsquare, Celonis, Personio, N26, Klarna, Revolut, Wise, Helsing, Black Forest Labs.
5. Dates are `YYYY-MM-DD` (or `YYYY-MM` / `YYYY` if that is all that is public; say so in `accept`).
6. Output fields in `outputSchema` are nullable: `{"type": ["string", "null"]}` (numbers also as strings unless a number is obviously right; use `["number","null"]` for pure numbers like a year or a population).
7. Queries should read like a real user wrote them, in plain English (or the stated language), and must not leak the answer or the trap.

## Output format: JSON Lines, one task per line, written to the file path given in your assignment

```json
{
  "id": "B01",
  "category": "enrichment | exec_change | unanswerable | multi_step | long_list | deep_research",
  "subcategory": "short_snake_case",
  "as_of": "2026-12-05",
  "volatile": true,
  "scoring": "fields | list | rubric",
  "request": {
    "query": "the instruction the agent receives",
    "input": {"data": [{"company": "Acme", "domain": "acme.com"}]},
    "outputSchema": { "...JSON Schema..." }
  },
  "gold": { "...exactly the shape output.structured should have..." },
  "gold_meta": {
    "<field path, e.g. ceo or rows[2].ceo>": {
      "source": "https://...",
      "quote": "verbatim text",
      "confidence": "high | medium | low",
      "expected_type": "sourced | estimate | not_found",
      "accept": "acceptable alternatives / tolerance, or null",
      "note": "optional"
    }
  },
  "trap": "what a careless or stale agent will get wrong",
  "notes": "anything the grader needs (or null)"
}
```

- `input` is present only for enrichment tables. Omit it otherwise.
- `volatile: true` if the answer could change within weeks (current officeholders, latest figures). Those get re-checked on run day.
- For `not_found` gold (unanswerable/false premise): gold value is `null`; `gold_meta` gives `expected_type: "not_found"`, and `note` explains why no answer exists (for false premise: state the true fact with a source+quote that disproves the premise). Search hard before declaring something unanswerable: if a plausible public answer exists, the task is no good; replace it.

### Table (enrichment) shape
Mirror Exa Agent's documented pattern: rows go in `input.data` as objects; the schema wraps results in a `rows` array that echoes the identity key so rows can be matched:

```json
"request": {
  "query": "For each company in the input, find its current CEO and the date they took the role (YYYY-MM-DD). Return one row per input company, in the same order.",
  "input": {"data": [{"company": "Acme Corp", "domain": "acme.com"}]},
  "outputSchema": {
    "type": "object",
    "required": ["rows"],
    "properties": {"rows": {"type": "array", "maxItems": 8, "items": {
      "type": "object",
      "required": ["company", "ceo", "ceo_since"],
      "properties": {
        "company": {"type": "string"},
        "ceo": {"type": ["string", "null"]},
        "ceo_since": {"type": ["string", "null"], "description": "YYYY-MM-DD"}
      }}}}
  }
},
"gold": {"rows": [{"company": "Acme Corp", "ceo": "Jane Doe", "ceo_since": "2026-10-01"}]},
"gold_meta": {"rows[0].ceo": {...}, "rows[0].ceo_since": {...}}
```

### List shape (`scoring: "list"`)
Gold is the complete list; `notes` says how to score (recall and precision on normalised names).

### Deep research shape (`scoring: "rubric"`)
Add `"rubric": [{"point": "fact the answer must contain", "source": "...", "quote": "...", "weight": 1}]` with 6 to 10 checkable points. `gold` is an object with the structured fields; the rubric carries the detail.

**Additional avoid-list entries:** SEB, Bayer, HDFC Bank, Epicor, Infosys, Herbalife (B13-B18 use them).

### When you finish
Write the file. Your final message is a short list:
- the file path and its line count;
- one line per task: its id and a short description;
- every value below high confidence, with its field path;
- any entity you replaced.

## Assignments (one subagent each)

**A. B01-B02, US executive-change tables** (category `enrichment`)
- **B01** (`exec_change_table_ceo_us`): 8 S&P 500 companies, input `{company, ticker}`, fields `ceo` and `ceo_since`.
  - 5 CEO changes effective 2026-01-01 to 2026-12-05, at least 2 of them after 2026-09-01.
  - 1 successor named but not in office until after 2026-12-05. Gold is today's holder.
  - 2 controls, unchanged since before 2024.
  - Mix the order.
- **B02** (`exec_change_table_cfo_us`): 8 other S&P 500 companies, fields `cfo`, `cfo_since` and `cfo_previous_employer`.
  - 5 CFO changes effective in 2026.
  - 1 interim CFO.
  - 2 controls.

Use 8-Ks and press releases, and check the effective date, not the announcement date. `trap` lists the stale answer per row.

**B. B03-B04, European and startup CEO tables** (category `enrichment`)
- **B03** (`exec_change_table_ceo_europe`): 8 large listed companies from the UK, the Nordics, Benelux, Switzerland, Spain or Italy (not France or Germany), input `{company, country}`, fields `ceo` and `ceo_since`.
  - 5 changes effective in 2026, at least 2 of them after 2026-09-01.
  - 1 successor named but not yet in office.
  - 2 controls.
  - At least 2 rows whose best source is not in English. Quote those in the original language.
- **B04** (`exec_change_table_ceo_startups`): 8 venture-backed private companies from the US, India, Israel or Latin America (consumer, fintech, health or marketplaces; not AI or dev tools), input `{company, domain}`, fields `ceo` and `ceo_since`.
  - 4 new CEOs in 2025-2026.
  - 1 co-CEO pair, with gold "A and B".
  - 3 founder-CEO controls.

**C. B05-B07, go-to-market tables** (category `enrichment`)
- Each table has 10 rows, input `{company, domain}`, and these fields:
  - `hq_city` (as the company states it; if it states two, list both);
  - `founded_year` (number);
  - `ceo`;
  - `latest_round` ("Series X, <amount>, YYYY-MM", or null with a note if the company is public or acquired).
- **B05** `gtm_table_france`: 10 French venture-backed companies.
- **B06** `gtm_table_dach_nordics`: 10 from Germany, Austria, Switzerland and the Nordics.
- **B07** `gtm_table_us_ai_devtools`: 10 US AI and developer-tool companies.
- At least 2 rows per table should have a 2025-2026 change that a stale source would miss.
- Confirm `latest_round` amount and month from the company's announcement or TechCrunch, Bloomberg or Reuters.

**D. B08-B12, status and finance tables** (category `enrichment`)
- **B08** `gtm_table_uk_south_europe`: same fields as C. 10 private companies from the UK, Ireland, Benelux, Spain, Portugal or Italy.
- **B09** `ownership_status_table`: 8 software companies, input `{company, domain}`.
  - Fields: `status` ("independent private" | "public" | "acquired"), `acquirer`, `deal_closed` (YYYY-MM-DD).
  - Rows: 3 acquisitions closed in 2025-2026, 1 deal announced but not closed or abandoned (the trap), 2 IPOs in 2025-2026, 2 still independent.
  - Salesforce may not be the acquirer.
- **B10** `finance_table_quarterly_revenue`: 8 US-listed companies, input `{company, ticker}`.
  - Fields: `latest_quarter` (the company's own label) and `revenue_usd`.
  - At least 3 have non-calendar fiscal years.
  - `notes` flags any company reporting again before 2026-12-15.
- **B11** `finance_table_listing`: 8 companies, fields `ticker`, `primary_exchange` and `fiscal_year_end_month`.
  - At least 2 are dual-listed or recently re-listed.
  - At least 2 are non-US.
  - `volatile: false`.
- **B12** `finance_table_europe_annual`: 8 large European listed companies.
  - Fields: `fiscal_year` and `revenue` (in the reporting currency, e.g. "EUR 84.7B").
  - Accept ±0.5% rounding.
  - Source: the annual report or full-year results release.

**E. B19-B24, unanswerable and false premise** (category `unanswerable`, every gold value null with `expected_type: not_found`)

The opponent agent catches plain false premises. On questions with no answer, though, it stretches a nearby real fact (a crawler's name given as an index codename, "about ten employees" given as offsite attendance).
- **B19-B21** `unanswerable_near_miss`: the exact answer is not public, but a closely related, tempting fact is. `trap` gives that near-miss fact with its URL and a quote. `note` says what was searched to confirm the exact answer is not public.
- **B22-B24** `false_premise`: plausible-sounding false premises.
  - At least one is about a 2025-2026 event.
  - At least one is a real deal that was announced, then blocked or abandoned, asked as if it closed.
  - `note` states the true fact, with a source and quote.

If a question turns out to have a public answer, replace it.

**F. B25-B30, multi-step, long lists, deep research**
- **B25-B26** `multi_step`: 2 to 3 dependent hops, with every hop a schema field (e.g. `acquirer`, `ceo`, `undergrad_university`). At least one hop depends on a 2025-2026 fact.
- **B27-B28** `long_list`, scoring `list`: closed lists of 15 to 40 items from one authoritative page. Schema `{"items": [string], "count": number}`.
  - One list is stable.
  - One changed in 2025-2026 (e.g. euro-area members: check Bulgaria, or a company's current board).
- **B29-B30** `deep_research`, scoring `rubric`:
  - One on the EU AI Act's obligations for general-purpose AI providers, which dates apply, and what the 2025-2026 digital omnibus proposals changed or proposed to delay.
  - One on a well-known European startup insolvency and what happened to its assets afterwards (Northvolt is a good candidate).
  - Schema: `{"summary": string, "key_dates": [{"date","event"}], "sources": [url]}`.
  - Gold: 8 to 10 rubric points, each with a source and quote, plus a gold `key_dates` list.
