"""Copy the files the hosted demo needs into a folder to push to a Hugging Face Docker Space.

    uv run python -m server.make_space ../research-agent-space

Only files tracked by git and listed here are copied, so .env, traces, session logs and the task PDF
can't end up in the Space. The folder's own .git is left alone; everything else in it is replaced.
"""
from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PATHS = ["Dockerfile", ".dockerignore", "pyproject.toml", "uv.lock", "alembic.ini", "src", "migrations", "server", "web",
         "bench/__init__.py", "bench/model.py", "bench/readme_tables.py",
         "results/bench/setA-v1/summary.json", "results/bench/setB-v2/summary_v2.json"]
CARD = """---
title: Research Agent, built on Linkup
emoji: 🔎
colorFrom: gray
colorTo: red
sdk: docker
app_port: 7860
pinned: false
---

"""


def main(target: str) -> int:
    out = Path(target).resolve()
    if out == ROOT or ROOT in out.parents or out in ROOT.parents:
        raise SystemExit("choose a folder outside this repository")
    if out.exists() and any(out.iterdir()) and not (out / ".git").is_dir():
        raise SystemExit(f"{out} has files in it and is not a git clone; choose the Space's clone or a new folder")
    out.mkdir(parents=True, exist_ok=True)
    for old in out.iterdir():
        if old.name != ".git":
            shutil.rmtree(old) if old.is_dir() else old.unlink()
    tracked = subprocess.run(["git", "ls-files", "-z", "--", *PATHS], cwd=ROOT, capture_output=True, check=True)
    files = [f for f in tracked.stdout.decode().split("\0") if f]
    for f in files:
        (out / f).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / f, out / f)
    # Hugging Face reads its settings from the top of README.md; the app reads the results text below them.
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    (out / "README.md").write_text(CARD + readme, encoding="utf-8", newline="\n")
    # Spaces refuse plain binary files: the fonts go through Git LFS.
    (out / ".gitattributes").write_text("* text=auto eol=lf\n*.woff2 filter=lfs diff=lfs merge=lfs -text\n",
                                        encoding="utf-8", newline="\n")
    print(f"{len(files) + 2} files in {out}")
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    sys.exit(main(sys.argv[1]))
