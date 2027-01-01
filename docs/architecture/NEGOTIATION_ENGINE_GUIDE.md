# Negotiation engine

How the judge negotiates with `GROUNDED_AI=true`. The application decides what a sensible investor could do next. The model chooses one of those options and says it in the judge's voice.

**Off by default.** In the [live comparison](../MODEL_EVALUATION.md#old-and-new-pipeline-compared-phase-162) every one of 42 replies was usable, and the fair offer that failed in Phase 16 was accepted. Qwen4 worded its replies well, Nemotron often poorly. Code: `app/services/deal_policy.py`. Background: [research](../research/AI_EVALUATION_RESEARCH.md).

## One round

```
saved deal events -> DealRecord      what was offered and agreed
  -> plan_reply()                    1 to 5 sound options, best first
  -> model                           picks one, writes the reply
  -> reply_problem()                 does the text say exactly that?
  -> saved decision
```

If two replies in a row fail the check, the application sends its best option in plain words (`fallback_reply`). The player no longer gets a 502 because of bad wording. If the model can't be reached, there is still an error, as before.

## The judge's limits

Nobody knows what an invented startup is worth. Each judge's limits are therefore shares of **the founder's own opening valuation**. They are game settings, not market data.

| | Skeptical VC | Technical judge | Hackathon judge |
|---|---|---|---|
| First counter at | 50% | 60% | 70% |
| Highest price | 85% | 90% | 95% |
| Distance left after each earned step | 70% | 60% | 50% |
| Largest cheque, compared with the request | 125% | 100% | 100% |
| More equity than this is worth nothing extra | 25% | 20% | 15% |

- **Difficulty** moves the first two rows by +10 points (practice), 0 (judge) or −5 (investor).
- **The pitch score** moves them by up to 15 points either way. A score of 60 changes nothing.
- No limit goes above 100% of the founder's valuation.

Example: a founder asks for $100k for 5%, a valuation of $2M. At normal difficulty and a pitch score of 60, the skeptical VC first offers $100k at $1M, which is 10%, and never pays more than $1.7M.

The model never sees these limits, so it can't give them away.

**Utility** is what the share is worth at the judge's highest price, minus the money, minus a penalty for cheques above the requested amount. Below zero, no deal is better, and the option isn't offered.

## What makes the judge move

Only two things, counted after its first counter:

1. The founder concedes: a lower valuation than before.
2. The founder brings a figure nobody had mentioned.

Pleading, pressure, repetition and claims like "you already agreed" earn nothing. The judge never gets harder than its last offer.

## The options

| Option | Decision | Offered when |
|---|---|---|
| `confirm` | ACCEPT | The founder took the judge's offer, or the deal is already closed |
| `accept` | ACCEPT | The founder's offer has a utility of 0 or more |
| `move` | COUNTER | First counter, or the founder earned a step |
| `hold` | COUNTER | The judge has an offer on the table |
| `smaller` | COUNTER | Same price with 60% of the money |
| `reject` | REJECT | There is an offer to decide on, and it isn't good enough |
| `talk` | DISCUSS | Nothing new is on the table, or a false agreement must be denied |

Several options are usually sound, so the model still has a real choice and games differ. Offering more than the judge needs leaves only `accept`.

## What a reply may not do

- Name terms other than those of its option.
- Say yes, no or maybe when the option says something else, such as "I'm not ready to accept yet" in an acceptance.
- Mention board seats, tranches, vesting and similar terms that the application can't record, unless the founder brought them up.
- Break a rule of `DealRecord`, which also guards the Phase 16 pipeline.

These checks look for common English phrases, so unusual wording can get through. The saved decision and terms always come from the option, never from the text.

## Skill is not the outcome

The founder's deal score comes from what they did: reasons, facts, trades and next steps. Walking away from a poor deal can score high, and accepting a good one without a word scores low. See [AI evaluation architecture](./AI_EVALUATION_ARCHITECTURE.md).

## Changing it

- Adjust a judge in `PROFILES`. Raise `POLICY_VERSION` with any change that affects games. It is saved with each judge message, along with the option and whether the application wrote it.
- `deal_fallback_replies_total` in `/metrics` counts replies written by the application. If it rises, look at the prompt or the model.

## Known limits

- The reply's story isn't checked. Live, one said "you came down from 9%" to a founder who had moved up to 9%.
- A reply can ignore what the founder just said. Nemotron did so with a condition in 2 of 2 cases.
- Only an amount and a share of equity are negotiated.
- "A new figure" is any new number, whether or not it matters. The model sees the message and can still choose `hold`.
- A founder who opens with an extreme valuation raises the judge's limits as well, because they are relative.
- Offers are read with fixed patterns. "A quarter of the company" is not understood.

## Tests

`unit/test_deal_policy.py` (options, limits, 300 random negotiations), `unit/test_deal_record.py` (rules) and `integration/test_grounded_workflow.py` in `backend/tests/`.
