# Decision 11: Two test sets plus a separate tuning set

Decided 2026-12-06 (recommended option).

- **Set A: their 30 sample tasks, run unchanged.** Nobody tunes on them. This is the "we didn't rig it" table.
- **Set B: 30 tasks of our own**, where we show what Linkup is good at and say why: enrichment tables with `input.data` 15 (10 go-to-market lookups, 5 finance), long lists 5, multi-step 5, deep research at high effort 3, unanswerable 2.
- **Tuning set: about 20 tasks** in the same six categories as theirs, used for development and never reused in A or B.

Results are reported as two separate tables. Gold answers for Set A and Set B are written and frozen before any test run. Their sample has no enrichment at all, so without Set B our strongest category would never be measured; keeping A untouched alongside it keeps us honest.
