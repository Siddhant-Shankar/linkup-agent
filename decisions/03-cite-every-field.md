# Decision 3: Every field gets a source, and an honest null beats a confident guess

Decided 2026-12-02.

Every answer field carries the URL it came from and a quote from that page, or it is null with a reason. Before returning, we check that each URL was actually seen in this run and, from medium up, that each quote really appears on the page.

A wrong answer with a convincing citation is the worst outcome for a search product. Being right about "not found" is worth more than a guess, and it is cheap to verify.
