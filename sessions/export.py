"""Copy this repo's Claude Code sessions into sessions/claude-code/, byte for byte.

    uv run python sessions/export.py           copy the transcripts, subagents included
    uv run python sessions/export.py --check   look for every .env value in the copies; prints names, never values

Downloaded PDFs are left out: they are other people's documents, not part of the conversation.
"""
from __future__ import annotations

import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "sessions" / "claude-code"


def copy() -> None:
    src = Path.home() / ".claude" / "projects" / re.sub(r"[^A-Za-z0-9]", "-", str(ROOT))
    files = [p for p in src.rglob("*") if p.is_file() and p.suffix != ".pdf" and "memory" not in p.relative_to(src).parts]
    if not files:
        sys.exit(f"no sessions found in {src}")
    for p in files:
        to = OUT / p.relative_to(src)
        to.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(p, to)
    print(f"{len(files)} files, {sum(p.suffix == '.jsonl' and p.parent == src for p in files)} sessions -> {OUT.relative_to(ROOT).as_posix()}")


def check() -> None:
    from dotenv import dotenv_values

    values = {k: v for k, v in dotenv_values(ROOT / ".env").items() if v and len(v) >= 12}
    if not values:
        sys.exit("no values of 12 or more characters in .env, so nothing was checked")
    files = [p for p in OUT.rglob("*") if p.is_file()]
    if not files:
        sys.exit("no exported sessions to check")
    found = [(k, p) for p in files for k, v in values.items() if v.encode() in p.read_bytes()]
    for k, p in found:
        print(f"FOUND {k} in {p.relative_to(ROOT).as_posix()}")
    print(f"checked {', '.join(values)} in {len(files)} files: {len(found)} found")
    sys.exit(bool(found))


if __name__ == "__main__":
    check() if "--check" in sys.argv else copy()
