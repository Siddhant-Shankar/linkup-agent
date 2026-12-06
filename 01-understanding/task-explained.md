# The Linkup take-home, in plain language

Source: [Linkup_Agent_Take-Home.pdf](../00-problem-statement/Linkup_Agent_Take-Home.pdf)

## The one-sentence version

Build your own research agent that can only search the web through Linkup, race it against Exa's commercial research agent on the same questions at the same price level, and write an honest report on who wins, who loses, and why.

## What a "research agent" is here

You give it a question. It decides what to search for, reads some pages, maybe searches again, and then writes an answer with links to where it found each fact. Exa sells this as a product called Exa Agent. Linkup sells the raw search and page-reading tools, but not the agent on top. The task is to build that missing agent on Linkup and see how it stacks up.

## Part 1: build the agent

The agent may use any LLM, but its only web tools are Linkup's `/search` and `/fetch`. It must take four inputs:

| Input | What it means | Example |
|---|---|---|
| `query` | The research task | "Who founded Acme Robotics and where is it based?" |
| `effort` | `low`, `medium` or `high`. Higher must really dig deeper and really cost more | low = a few quick searches, high = many rounds |
| `outputSchema` (optional) | A JSON shape the answer must fit. Every field needs a source URL | `{ founder: string, hq_city: string }` |
| `input.data` (optional) | A table of rows to fill in ("enrichment") | 20 company names; fill in founder and HQ for each |

Every run must also return a **trace**: each tool call it made, tokens used, cost in dollars, and time taken. How the loop works inside is up to us.

## Part 2: run a fair race against Exa Agent

1. Write a set of benchmark tasks. They give 30 sample tasks, and say writing our own may help us win.
2. Run both agents on the same tasks at matching effort levels.
3. Measure what the search industry cares about: answer quality (an LLM can grade it), latency, cost, and anything else that matters.
4. Explain the results:
   - Where the two agents disagree, and the cause of each disagreement, read from the traces. The PDF names four causes: **retrieval** (the search didn't find it), **reading** (found it but misread the page), **reasoning** (read it right but concluded wrong), or **harness** (the loop or budget logic got in the way).
   - Where Linkup's search index beats or trails Exa's.
   - The single harness change that would help most.
   - What Linkup should build next.

They want us to try to win, but honestly. "Don't rig the bench in an obvious way, but show me your tricks."

## What to hand in (within 72 hours)

1. **A GitHub repo** shared with them: the agent, the benchmark runner, the raw results with traces, and a README that gets someone from `git clone` to a first result in **5 minutes**.
2. **A results table plus our interpretation** in the README: why Linkup wins, why it loses, what Linkup should build.
3. **The full, unedited coding-agent sessions** (Claude Code etc.), dead ends included, added to the repo. They want to see how we work with an AI coding agent.

## Practical notes from the PDF

- Linkup credits are unlimited.
- Exa gives $20 free per account, which they say covers about 500 tasks. Making more accounts is fine, and the hiring manager offers to help if credits run short.
- This is the job itself: build the harness, run fair evals, and turn results into something sales can use and product can fix.

## Why this matters for how we build

The grader is reading for three things: a working, easy-to-run agent; a benchmark a skeptic would trust; and sharp analysis that names causes, not just scores. The analysis section is probably worth as much as the code.
