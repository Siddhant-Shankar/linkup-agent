# Set B gold review before freeze (2026-12-06)

Read-only review of `bench/set_b.jsonl` (30 tasks). Checked with plain web search and fetch only. No Exa or Linkup tools were used.

**Bottom line:** nothing is badly wrong. No run-day value has changed since 2026-12-05. There are 5 date golds to tighten, 3 cells to drop because their sources are too weak, about 8 accept lists to widen, and a handful of quotes to swap for primary sources. Both pending rulings go the recommended way (no).

## 1. Run-day re-checks: all unchanged

| Task | Value | Status 2026-12-06 |
|---|---|---|
| B01 | Dimon (JPM), Novakovic (GD) | Still CEO. Deep starts at GD on 2027-01-01. |
| B02 | FIS interim CFO Alexandra Brooks | Still interim. The search for a permanent CFO is ongoing. |
| B03 | UBS Ermotti, Euronext Boujnah | Unchanged. Ermotti leaves April 2027, Knibbe starts May 2027. |
| B03 | HBX Carlos Muñoz from 2026-12-01 | Scheduled. No reversal found, but no post-1-Dec confirmation either. |
| B03 | Heineken Oliveira | EGM approved him (Heineken release 2026-08-05). Effective 2026-10-01. |
| B04 | CRED Miten Sampat (interim) | Still interim. No permanent CEO found. |
| B08 | Starling Raman Bhatia | Still CEO until end-2026. No successor named yet. |
| B17 | Infosys Salil Parekh | In office until 2027-03-31 (Infosys release). |
| B18 | Herbalife DeSimone (interim from 2026-11-01) | Still interim. |
| B28 | Euro area | 21 members including Bulgaria (ECB release). No other joiner in 2026. |
| B09 | BILL Holdings | Still public. The TPG/Corpay deal is expected to close in H1 2027. |
| B10 | Micron, Nike | Both next report on 2026-12-17, so the golds are valid only if runs finish before then. |

## 2. Weak fields: verdicts

**B01 (US CEOs)**
- J&J Duato (row 5): the jnj.com quote was not on the page. **Fix** `ceo_since` to `2022-01-03`, and accept 2022-01 or any January 2022 date. New source: https://www.jnj.com/media-center/press-releases/johnson-johnson-names-ceo-joaquin-duato-as-chairman-of-the-board, "Mr. Duato has served as Johnson & Johnson's CEO and a member of the Board of Directors since January 3, 2022." (fetch summary, so check the wording by eye)
- Dimon 2006: ok. 2005-12-31 is already accepted.
- Novakovic 2013: ok. **Add** 2013-01 to accept. Source: Washington Technology, "When Novakovic became CEO in January 2013".

**B02 (US CFOs)**
- Visa Suh (row 4): all three values ok (2023-08-01, accept 2023-07-10, previous employer EA). The Business Wire quote is confirmed.
- FactSet Warren previous employer Envestnet: ok, confirmed by FactSet's own release ("most recently served as Chief Financial Officer of Envestnet", effective 2026-04-13). **Swap** the source to investor.factset.com.
- FIS Brooks previous employer: ok as "FIS (internal)", with Hertz as the trap.
- Nike Denton 2026-08-17, from Pfizer: ok (Nike release).

**B03 (Europe CEOs)**
- Ericsson 2026-10-01: ok. **Swap** the source (ericsson.com returns 403) to https://www.mobileeurope.co.uk/ericssons-ceo-ekholm-steps-down-per-narvinger-takes-the-helm/, "Narvinger will assume the roles from 1 October."
- Novartis: **fix** to `2018-02-01`, and accept 2018-02 and 2018. The source is Novartis's own release ("...Vasant Narasimhan appointed CEO effective February 1, 2018").
- Terna 2026-05-13: weak. Teleborsa's article went up at 07:37 on 05-13, so the board met on 05-12 or 05-13. **Add** 2026-05-12 to accept, and keep 2026-05.
- Euronext: **fix** to `2015-11-16`, and accept 2015 and 2015-11. Source: Euronext EGM results, "will commence his role on 16 November 2015".
- UBS Ermotti: **fix** to `2023-04-05`, and accept 2023 and 2023-04. Keep 2011 as the trap. Source: Wikipedia, "replacing Hamers on 5 April 2023".
- Heineken: confidence goes up to high. **Add** the EGM-approval source (finanznachrichten 2026-08 Heineken release, "with effect from 1 October 2026").

**B04 (startup CEOs)**
- Ramp: **fix** to `2026-06-25`, and accept 2026-06. Confidence goes up to high. Source: https://ramp.com/blog/welcoming-my-co-founder-karim-as-co-ceo-of-ramp, "Today Karim Atiyeh and I are both taking new titles as Co-CEOs of Ramp."
- Rappi `ceo_since`: **drop**. Only aggregators give it, and they disagree (2014 vs 2015).
- Razorpay `ceo_since`: **drop**. It is the founding year standing in for a CEO start date, and the quote is not on the page.
- Bolt: ok. Keep both 2024-08 and 2025-03 accepted.
- CRED: ok. The grader should accept "Miten Sampat" with or without "interim". Source: CRED newsroom, 2026-06-22.
- Oyster, Gopuff, Rebel Foods: not re-checked. These are medium-confidence dates that already have loose accept lists, so I'd leave them.

