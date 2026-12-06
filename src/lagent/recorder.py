"""Event sinks: write trace events to disk. A Postgres sink can join MultiSink later."""
from __future__ import annotations

import json
from pathlib import Path


class JsonlRecorder:
    """Appends each event as one JSON line to <out_dir>/<run_id>.jsonl.

    Page text is split out to <out_dir>/pages/<page_id>.md (written once); the
    JSONL line keeps only page_chars.
    """

    def __init__(self, out_dir: str | Path):
        self.out_dir = Path(out_dir)
        self.pages_dir = self.out_dir / "pages"
        self.pages_dir.mkdir(parents=True, exist_ok=True)
        self._files: dict[str, object] = {}

    def __call__(self, event: dict) -> None:
        event = dict(event)
        if "page_id" in event and "page_text" in event:
            text = event.pop("page_text")
            page_path = self.pages_dir / f"{event['page_id']}.md"
            if not page_path.exists():
                page_path.write_text(text, encoding="utf-8")
            event["page_chars"] = len(text)
        run_id = event["run_id"]
        fh = self._files.get(run_id)
        if fh is None:
            fh = open(self.out_dir / f"{run_id}.jsonl", "a", encoding="utf-8")
            self._files[run_id] = fh
        fh.write(json.dumps(event, ensure_ascii=False, sort_keys=False) + "\n")
        fh.flush()

    def close(self) -> None:
        for fh in self._files.values():
            fh.close()
        self._files.clear()

    def __enter__(self) -> JsonlRecorder:
        return self

    def __exit__(self, *exc) -> None:
        self.close()


class MultiSink:
    def __init__(self, *sinks):
        self.sinks = sinks

    def __call__(self, event: dict) -> None:
        for sink in self.sinks:
            sink(event)


def read_trace(path: str | Path) -> list[dict]:
    with open(path, encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]
