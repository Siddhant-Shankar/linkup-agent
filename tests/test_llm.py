"""LLM.turn request options: thinking override and skipping the cache write."""
import asyncio
from types import SimpleNamespace

from lagent.config import TIERS
from lagent.ledger import Ledger
from lagent.llm import LLM
from lagent.trace import Tracer
from lagent.types import Effort


class Client:
    def __init__(self):
        self.kw = None
        self.messages = self

    async def create(self, **kw):
        self.kw = kw
        u = SimpleNamespace(input_tokens=10, output_tokens=5, cache_read_input_tokens=0,
                            cache_creation_input_tokens=0)
        return SimpleNamespace(content=[], stop_reason="end_turn", usage=u, stop_details=None)


def turn(**kw):
    c = Client()
    tr = Tracer("t", keep=True)
    llm = LLM(Ledger(TIERS[Effort.LOW], tracer=tr), tr, c)
    asyncio.run(llm.turn(model="claude-haiku-5-5", effort="low", max_tokens=10,
                         messages=[{"role": "user", "content": "x"}], **kw))
    return c.kw


def test_defaults_adaptive_thinking_and_cache():
    kw = turn()
    assert kw["thinking"] == {"type": "adaptive"} and kw["cache_control"] == {"type": "ephemeral"}


def test_thinking_disabled_and_no_cache_write():
    kw = turn(thinking={"type": "disabled"}, cache=False)
    assert kw["thinking"] == {"type": "disabled"} and "cache_control" not in kw