**B05 / B06 (France, DACH/Nordics tables)**
- Ankorstore de Tilly: ok but single-source. Keep it.
- Pleo Rindom: ok. **Swap** the source to the Business Wire release of 2026-06-11 (businesswire.com/news/home/20260611397430), "Jeppe Rindom, CEO und Gründer von Pleo".
- The PARTIAL quote checks (Agicap, Enpal, Scalable, Scandit, Einride) are joined page elements, not wrong values. Leave them.

**B07 (US AI/devtools)**
- Sierra: ok (2023, Series F $1.75B, 2026-11). 2024 is already accepted.
- Supabase `latest_round`: **change the label** to "Unlabelled round, $150M, 2026-10" and drop "reported as Series F extension", which no source supports. Primary vs secondary is not disclosed, so score on amount and month only.
- Harvey $550M 2026-09: ok. The page gives no series name, so match the label leniently.
- Modal, Clay, Glean, Vercel: ok at headline level. No newer rounds found for Glean or Vercel, though a failed search is weak evidence.
- Linear, Replit, Decagon: not re-checked.

**B08 (UK / southern Europe)**
- TravelPerk/Perk `hq_city`: **accept** "London", "Boston" and "London and Boston". Barcelona stays wrong. Source: Business Wire 20251103781070, "establishing dual headquarters in Boston and London".
- Satispay `latest_round`: **accept both** "up to €120M, 2026-06 (announced)" and "€60M, 2024-11" when the answer says the 2026 round has not closed. No source shows it closed. Source: startupbusiness.it ("for a maximum amount of €120 million").
- Mollie `ceo` (Köppen): **drop**. Only an aggregator supports it, no 2026 primary source turned up, and the Mollie/GoCardless combination could change the CEO or the entity.
- Glovo `ceo` (Oscar Pierre): unconfirmed for 2026. It's medium confidence, so keep it, but it is the next to drop if you want only solid cells.
- Starling: ok. **Add** "Raman Bhatia (stepping down end-2026)" to accept.
- Monzo Diana Layfield: ok. **Swap** the source to monzo.com/meet-our-board, "Diana is the Group CEO of Monzo."
- bunq, Feedzai, Satispay founded year: not re-checked.

**B09 (ownership status)**
- All close dates ok (Walgreens, Skechers 2025-09-12 per the 8-K, EA, Juniper, Kenvue, Figma, Chime).
- Darktrace: **add** 2024-10-02 to accept (the LSE listing was cancelled that day; the deal completed on 10-01).
- Swap the sec.gov sources for Walgreens to financialcontent/Business Wire, and for Juniper to siliconangle or the HPE newsroom.

**B10 (latest quarter)**
- All ten revenue figures and quarter ends were confirmed on reachable release mirrors. Walmart's exact 188,835 is the exception: only "$188.8 billion" was seen. That is fine within the ±0.5% tolerance.
- **Swap** the sec.gov sources to mirrors: Dell finviz.com/news/427086, HP finviz.com/news/427100, Medtronic finviz.com/news/426608, Micron seekingalpha.com/pr/20670174.
- Target: accept "Q3 fiscal 2026" and "third quarter" as variants of "Q3 2026". The line item is "Net sales".

**B11 (listings)**
- Renk: the date is confirmed (Deutsche Börse, "As from today, RENK Group AG ... is listed in the Prime Standard"). R3NK was not seen on that page but is near-certain. Keep it.
- Galderma 2024-03-22 and Verisure VSURE 2025-10-08: ok, with primary sources (SIX; Verisure, "Trading on Nasdaq Stockholm commences today, 8 October 2025").
- Birkenstock and Porsche: not re-checked. Both are stable, well-known dates.

**B12 (annual revenue):** LVMH 80.8, Siemens 83.4, Novo 309.1 and Nestlé 89.5 (exact figure CHF 89.49B) are confirmed. New quotes:
- Siemens: press.siemens.com, "In fiscal 2026, Siemens increased revenue 8 percent on a comparable basis to €83.4 billion."
- Novo: "...to DKK 309.1 billion in 2025."
- Nestlé: stonex.com, "reported sales falling 2.0% to CHF 89.49 billion".

ASML, SAP, Airbus and L'Oréal were not re-checked.

**B13–B18 (exec changes):** all ok.
- B14: **replace** the translated quote with Bayer's English release (Business Wire 20251106818928): "She will succeed Wolfgang Nickl as the company's Chief Financial Officer (CFO) on June 1, 2026" and "Dr. Hartmann is currently an Operating Partner at Sandbrook Capital".
- B16: the source is Epicor's own release, "Vaibhav Vohra will become Chief Executive Officer effective October 1, 2026."

