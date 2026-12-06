"""Citation verifier: saved page fixtures, no network."""
from pathlib import Path

import pytest

from lagent.pages import PageStore
from lagent.reader import keep_verbatim, trim
from lagent.types import CitationStatus as CS
from lagent.types import FieldAnswer, FieldType, Submission
from lagent.verify import digits_in_quote, normalize, nullify_failed, quote_on_page, verify_field, verify_submission

PAGE = (Path(__file__).parent / "fixtures" / "anthropic_about.md").read_text(encoding="utf-8")
URL = "https://www.anthropic.com/company"


@pytest.fixture
def store():
    s = PageStore()
    s.put(URL, PAGE)
    s.add_snippet("https://example.com/news", "Anthropic, the San Francisco-based AI lab led by Dario Amodei, said on Tuesday...")
    return s


def fa(value, url=URL, quote=None, ft=FieldType.SOURCED, field="f"):
    return FieldAnswer(field=field, value=value, field_type=ft, url=url, quote=quote)


def test_exact_quote_passes(store):
    c = verify_field(fa("Dario Amodei", quote="Dario Amodei is the co-founder and Chief Executive Officer of Anthropic."), store)
    assert c.status == CS.VERIFIED


def test_paraphrase_fails(store):
    c = verify_field(fa("Dario Amodei", quote="Anthropic's CEO is Dario Amodei, who co-founded the firm."), store)
    assert c.status == CS.QUOTE_NOT_ON_PAGE


def test_url_not_seen_fails(store):
    c = verify_field(fa("Dario Amodei", url="https://other.example.org/ceo",
                        quote="Dario Amodei is the co-founder and Chief Executive Officer of Anthropic."), store)
    assert c.status == CS.URL_NOT_SEEN


def test_missing_url_or_quote_fails(store):
    assert verify_field(fa("x", url=None, quote="anything at all here"), store).status == CS.URL_NOT_SEEN
    assert verify_field(fa("x", quote=None), store).status == CS.QUOTE_NOT_ON_PAGE


def test_number_not_in_quote_fails(store):
    c = verify_field(fa("$15 billion", quote="Anthropic raised $13 billion at a post-money valuation"), store)
    assert c.status == CS.VALUE_NOT_IN_QUOTE


def test_number_in_quote_passes(store):
    q = "Anthropic raised $13 billion at a post-money valuation of $183 billion."
    assert verify_field(fa("13000000000", quote=q), store).status == CS.VERIFIED
    assert verify_field(fa("4700", quote="The company employed roughly 4,700 people as of September 2026."),
                        store).status == CS.VERIFIED


def test_curly_quotes_and_whitespace_pass(store):
    q = "Anthropic is an AI safety and research company that’s   working to build\nreliable, interpretable"
    assert verify_field(fa("AI safety", quote=q), store).status == CS.VERIFIED


def test_markdown_emphasis_and_unicode_hyphen_pass(store):
    # The page has **bold** and a non-breaking hyphen (U+2011) in "co-founder".
    q = "Dario Amodei is the co-founder and Chief Executive Officer"
    assert quote_on_page(q, PAGE)


def test_quote_from_search_snippet_passes(store):
    c = verify_field(fa("San Francisco", url="https://example.com/news",
                        quote="the San Francisco-based AI lab led by Dario Amodei"), store)
    assert c.status == CS.VERIFIED


def test_quote_longer_than_snippet_fails(store):
    c = verify_field(fa("Paris", url="https://example.com/news",
                        quote="Anthropic, the San Francisco-based AI lab led by Dario Amodei, said on Tuesday... it moved to Paris"),
                     store)
    assert c.status == CS.QUOTE_NOT_ON_PAGE


def test_small_typo_passes_fuzzy(store):
    assert quote_on_page("Anthropic is headquartered in San Francisco, Califórnia, at 548 Market Street", PAGE)


def test_short_exact_date_passes_but_short_fuzzy_fails(store):
    s = PageStore()
    s.put("https://x.example/models", "Introducing Claude Fable 5.2\n\nNov 9, 2026\n\nOlder post\n\nOct 1, 2026")
    ok = verify_field(fa("2026-11-09", url="https://x.example/models", quote="Nov 9, 2026"), s)
    assert ok.status == CS.VERIFIED
    bad = verify_field(fa("2026-11-08", url="https://x.example/models", quote="Nov 8, 2026"), s)
    assert bad.status == CS.QUOTE_NOT_ON_PAGE
    tiny = verify_field(fa("2026", url="https://x.example/models", quote="in 2026"), s)
    assert tiny.status == CS.QUOTE_NOT_ON_PAGE and tiny.detail == "quote too short"


def test_fuzzy_never_changes_numbers():
    assert not quote_on_page("In its latest round Anthropic raised $14 billion at a post-money valuation", PAGE)


