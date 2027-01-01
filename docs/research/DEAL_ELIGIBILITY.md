# Who may negotiate after the pitch

Phase 16.3. Applies with `GROUNDED_AI=true`. Otherwise a pitch score of 40 is enough, as before.

## The problem

A complete pitch form alone is worth up to 48 points, so founders who answered nothing of substance reached the deal phase. A higher threshold mixes two questions: how good was the pitch, and is there anything to negotiate about?

## The rule

A founder gets in with a pitch score of 40 **and** one of these:

- direct answers to at least half of the questions, or
- direct answers to at least a third, and at least one fact about the business said in the conversation (a price, paying customers, a result, a number for demand, or proof of the problem).

The first way is for founders who have no numbers yet but answer plainly. The pitch form counts for the score only. The decision and its reasons are saved with the scorecard (`coaching.deal_eligibility`), and the score page says what was lacking.

## Compared with the alternatives

`python -m scripts.compare_deal_eligibility` (free) prints both tables in detail.

**15 invented founders, evidence picked by hand.** How many get in:

| Rule | Weak (7) | Average (5) | Strong (3) |
|---|---|---|---|
| Score 40, as today | 6 | 5 | 3 |
| Score 50 | 2 | 5 | 3 |
| Score 60 | 0 | 5 | 3 |
| Score 40, a third answered | 1 | 5 | 3 |
| Score 40, half answered | 0 | **3** | 3 |
| Score 40, one fact said | 1 | **3** | **2** |
| Score 40, two facts said | 1 | **3** | **2** |
| **Chosen** | **0** | **5** | **3** |

**45 pitch scorecards from saved live answers** (Qwen4 and Nemotron):

| Rule | Weak (19) | Average (17) | Strong (9) |
|---|---|---|---|
| Score 40, as today | 4 | 17 | 9 |
| Score 50 | 0 | 16 | 9 |
| Score 60 | 0 | **12** | 9 |
| Score 40, a third answered | 2 | 17 | 9 |
| Score 40, half answered | 0 | **10** | **6** |
| Score 40, one fact said | 0 | 17 | 9 |
| Score 40, two facts said | 0 | **12** | 9 |
| **Chosen** | **0** | **17** | **9** |

What this shows:

- **Requiring half of the answers would have been wrong.** It shuts out 7 of 17 average and 3 of 9 strong scorecards, all of them graded by Nemotron, which overlooks answers. With Qwen4 it shut nobody out, but it also fails 2 of 5 invented average founders.
- **Requiring facts shuts out honest founders without numbers.**
- **A threshold of 60** works on the invented founders but shuts out 5 average live ones.

## Limits

- The author wrote the founders, their labels and the rule, and chose the rule after seeing these tables. New cases had to confirm it, and [did](./FINAL_EVALUATION_RESULTS.md#who-may-negotiate): all 27 scorecards of 9 new pitches were decided as labelled.
- Three strong Nemotron scorecards pass with exactly a third of their answers recognised. One more overlooked answer would shut them out.
- If the model takes empty words for direct answers to half of the questions, a weak founder still gets in.
