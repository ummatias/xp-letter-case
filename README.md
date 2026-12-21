# XP Letter - Challenge

Challenge solution  writes a monthly letter in Portuguese to an XP client. Python computes every figure, date and recommendation. The model only writes prose around `[[claim:ID]]` placeholders, and Python checks its text before filling them in.

```
inputs -> parse -> checks -> performance -> claims + recommendations
       -> Rivet extract_macro (1 call, cross-check only)
       -> Rivet write_section (5 calls) -> validation -> letter (.docx)
```

### **For reviewers.** 

Start with [`docs/report.md`](docs/report.md): the problems found in V1, the approach, the assumptions and the rollout plan. 

The final letter is [`output/letter_albert_2025-05.docx`](output/letter_albert_2025-05.docx), written by `gpt-4o-mini` in a live run, and [`output/run_record.json`](output/run_record.json) records that run: status, flags, recommendations and the hashes of the inputs and prompts. To produce a letter yourself without an API key, see [Run](#run).

## Setup

Needs Python 3.11+ and Node 18+.

```
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt && npm install
```

## Run

```
python run.py --as-of 2025-05-07 --no-llm     # saved section texts, no API key
set -a; . ./.env; set +a                      # loads OPENAI_API_KEY; copy .env.example to .env first
python run.py --as-of 2025-05-07              # real model (gpt-4o-mini, set in the Rivet project)
pytest
```

| Output | Content |
|---|---|
| `output/letter_albert_2025-05.docx` | The letter. Written only when every check passes. |
| `output/run_record.json` | Status, flags, recommendations, validation failures, input and prompt hashes. No personal data. |
| `output/sections.json` | Raw section texts with placeholders. It contains the client's first name. |

The exit code is 0 for `PENDING_REVIEW` and 1 for `REQUIRES_MANUAL_REVIEW`. An advisor must approve every letter.

### Live check

Run the real model five times. All five must print `PENDING_REVIEW`:

```
for i in 1 2 3 4 5; do python run.py --as-of 2025-05-07 | head -1; done
```

If one fails, `run_record.json` shows the section and the offending text. Tighten that prompt in `prompts/section_prompts.md`, and copy the shared rules to the Rivet Prompt node if you change them. When a run passes, save its texts as the new fixture: `cp output/sections.json tests/fixtures/sections_albert.json`.

### See a blocked input

`pytest tests/test_blocked.py -v` adds an unknown ticker to Albert's portfolio and checks that there is no letter.

## Rivet

- `rivet/v1_fixed.rivet-project`: the original graph with the wiring fixed, Graph Input nodes for the three paths, and a Graph Output node. Nothing else changed.
- `rivet/xp_letter.rivet-project`: `write_section` writes one section. `extract_macro` extracts three forecasts with quotes. A live run makes six model calls.

## What is mock or illustrative

- `config/mock_research.yaml`: an invented research list, not XP research.
- `config/target_bands.yaml`: invented allocation bands, not XP policy.
- The letter prints a notice under any recommendation that uses them.

## Assumptions

**Prices and dates**
- The CSV gives no dates. Its previous prices are taken as 2025-04-07 and its current prices as 2025-05-07. Public data contradicts this.
- Since-purchase returns are computed from the average price and match the statement to within 0.05 percentage points.
- The letter's month is the snapshot month.
- `--as-of` must equal the snapshot date in the portfolio file. Otherwise the run is blocked.

**Data checks**
- The parser requires exactly 4 stocks, 7 funds and 1 CDB, as the spec says. An added ticker is therefore blocked by the parser, before `UNKNOWN_INSTRUMENT` can apply. A swapped ticker is blocked by `UNKNOWN_INSTRUMENT`.
- Fund quotes are stale after 30 days, and the macro report after 60 days. The spec gives no limits.
- A fund's net value may be below its gross value by at most 22.5% of the gain, the highest income tax rate.
- The CDB shows two dates that could be the purchase: 06/09/2021 and 09/11/2023. The letter uses neither.

**Letter content**
- The model never receives a figure. Each claim carries its placeholder and a masked shape such as `+#,##%`. In the first live runs it received the figures and copied them out in words.
- Missing claims are sent without a placeholder, so the model can only write "em apuração".
- Each recommendation is sent with the exact placeholders it must cite. With only the claim id, the model left out the private-credit share in one of five live runs.
- Fund returns since investment are allowed in the performance section, with their quote date in the display. The prompt asks the model not to list funds one by one.
- The links between macro forecasts and holdings in `macro_facts.json` are editorial. They are not statements from the XP report.
- The hand-checked macro values are always the ones used. `extract_macro` is a second check: a value it cannot confirm raises a review flag.
- At most 3 recommendations: the CDB first, then the largest excess over a band, then one mock buy candidate if there is excess cash.
- Benchmarks are context only. April's IPCA came out after the snapshot date, so the letter uses March's.

**Additions to the spec**
- `Claim` has two extra fields, `instruments` and `context`. The outlook section needs them to tie a forecast to a holding.
- Extra roles cover the P&L amounts, allocation, header fields, fund monthly return and band shares, so that every number shown comes from a claim.
- The validator also rejects numbers written in words ("dois mil e vinte e cinco", "cinco centavos"), malformed placeholders, an opening without a greeting, and reinvestment wording in the recommendations.
- The validator blocks a letter that leaves out a required figure: the stock sleeve's return and result, each stock's monthly and since-purchase return, and every figure a recommendation relies on. Earlier saved texts left out HAPV3's since-purchase return and the private-credit share, and nothing blocked them.
- The validator blocks wording that can contradict a figure. In the performance section the model may not describe a return as a gain or loss in words, because the placeholder already shows the sign. The first live letter called MRFG3 a loss next to its +43,50%, and nothing caught it.
- Python writes each ticker next to its own return ("LREN3 +8,94%, MRFG3 -16,38%...") and each benchmark next to its own figure, and the model cites each list as one placeholder. A later live run swapped no figures but again called MRFG3 negative, and wrote "respectivamente" lists despite the prompt, so the pairing was taken away from the model.
- Each macro forecast must follow its own indicator's name in the same sentence, so Selic and IPCA cannot be swapped.
- When a stock is flagged `OUTLIER_MOVE`, the letter also shows the sleeve without it (-1,34% without HAPV3), under the headline and in the text, so the +3,30% never stands alone.
- The letter shows the stocks' total since purchase, cost against current value (-38,74%, -R$ 38.143,63), and the funds' total since investment before tax (+11,15%), labelled with the month of their quotes. All three are required figures.
- The review item names the client's risk profile through a claim. ARZZ3 is shown as "ARZZ3 (atual AZZA3)": the inputs still use the old ticker.
- Trading verbs ("venda", "comprar") in the recommendations, and promises ("garantido", "sem risco", "certamente") anywhere, block the letter.

## Known limits

- The fund total uses quotes from April 2024, and the monthly fund return stays "em apuração": the inputs give neither recent quotes nor fund registration numbers.
- The letter suggests points to discuss, not trades. There is no sell view by design: the advisor decides, and the bands and research list are invented for the prototype.

- The validator checks wording and placement, not full meaning. A company name that is not in `asset_master.csv`, such as Petrobras, is not detected, and a sentence can still be misleading in ways no rule covers. Every letter goes to the advisor for review.
- The CSV prices look older than the letter date (see `docs/report.md`), so the stock returns and the benchmarks may cover different periods. Confirm the prices with XP before any client sees a letter.

- `client_id` is the constant `client-001`, because the inputs have no such ID.