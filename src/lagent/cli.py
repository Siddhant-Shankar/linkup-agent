"""Command line: `lagent ping`, `lagent run`, `lagent task`."""
from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]


def _load_env() -> None:
    load_dotenv(ROOT / ".env")
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")


async def _ping() -> int:
    from .config import TIERS, linkup_cost
    from .ledger import Ledger
    from .linkup import LinkupClient
    from .llm import LLM
    from .recorder import JsonlRecorder
    from .trace import Tracer, new_run_id
    from .types import Effort

    with JsonlRecorder(ROOT / "traces" / "tmp") as rec:
        tracer = Tracer(new_run_id(), rec, keep=True)
        ledger = Ledger(TIERS[Effort.LOW], tracer=tracer)
        llm = LLM(ledger, tracer)
        async with LinkupClient() as lk:
            assert ledger.admit_linkup("search") is None
            res = await lk.search("Anthropic headquarters city", max_results=3)
            tracer.emit("tool_call", tool="search", args={"query": "Anthropic headquarters city"},
                        urls=[h.url for h in res.hits], cost_usd=linkup_cost("search"), ms=res.ms)
        print(f"linkup search: {res.ms} ms, ${linkup_cost('search')}, {len(res.hits)} hits, top: {res.hits[0].url if res.hits else '-'}")
        resp = await llm.turn(model="claude-haiku-5-5", effort="low", max_tokens=200, purpose="ping",
                              messages=[{"role": "user", "content": "Reply with the single word: pong"}])
        ev = tracer.events[-1]  # the llm_call event
        text = " ".join(b.text for b in resp.content if b.type == "text")
        print(f"claude haiku: {text.strip()!r}, {ev['ms']} ms, ${ledger.llm_usd:.6f}, "
              f"{resp.usage.input_tokens} in / {resp.usage.output_tokens} out")
        print(f"total ${ledger.spent:.6f}; trace traces/tmp/{tracer.run_id}.jsonl")
    return 0


def main(argv: list[str] | None = None) -> int:
    _load_env()
    ap = argparse.ArgumentParser(prog="lagent")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("ping", help="one Linkup search and one Haiku call, with latency and cost")
    a = ap.parse_args(argv)
    if a.cmd == "ping":
        return asyncio.run(_ping())
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
