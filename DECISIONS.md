# Decisions

A running log of the choices we've made and why. Newest at the bottom.

## Request and response shape: copy the docs, don't invent

Our agent should take requests and return responses in the same shape the official docs describe, out of the box. Exa Agent's docs define the request (`query`, `effort`, `outputSchema`, `input.data`) and the response (`output.text`, `output.structured`, `output.grounding`, cost and usage). Linkup's docs define the `/search` and `/fetch` calls our tools wrap.

We're not designing our own format. If someone already uses Exa Agent, they should be able to point the same request at ours and get back something they can read the same way. It also keeps the benchmark fair: both agents get the exact same input, and we compare outputs field by field instead of writing glue code to translate between them.

If the docs are unclear on a field, we ask for the docs (Sidhant has them) rather than guess.
