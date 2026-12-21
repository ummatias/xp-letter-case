# # XP Letter - Challenge


## 1. Issues found in V1

All three summaries went into the wrong slots of the final prompt: the risk profile arrived as the macro outlook, the macro outlook as portfolio results, and the portfolio as the risk profile. There was no Graph Output node, and file paths pointed to one person's Downloads folder.

**Invented numbers.** The prompts contained example figures and nothing checked the output. The letter disagreed with the XP report it was meant to summarise:

| | V1 letter | XP report, 06/02/2025 |
|---|---|---|
| Selic, end of 2025 | 9% | 15.50% |
| IPCA, 2025 | 4.0% | 6.1% |
| USD/BRL | 4.70 (for 2024) | 6.20 (for 2025) |
| US rates | Cuts from July | No cuts in the base case |

The 3.5% portfolio return and its benchmark comparison have no source at all.

**Mixed periods.** V1 presented HAPV3 and ARZZ3 as the month's losers. Those were returns since purchase. In the supplied monthly prices, HAPV3 rose and ARZZ3 was flat.

**Not personal.** The letter greeted "João" instead of Albert, and its advice would fit any client.

**Unchecked data.**
- The CDB matured on 05/09/2024 but still appears as a position.
- Fund quotes are from April 2024, and the macro report was three months old.
- About 19% of the total is in cash.
- The "current" stock prices match the closes of 5 April 2024, not May 2025. HAPV3's +76% is probably a result of mixed dates.

## 2. Approach and why

Code decides, the model explains. 

To reduce errors in figures or recommendations, the source of truth come from tested Python. The model writes the prose and refers to figures by placeholder.

- **Claims.** Each fact has an ID, a role, a period, a source, a pt-BR display and the sections where it may appear. Each of the five Rivet calls receives only its own claims, never the account number.
- **Checks before writing.** Totals and allocations must reconcile, and each stock must match quantity times price. Unknown instruments block the letter.
- **Checks after writing.** Typed numbers, unknown or misplaced placeholders, a wrong name, a recommendation without a record, or a missing required figure all stop the letter. Required figures are every stock's monthly and since-purchase return and every figure a recommendation relies on. There is no automatic retry. The run record keeps the offending text.
- **Recommendations.** The matured CDB only gets a request to confirm its situation. Other items compare the allocation with bands and pick from a research list.
- **Rivet stays** for the model steps, where a visible graph helps. Business rules live in Python, where they can be tested.

Fixing only the V1 wiring is not enough. 

Run once with the real model, the rewired V1 got Selic and IPCA right, but still greeted "João", invented a 2.5% portfolio return and a benchmark gap, and presented since-purchase losses as the period's result.

## 3. Assumptions

- **Prices.** The CSV has no dates. It is read as 07/04/2025 to 07/05/2025, which public prices contradict. The result is +3.30% on the stocks, to be confirmed with XP before use.
- **Funds.** Their monthly return is "em apuração", because the inputs have no fund registration numbers. For the same reason there is no total-portfolio return.
- **Mock research and illustrative bands.** Both were invented for the prototype and are labelled as such in the letter.
- **Benchmarks.** CDI and Ibovespa cover 07/04/2025 to 07/05/2025, the assumed price window. IPCA is March's, the latest published by the letter date. If the stock prices are from 2024, the letter sets returns from two different periods side by side.

**Status.** The first attempt failed all five live runs: the model copied figures out in words, and once these were hidden it guessed a wrong year. It now receives no figures, and the validator also rejects numbers in words. Five out of five runs then passed, but the passing letters could leave out a figure: the saved one omitted HAPV3's -74.58% since purchase and the 43.6% private-credit share.

A new check blocks letters that leave out a required figure. With it, four out of five runs passed, and the failed run omitted the private-credit share. Each recommendation now reaches the model with the exact placeholders it must cite. After that fix, five out of five runs passed.

An outside review then found a false sentence in the final letter: it called MRFG3 a loss right after its +43.50% since purchase. Every check passed, because they verified figures and their placement, not the words around them. The model may no longer describe a return as a gain or loss, and trading verbs and promises block the letter. The next five live runs all failed these checks: the model again called MRFG3 negative and ignored the prompt's ban on "respectivamente" lists. Python now writes each ticker next to its own figure, and the model only cites the finished list. With that, twelve of thirteen live runs passed. The reason for the one failure was not recorded. Of the reviewer's 13 false or unsafe edits, those of these kinds are now caught and tested. A company outside the asset master, such as Petrobras, still is not.

A second review found the letter thin on substance. Python now adds the stock sleeve without HAPV3 (-1.34%, against +3.30% with it), the stocks' total since purchase (-38.74%, -R$ 38,143.63 against cost), the funds' total since investment (+11.15% before tax, with April 2024 quotes), the client's Moderado profile, and ARZZ3's current ticker. A sell view is still left to the advisor.

## 4. Rollout, metrics and cost

**How to validate?** Measure a baseline first. Then about 50 advisors review every letter for two or three monthly cycles, while a comparable group works as today.

| Type | Metrics |
|---|---|
| Leading | Review time per letter, letters approved without edits |
| Lagging | NPS, net new money, churn |
| Guardrail | Blocked-letter rate, errors found after approval |

Expand only if review time falls and errors after approval stay near zero.

**Cost:** 
A letter takes five short calls to a small model plus one call that reads the macro report, which should cost well under one US cent. 
The macro call is the largest, can be runned once a month.

## 5. With a full month

1. **Data:** dated prices, corporate actions, and fund quotas from CVM.
2. **Research:** XP's real recommendation feed and suitability policy in place of the mock files.
3. **Review screen:** advisors approve, edit or reject, and their edits improve the prompts.
4. **Scale:** Docker and CI, then batch runs with a queue.
5. **Delivery:** app, email or WhatsApp.
6. **Compliance:** privacy (LGPD) review, plus suitability and research rules (CVM Resolutions 30 and 20).
