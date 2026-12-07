"""Citation check v2 (decision 33): the 10 values v1 removed on Set A, and the normalising rules."""
import pytest

from lagent.pages import PageStore
from lagent.types import CitationStatus as CS, FieldAnswer, FieldType
from lagent.valuecheck import states_value
from lagent.verify import value_supported, verify_field

NVDA = ("NVIDIA (NASDAQ: NVDA) today reported revenue for the third quarter ended October 25, 2026, of $115.8 "
        "billion, up 20% from the previous quarter and up 103% from a year ago.")
ANNECY = ("Population: Population en 2023; EPCI : du Grand Annecy (200066793): 213 415; Commune : Annecy (74010): "
          "132 117")
PYTHON = "Download the latest [Python 3](https://www.python.org/ftp/python/3.15.2/Python-3.15.2.tar.xz) source."
FOMC = ("The Committee decided to maintain the target range for the federal funds rate at 3-3/4 to 4 percent, in "
        "support of the Federal Reserve's dual mandate.")
F1 = ("The World Drivers' Championship was clinched by Mercedes driver Kimi Antonelli at the Mexico City Grand "
      "Prix, with four races to spare.")
CAPEX = ("Alphabet's Capital Expenditures came in at $51.36 billion for Q3 2026, up 114.4% from $23.95 billion a "
         "year earlier")

# (effort and task, value, quote, was the value right, does v2 keep it)
BLANKS = [
    ("low 4", "Aidan Gomez", "Gomez is the company's CEO.", True, False),             # first name not in the quote
    ("low 9", "2025-10-25", "The latest version of Python is 3.15.2 (as of 25/10/2026).", False, False),
    ("low 10", "Q3 fiscal 2027 (quarter ended October 25, 2026)", NVDA, True, False),  # no 2027 in the quote
    ("low 11", "2026", F1, True, False),                                              # no year in the quote
    ("low 21", "2026", "Operating margin was 46.8%, against 45.6% the year before.", True, False),
    ("low 23", "Q3 2026 (quarter ended 2026-09-30)", CAPEX, True, False),             # no end date in the quote
    ("low 28", "132117", ANNECY, True, True),
    ("medium 9", "3.15.2", PYTHON, True, True),
    ("medium 12", "2026-10-28", FOMC, True, False),                                   # no date in the quote
]


def _check(value, quote, version, page=None):
    store = PageStore()
    store.put("https://x.example/p", page if page is not None else f"Intro. {quote} More.")
    return verify_field(FieldAnswer("f", value, FieldType.SOURCED, "https://x.example/p", quote), store, version)


@pytest.mark.parametrize("name,value,quote,right,kept", BLANKS, ids=[b[0] for b in BLANKS])
def test_set_a_blanks(name, value, quote, right, kept):
    assert _check(value, quote, 1).status == CS.VALUE_NOT_IN_QUOTE
    assert _check(value, quote, 2).status == (CS.VERIFIED if kept else CS.VALUE_NOT_IN_QUOTE)
    assert right or not kept             # v2 never brings back a wrong value here


def test_set_a_blank_low_13_quote_still_has_to_be_on_the_page():
    quote = "Anthropic launches Claude Haiku 5.5 with 75% lower average costs"
    for version in (1, 2):
        assert _check("2026-10-07", quote, version, page="Something else entirely.").status == CS.QUOTE_NOT_ON_PAGE


@pytest.mark.parametrize("value,text", [
    ("132117", "Annecy: 132 117"), ("132117", "Annecy: 132 117 habitants"), ("132 117", "pop. 132,117"),
    ("1636129", "1.636.129 Fahrzeuge"),
    ("approximately $2.7 billion", "bought for $2.7B in cash"), ("2700000000", "about $2.7 billion"),
    ("$2.7 billion", "a price of 2,700 million dollars"), ("EUR 3 billion", "une levée de 3 milliards d'euros"),
    ("2.7 billion", "2,7 Milliarden Euro"),
    ("$478,834 million", "Total net sales | 478,834 | 416,161"),
    ("3.75% to 4.00%", "the range is 3.75%-4%"),
    ("November 2, 2026", "Published 2026-11-02"), ("2026-10-25", "as of 25/10/2026"),
    ("September 8, 2026", "le 8 septembre 2026"), ("2026-11", "on 3 Nov 2026"),
])
def test_same_value_written_differently(value, text):
    assert states_value(value, text)


@pytest.mark.parametrize("value,text", [
    ("$2.7 million", "bought for $2.7 billion"), ("$2.7 billion", "bought for $2.6 billion"),
    ("$2.7 billion", "27 employees"), ("132117", "132 118"), ("132117", "7 132 117"),
    ("2025-10-25", "as of 25/10/2026"), ("November 2, 2026", "Published 2026-11-03"),
    ("3.15.2", "Python 3.15.20"), ("3.15.2", "Python 3.15"),
    ("$2.7 billion Cresta", "Braze sold for $2.7 billion"),
])
def test_different_values_stay_different(value, text):
    assert not states_value(value, text)


def test_links_count_for_a_quote_but_not_for_a_whole_page():
    assert states_value("3.15.2", PYTHON, links=True) and not states_value("3.15.2", PYTHON)


def test_v2_keeps_everything_v1_keeps():
    for value, text in [("5000000000", "| 2025 | $5,000 million |"), ("2026-11", "in Nov. 2026"),
                        ("394328000000", "394,328"), ("Dario Amodei", "Dario Amodei is CEO")]:
        assert value_supported(value, text, 1) and value_supported(value, text, 2)
