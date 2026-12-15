# The architecture in 8 drawings

Simple enough to draw by hand. Draw them in order: each one opens up a box from an earlier drawing.

**Short on time?** Draw 1, 2 and 3. They explain the agent.

The example throughout is a real run: *"Who is the CEO of Doctolib?"* at low effort.

| # | Drawing | The question it answers |
|---|---|---|
| 1 | The whole system | What are the pieces? |
| 2 | The agent loop | How does it find an answer? |
| 3 | The citation check | Why trust the answer? |
| 4 | The budget | What stops it overspending? |
| 5 | Tables | How does it fill many rows cheaply? |
| 6 | The live demo | What happens when I press send? |
| 7 | The benchmark | How did we compare with Exa? |
| 8 | Scaling up | What changes with many users? (not built) |

---

## 1. The whole system

```
                                   ┌──────────┐
                              ┌───>│  Claude  │  thinks
 ┌──────────┐    ┌─────────┐  │    └──────────┘
 │ Question │───>│  AGENT  │──┤
 └──────────┘    └────┬────┘  │    ┌──────────┐
                      │       └───>│  Linkup  │  searches the web
                      v            └──────────┘
              ┌───────────────┐
              │ Answer        │
              │ + source      │
              │ + quote       │
              └───────────────┘
```

**Say:** "The agent is our own Python. Claude decides what to do, Linkup is its only way to reach the web, and every answer comes back with a source and a quote."

**Example:** the answer was *Stanislas Niox-Chateau*, with Doctolib's own site as the source.

---

## 2. The agent loop

This opens up the AGENT box.

```
 ┌──────────────┐
 │ First search │   the question, exactly as typed
 └──────┬───────┘
        v
 ┌──────────────┐   need more    ┌─────────────────┐
 │ Claude reads │───────────────>│ Search or fetch │
 │ and decides  │<───────────────│ a page          │
 └──────┬───────┘    results     └─────────────────┘
        │ ready
        v
 ┌──────────────┐
 │ Check it     │   drawing 3
 └──────┬───────┘
        v
     Answer
```

**Say:** "It searches once, then Claude goes round the loop until it has enough. Then our code checks the answer."

**Example:** the first search was enough, so it never went round the loop. One search, one Claude call, 8.6 seconds, $0.006.

**If asked what effort changes:** it's the same loop with a different model and bigger limits.

| | Low | Medium | High |
|---|---|---|---|
| Model | Haiku | Sonnet | Opus |
| Searches | 3 | 6 | 16 |
| Pages fetched | 2 | 6 | 15 |
| Cost cap | $0.025 | $0.10 | $0.50 |

**If asked about giving up too early:** if Claude says "not found" without trying again, or gives a "latest" answer without a recent source, the code sends it back once to search more.

---

## 3. The citation check

This opens up "Check it". It is plain code, not AI.

```
 Value + link + quote
          │
          v
 ┌──────────────────────┐  no
 │ Did we see the link  │──────┐
 │ in this run?         │      │
 └────────┬─────────────┘      │
          │ yes                │
          v                    │
 ┌──────────────────────┐  no  │     ┌───────────┐  still   ┌───────────┐
 │ Is the quote on      │──────┼────>│ One try   │─────────>│ Blank,    │
 │ that page?           │      │     │ to fix it │  fails   │ + reason  │
 └────────┬─────────────┘      │     └───────────┘          └───────────┘
          │ yes                │
          v                    │
 ┌──────────────────────┐  no  │
 │ Does the quote state │──────┘
 │ the value?           │
 └────────┬─────────────┘
          │ yes
          v
        Keep it
```

**Say:** "Three yes-or-no questions. If any answer is no, it gets one try to fix it, and then the field is left blank. We prefer a blank to a wrong answer."

**Example:** the quote was *"Stanislas Niox-Chateau is the CEO and co-founder of Doctolib."* It's on the page and contains the name, so the answer was kept.

**The weakness, worth saying yourself:** the check is too strict. On our own 30 tasks, at low and medium together, it rejected 48 right answers. That is the biggest reason we lost to Exa there.

---

## 4. The budget

Every call to Claude or Linkup goes through this gate first.

