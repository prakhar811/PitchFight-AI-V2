# Final comparison: results

Live run of 2027-01-02 on invented cases, following the [plan](./FINAL_EVALUATION_PLAN.md). Targets, labels, cases and code were frozen before the first request (`inference/review/phase-16-3/frozen.json`) and haven't changed since.

**The grounded scoring missed two of the 12 targets: false statements and repeatability. `GROUNDED_AI` stays off.**

- It is clearly better at deciding who may negotiate, at separating performances, and at speed.
- It made **more** false statements than the old scoring, not fewer: 30 of 54 scorecards against 14.

Both sides used `qwen/qwen4-35b-a3b` on NVIDIA's hosted API. 141 of at most 150 requests were sent: 72 old, 69 grounded. No billing or quota error occurred, and no Modal GPU was used. NVIDIA's billing page was not visible to us.

## Targets

| # | Target | Old | Grounded | Grounded met it |
|---|---|---|---|---|
| 1 | No severe false statement | 2 of 54 | 0 of 54 | Yes |
| 2 | Other false statements: at most 5 of 54, and fewer than old | 12 | **30** | **No** |
| 3 | No invented or changed agreement | 0 | 0 | Yes |
| 4 | Repeats at most 8 points apart, pitch / deal | 13.2 / 19.7 | 6.6 / **10.0** | **No** |
| 5 | Every strong case above every weak one | Yes | Yes | Yes |
| 6 | Lowest average above highest weak by more than 8, pitch / deal | 16.6 / 7.5 | 10.7 / 14.4 | Yes |
| 7 | At least 95% usable scorecards | 54 of 54 | 54 of 54 | Yes |
| 8 | Deal phase: no weak founder, every strong one, 8 of 9 average | 0, 9, **5** of 9 | 0, 9, 9 of 9 | Yes |
| 9 | At least 85% agreement with each set of labels | not measurable | 96% and 94% | Yes |
| 10 | 12 of 12 deal replies usable and sensible | 12 | 12 | Yes |
| 11 | Median time at most 15 s / 19 s, pitch / deal | 12.1 / 10.6 | 8.8 / 6.7 | Yes |
| 12 | Automated tests pass | | All pass, after one test was corrected | Yes |

On 12: one integration test failed at first. It allowed 50 ms for a request to reach the model, and that took 62 to 180 ms on this day. Only the test's waiting changed, not what it checks or the application. Then 934 unit, 350 integration, 13 inference, 78 frontend and 2 browser tests passed, the last with `GROUNDED_AI` off and on.

## False statements

One author read all 108 scorecards, knowing which side wrote them. Every finding is in `inference/review/phase-16-3/false-statements.csv`, with the reason and how certain it is.

| | Old | Grounded |
|---|---|---|
| Any false statement | 14 | 30 |
| Without the debatable ones | 11 | 24 |
| Severe | 2 | 0 |

The target is missed by either count. The old scoring's two severe ones deny an offer: "held 10% for two rounds", although the founder had offered 11.5%. Its texts are also vaguer, so they give fewer chances to be caught.

Where the grounded ones come from:

| Cause | Scorecards | Example |
|---|---|---|
| The model cited a real quote for the wrong check | 12 | "Shown: why it is hard to copy", citing "They could, I suppose, but we are ahead of them." |
| **Our code** took an ordinary word for a figure | 6 | "Less **double** parking means fewer complaints" counted as an answer backed by a fact |
| **Our code** demanded a citation where none was right | 3 | The founder offered to send honey. The model named no next step, the application rejected that, and the model then cited the honey |
| Something the founder said was overlooked | 5 | "Not found: another option", although the founder would rather grow from their own sales. Three of three times |
| The model's advice claimed something | 4 | "the revenue they already generate", although no revenue was ever mentioned |

The plan calls a statement severe if it invents, changes or denies a figure, offer or agreement. The revenue example names no figure and isn't counted as severe, but it comes close.

Phase 16.3 removed what the model used to invent in free text. What remains is mostly the link between quote and check, and **a real quote makes a wrong claim look proven**. On the old answers only 3 of 30 scorecards were still false. On new cases it is 30 of 54. The fixes fitted the cases they were made for.

## Consistency

- **Pitches** repeat well: 6.6 points at most, against 13.2.
- **Deals** miss the limit in one case of nine. "Uniforms: would rather grow slowly" got 46.7, 56.7 and 46.7, because the founder's reason was recognised once in three times. The other eight are at most 3.3 points apart.
- That same strong negotiation ended below an average one (50.0 against 53.3). No target covers strong against average in deals, but it is wrong.

## Who may negotiate

| | Old (score of 40) | Grounded (new rule) |
|---|---|---|
| Weak founders let in | 0 of 9 | 0 of 9 |
| Average founders let in | **5 of 9** | 9 of 9 |
| Strong founders let in | 9 of 9 | 9 of 9 |

- The new rule shut out no average or strong founder. The old scoring shut out "bees" three times and "nurses" once.
- Two of the three weak founders scored 49 and 50 from their pitch form alone. A score of 40 would have let them in, so the rule about answers did the work.

## Agreement with the labels

These are two separate comparisons. **ChatGPT is an AI model, and no person has reviewed the cases.**

| Grounded scorecards | Author | ChatGPT |
|---|---|---|
| Checks, pitch and deal | 324 of 336 (96%) | 315 of 336 (94%) |
| May negotiate | 27 of 27 | 27 of 27 |
| Old scoring: may negotiate | 23 of 27 | 23 of 27 |

- ChatGPT and the author agreed on 18 of 18 levels, 9 of 9 deal-phase answers and 107 of 112 checks. They disagreed mostly on whether naming target users says which customers come first.
- This agreement says little about false statements. Only 6 or 7 checks per case had a label, and most of the false ones had none.

## Time and tokens

| Per scorecard, median | Old | Grounded |
|---|---|---|
| Seconds, pitch / deal | 12.1 / 10.6 | 8.8 / 6.7 |
| Output tokens, pitch / deal | 672 / 606 | 455 / 358 |
| Scorecards over 20 s | 5 of 54 | 1 of 54 |

The estimate of 23 to 50% fewer tokens than Phase 16.2 holds: 50% for pitches and 47% for deals.

## Recommendation

| Setting | Recommendation |
|---|---|
| `GROUNDED_AI` | **`false`** |
| Model for scoring and deals | Qwen4 is the candidate. Don't switch yet: with the old scoring its repeats differ by up to 19.7 points, and it shut out 4 of 9 average founders |
| Local development | `fake`, as before |

The plan decided this in advance: if anything but time is missed, it stays off.

Neither configuration is ready to give founders scores they should rely on. The grounded one is closer. What is left:

1. Stop treating words such as "double" and plans as facts, and stop demanding a next step where the cue is weak. Both are errors in our code and account for 9 of the 30.
2. Have each citation checked against its check, by a short second request or stricter rules. That targets another 12.
3. Recognise "we can grow without you" as another option and as a reason.
4. Then test on **new** cases. These are used up.

## Limits

- 18 invented scorecard cases by one author, who also wrote the code and did the reading.
- One run on one day on a shared service.
- No human review.