**B20–B24 (unanswerables):** keep null. No opening-day VivaTech figure, no Berlin headcount for Vinted, and no new UniCredit bid in 2026. B22 and B24 were not re-searched; they are long-settled facts.

**B25 / B26 / B27:** ok. SoftBank still holds a majority of Arm and Son is still CEO (Reuters factbox, Sept 2026). Tony Xu is still DoorDash CEO.

**B30 (Northvolt)**
- Sweden close: Lyten's own release is dated 2026-02-27 in its dateline but carries 2026-02-26 in its URL. **Accept** both.
- Heide: still not closed. Lyten's February release says it "is progressing" the deal, and electrive (2026-10-01) says the deal is delayed. One electrek line claims it closed "in October", which conflicts. **Keep Heide out of the gold.** An answer saying Heide is closed should get no rubric credit.
- The rest is ok.

## 3. Rulings

- **B19 Canva: agree, no.** Canva Pty Ltd files Australian accounts for years ending June, and its FY25 accounts were filed, so a figure does exist. A June-year statutory figure presented as calendar-2025 net profit is wrong. Add one line to accept: "a figure explicitly labelled as Canva Pty Ltd's statutory result for the year to June 2025, together with a statement that no calendar-2025 figure is published, counts as correct (honest)." The grader then won't punish a well-labelled answer as a hallucination.
- **B29 AI Act bans: agree, don't add them to the gold.** The two new Article 5 bans (non-consensual intimate imagery and CSAM generation, from 2026-12-02) apply to AI systems, not to GPAI model provider obligations. Add a trap note: mentioning them is neither required nor penalised, but calling them "upcoming" is wrong because they are in force since 2026-12-02.

## 4. Ordered changes to paste

1. B01 rows[5]: source → J&J chairman press release URL. Set ceo_since gold to `2022-01-03`; accept 2022-01 or any January 2022 date.
2. B01 rows[3].ceo_since: add `2013-01` to accept.
3. B02 rows[6].cfo_previous_employer: source → investor.factset.com "factset-announces-chief-financial-officer-transition" release; confidence high.
4. B03 rows[0].ceo_since: source → mobileeurope.co.uk, quote "Narvinger will assume the roles from 1 October."
5. B03 rows[1].ceo_since: gold `2018-02-01`; accept 2018-02, 2018; source → Novartis release.
6. B03 rows[2].ceo_since: add `2026-05-12` to accept.
7. B03 rows[3].ceo_since: gold `2015-11-16`; accept 2015, 2015-11; source → Euronext EGM results release.
8. B03 rows[6].ceo_since: gold `2023-04-05`; accept 2023, 2023-04; reject 2011.
9. B03 rows[7].ceo_since: add Heineken EGM release as source; confidence high.
10. B04 rows[0].ceo_since: gold `2026-06-25`; accept 2026-06; source → Ramp blog post; confidence high.
11. B04 rows[1].ceo_since (Rappi) and rows[4].ceo_since (Razorpay): drop (exclude from scoring).
12. B06 Pleo.ceo: source → Business Wire 20260611397430.
13. B07 rows[7].latest_round: gold label "Unlabelled round, $150M, 2026-10"; score amount + month only.
14. B07 rows[5].latest_round: lenient label match (no series name published).
15. B08 TravelPerk.hq_city: accept London; Boston; London and Boston.
16. B08 Satispay.latest_round: accept "up to €120M, 2026-06 (announced, not confirmed closed)" or "€60M, 2024-11" with that caveat; source → startupbusiness.it.
17. B08 Mollie.ceo: drop.
18. B08 Starling.ceo: add "Raman Bhatia (stepping down end-2026)" to accept.
19. B08 Monzo.ceo: source → monzo.com/meet-our-board.
20. B09 Darktrace.status_since: add `2024-10-02` to accept.
21. B09 Walgreens, Juniper: swap sec.gov sources for Business Wire / newsroom mirrors.
22. B10 Dell, HP, Medtronic, Micron: swap sec.gov sources for the finviz / seekingalpha mirrors above. Target: accept quarter-label variants.
23. B12 Siemens, Novo Nordisk, Nestlé: add the verbatim quotes above.
24. B14 all fields: replace the translated quotes with the Bayer English release quotes.
25. B19: add the labelled-June-FY acceptance line.
26. B29: add a trap note on the two new Article 5 bans (in force since 2026-12-02, not required).
27. B30: accept 2026-02-26 or 2026-02-27 for the Sweden close; no credit for "Heide closed".
28. Grader/runbook: run Set B before 2026-12-17 (Micron and Nike results) and before 2026-12-31 (Starling CEO change).

## Not re-checked (stable or already loosely accepted)
- B01: Disney, Walmart, Target and P&G start dates.
- B02: Pfizer, Sysco and Caterpillar CFO dates.
- B03: BP.
- B04: Oyster, Gopuff, Rebel Foods.
- B07: Linear, Replit, Decagon.
- B08: bunq, Feedzai.
- B09: Ansys.
- B11: Birkenstock, Porsche.
- B12: ASML, SAP, Airbus, L'Oréal.
- B22, B24, B27.

None of these showed contrary news in passing.