```
 ┌───────────┐     ┌──────────────┐  yes   ┌───────────┐
 │ Next call │────>│ Enough money │───────>│ Make the  │
 └───────────┘     │ and time?    │        │ call      │
                   └──────┬───────┘        └─────┬─────┘
                          │ no                   v
                          v                ┌───────────┐
                   ┌──────────────┐        │ Subtract  │
                   │ Stop and     │        │ the cost  │
                   │ answer now   │        └───────────┘
                   └──────────────┘
```

**Say:** "Each run has a spending cap equal to Exa's price, or double that for a table. A little money is always held back, so there's enough left to write the answer."

**Example:** the cap was $0.025. The search cost $0.005 and Claude cost $0.0008.

**If asked whether the cap is exact:** not quite. Claude's cost is estimated before each call, so a run can go slightly over. One table cost $0.2014 against a $0.20 cap.

---

## 5. Tables

For a request like "find the CEO and headquarters of these 20 companies".

```
 ┌─────────┐    ┌──────────────┐    ┌────────────┐    ┌─────────────┐
 │ 20 rows │───>│ Groups of 5: │───>│ Check each │───>│ Cells still │
 └─────────┘    │ 1 search     │    │ cell       │    │ empty?      │
                │ each         │    └────────────┘    └──────┬──────┘
                └──────────────┘                             │ yes
                                                             v
                                                      ┌─────────────┐
                                                      │ Small agent │
                                                      │ run per row │
                                                      └─────────────┘
```

**Say:** "First a cheap pass: one search covers five rows. Then we spend what's left only on the rows with gaps."

**Example:** 20 rows need 4 searches in the first pass, instead of 20.

**If asked what happens when the money runs out:** the cells that are left stay blank, with a reason.

---

## 6. The live demo

```
 ┌─────────┐  1. question      ┌──────────────┐  2. start   ┌───────┐
 │ Browser │──────────────────>│  Web server  │────────────>│ Agent │
 │         │<──────────────────│  (Render)    │<────────────│       │
 └─────────┘  4. live updates  └──────┬───────┘  3. steps   └───────┘
                                      │ 5. save
                                      v
                               ┌──────────────┐
                               │   Postgres   │
                               │   (Neon)     │
                               └──────────────┘
```

**Say:** "The server replies straight away and the agent works in the background. Each step is sent to the browser as it happens, and the run is saved."

**One detail to add:** the web server and the agent share one container, so draw a dotted box around both.

**If asked what stops abuse:** a demo key, two runs at a time, $0.50 per run and $5 per day.

Deployment details: [DEPLOYMENT.md](../DEPLOYMENT.md).

---

## 7. The benchmark

```
                  ┌───────────┐
               ┌─>│ Our agent │──┐
 ┌──────────┐  │  └───────────┘  │   ┌─────────────┐    ┌─────────┐
 │ Same     │──┤                 ├──>│ Same scorer │───>│ Results │
 │ 60 tasks │  │  ┌───────────┐  │   └─────────────┘    └─────────┘
 └──────────┘  └─>│ Exa Agent │──┘
                  └───────────┘
```

**Say:** "Both agents got the same questions, and the same scorer graded both. Fixed rules grade what they can. An AI judge that isn't told whose answer it is grades the rest."

**The 60 tasks:** 30 are Linkup's samples, unchanged. We wrote the other 30 and fixed the answers before either agent ran. All 60 ran at low, and smaller sets ran at medium and high.

**The result on our 30 tasks:** Exa was more accurate.

| Fields right, of 371 | Exa | Ours |
|---|---|---|
| Low | 335 | 306 |
| Medium | 350 | 312 |

---

## 8. Scaling up (not built)

Compare this with drawing 6. The agent moves out of the web server, and a queue goes in between.

```
 ┌─────────┐    ┌─────────────┐    ┌──────────┐    ┌──────────────┐
 │ Browser │───>│ Web servers │───>│  Queue   │───>│   Workers    │
 └─────────┘    └─────────────┘    │(Postgres)│    │ (run agents) │
                                   └──────────┘    └──────┬───────┘
                                                          │
                                                          v
                                                   ┌──────────────┐
                                                   │ Shared limit │
                                                   │   (Redis)    │
                                                   └──────┬───────┘
                                                          v
                                                   Claude + Linkup
```

**Say:** "Requests wait in a queue, and more waiting requests start more workers. All workers share one limit, because they share the same Claude and Linkup accounts."

**If asked why we need a queue:** today, a restart loses any run in progress. With a queue, another worker starts it again.

Full design: [scaling.md](scaling.md).
