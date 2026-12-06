# Decision 2: Effort levels: Exa's price is our hard cap, and one Claude model per level

Decided 2026-12-02 (model mapping confirmed by Sidhant).

Each effort level gets a hard dollar cap equal to Exa Agent's flat price for that level, covering Linkup calls and Claude tokens together: low $0.025, medium $0.10, high $0.50. Low runs on Claude Haiku 5.5, medium on Claude Sonnet 5.5, high on Claude Opus 5.5, with Haiku 5.5 condensing long pages at medium and high. Search, fetch, round and time limits per level are in CLAUDE.md section 2.

Matching Exa's price means every comparison is at equal cost, so "cost per correct answer" is a fair headline. For enrichment tables there is one cap for the whole table, 2 times Exa's price at the same effort, and the real cost is always reported against Exa's ([decision 27](27-agent-loop.md), T5; this replaced the earlier per-row budget on 2026-12-06).
