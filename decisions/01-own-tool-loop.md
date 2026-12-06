# Decision 1: Plain Python with our own tool-use loop

Decided 2026-12-02.

We write the agent ourselves in plain Python: a package `lagent` under `src/lagent` and the benchmark under `bench/`. The agent is our own loop on the Claude Messages API. Its only web tools are `linkup_search` and `linkup_fetch`, declared as ordinary Claude tools and executed by our own code. No MCP, no managed agent framework, no Temporal.

Owning the loop is what lets us enforce budgets, refuse calls past the cap, and log every single step. Exa Agent is only the opponent, called through its API with identical inputs. CLI first; everything (CLI, bench, any server) shares one `async run(params, on_event)` core.
