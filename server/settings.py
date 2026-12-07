"""Demo settings, from environment variables only. Nothing here reads .env or prints a value."""
from __future__ import annotations

import os
import tempfile
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


@dataclass(frozen=True)
class Settings:
    demo_key: str = field(default="", repr=False)              # empty: every run is refused
    database_url: str | None = field(default=None, repr=False)  # None: runs are kept in memory
    max_concurrent: int = 2
    max_run_usd: Decimal = Decimal("0.50")
    daily_usd: Decimal = Decimal("5")
    max_run_s: float = 900                                      # a stuck run gives its slot back
    trace_dir: Path = Path(tempfile.gettempdir()) / "lagent-traces"
    static_dir: Path = ROOT / "web" / "dist"
    agent_version: str = "v2-frozen"
    missing: tuple[str, ...] = ()                               # names of unset secrets a run needs

    @classmethod
    def from_env(cls) -> Settings:
        env = os.environ
        return cls(
            demo_key=env.get("DEMO_KEY", "").strip(),
            database_url=env.get("DATABASE_URL", "").strip() or None,
            max_concurrent=int(env.get("DEMO_MAX_CONCURRENT", "2")),
            max_run_usd=Decimal(env.get("DEMO_MAX_RUN_USD", "0.50")),
            daily_usd=Decimal(env.get("DEMO_DAILY_USD", "5")),
            missing=tuple(n for n in ("ANTHROPIC_API_KEY", "LINKUP_API_KEY", "DEMO_KEY")
                          if not env.get(n, "").strip()),
        )