def test_bare_value_is_not_a_quote(store):
    assert verify_field(fa("San Francisco", quote="San Francisco"), store).status == CS.QUOTE_NOT_ON_PAGE


def test_dates_with_month_names():
    assert digits_in_quote("2026-11-24", "announced on November 24, 2026, Anthropic raised")
    assert digits_in_quote("2026-11", "in Nov. 2026")
    assert not digits_in_quote("2026-10-24", "announced on November 24, 2026")


def test_scaled_numbers():
    assert digits_in_quote("5000000000", "| 2025 | $5,000 million |")
    assert digits_in_quote("$5.66B", "a deal valued at $5.66 billion")
    assert not digits_in_quote("10", "1 January")
    assert digits_in_quote("Dario Amodei", "no digits needed")


def test_words_in_quote():
    from lagent.verify import words_in_quote
    headline = ("Ann-Marie Campbell Promoted to President and COO; Jordan Broggi Appointed as EVP and CFO; "
                "Ted Decker Continues as Chair of the Board")
    assert not words_in_quote("Richard McPhail", headline)
    assert words_in_quote("Ted Decker", headline)
    assert words_in_quote("New York City", "Headquarters: New York, New York")
    assert words_in_quote("Senior Vice President of Hardware Engineering at Apple",
                          "John Ternus, senior vice president of Hardware Engineering, will become Apple's next CEO")
    assert words_in_quote("Smith+Nephew plc", "Rogers joins Baxter from Smith+Nephew plc, where he has served as CFO")
    assert words_in_quote("Siège social", "Adresse du siege social : 15 rue des Halles")
    assert words_in_quote("2026-11-09", "anything")   # no words: the digit check covers it
    assert words_in_quote("Executive vice president (EVP) and chief financial officer (CFO)",
                          "McPhail joined the company in 2005 and was named EVP and CFO in September 2019")
    assert not words_in_quote("Executive vice president and chief financial officer",
                              "The bakery opened its second shop in the Marais in 2019")


def test_value_words_not_in_quote_fails(store):
    c = verify_field(fa("Daniela Amodei", quote="Dario Amodei is the co-founder and Chief Executive Officer of Anthropic."),
                     store)
    assert c.status == CS.VALUE_NOT_IN_QUOTE  # a shared surname is not enough for a two-word name
    c = verify_field(fa("Jack Clark", quote="Dario Amodei is the co-founder and Chief Executive Officer of Anthropic."),
                     store)
    assert c.status == CS.VALUE_NOT_IN_QUOTE and "words" in c.detail


def test_estimate_skips_digit_check(store):
    q = "The company employed roughly 4,700 people as of September 2026."
    assert verify_field(fa("about 5,000", quote=q, ft=FieldType.ESTIMATE), store).status == CS.VERIFIED


def test_not_found_not_checked(store):
    assert verify_field(fa(None, url=None, ft=FieldType.NOT_FOUND), store).status == CS.NOT_CHECKED


def test_submission_and_nullify(store):
    sub = Submission({
        "ceo": fa("Dario Amodei", quote="Dario Amodei is the co-founder and Chief Executive Officer of Anthropic.", field="ceo"),
        "hq_city": fa("Paris", quote="Anthropic moved its headquarters to Paris in 2026.", field="hq_city"),
    })
    rep = verify_submission(sub, store)
    assert rep.failed == ["hq_city"]
    assert sub.answers["ceo"].citation_status == CS.VERIFIED
    nullify_failed(sub, rep)
    a = sub.answers["hq_city"]
    assert a.value is None and a.field_type == FieldType.NOT_FOUND and a.reason.startswith("unverified")


def test_normalize():
    assert normalize("  **Hello** [World](http://x)  “ok” ") == 'hello world "ok"'


def test_trim_keeps_relevant_and_logs_cuts():
    filler = "\n\n".join(f"Paragraph {i} about weather and gardening, nothing else of note." * 8 for i in range(400))
    page = "Title line\n\n" + filler + "\n\nAnthropic is headquartered in San Francisco and Dario Amodei is CEO.\n\n" + filler
    t = trim(page, ["ceo", "hq_city"], "Who is the CEO of Anthropic and where is it headquartered?", max_tokens=2000)
    assert "headquartered in San Francisco" in t.text
    assert t.removed_chars > 0 and t.removed_chars == sum(e - s for s, e in t.removed_spans)
    assert sum(e - s for s, e in t.kept_spans) + t.removed_chars == len(page)
    assert "characters cut" in t.text


def test_trim_short_page_untouched():
    t = trim(PAGE, ["ceo"], max_tokens=6000)
    assert t.text == PAGE and t.removed_spans == []


def test_keep_verbatim():
    kept = keep_verbatim(["Anthropic is headquartered in San Francisco, California", "Anthropic is based in Paris, France"], PAGE)
    assert kept == ["Anthropic is headquartered in San Francisco, California"]
