# Decision 13: Output stays valid against the caller's schema; citations go alongside

Decided 2026-12-06 (recommended option).

The PDF asks for "valid JSON with a source URL for every field" when an `outputSchema` is given. Wrapping each field as `{value, url, quote}` would break the caller's own schema. So `output.structured` validates against the caller's schema exactly, and a parallel citations object maps each field path to its URL and quote, mirroring Exa's `output.grounding` where the shapes allow. Every one of their 30 tasks lists output fields, so every task runs this way.
