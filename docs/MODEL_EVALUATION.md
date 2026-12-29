# Model evaluation

**Recommendation: keep Nemotron 3.5 Lightning 30B.** It followed PitchFight's rules more often than Qwen4 in our tests, its serving setup is proven on our own GPU, where it is several times faster than the hosted version for long answers ([benchmarks](./MODEL_BENCHMARKS.md)), and it uses the least GPU memory of the larger models here. The main weakness to fix is that it sometimes returns an incomplete pitch scorecard.

Qwen4 35B is the runner-up. It separated strong from weak pitches more clearly, so it is worth a GPU trial if scoring quality becomes the priority.

Evaluated 2026-12-29.

## Shortlist

| | Nemotron 3.5 Lightning | Qwen4 35B | Qwen3.8 27B | Gemma 4 26B | gpt-oss 20B |
|---|---|---|---|---|---|
| Exact model | `nvidia/NVIDIA-Nemotron-3.5-Lightning-30B-A3B-NVFP4` | `Qwen/Qwen4-35B-A3B-FP8` | `Qwen/Qwen3.8-27B-FP8` | `google/gemma-4-26B-A4B-it` | `openai/gpt-oss-20b` |
| Tested by us | Yes: own GPU and hosted API | Yes: hosted API only | No | No | No |
| Parameters (active per token) | 30B (3B) | 35B (3B), plus a 20B lookup table | 27B (all) | 26B (4B) | 21B (3.6B) |
| Weights | 21.6 GB | 39.7 GB GPU + 20.5 GB RAM | 30.9 GB | 51.6 GB | 13.8 GB |
| Maximum context | 1M tokens | 1M | 262K | 262K | 131K |
| Instruction following (IFBench, publisher's own number) | 72.9 | not published on its card | 79.5 | not published on its card | not published on its card |
| vLLM version | 0.27.1 (running) | 0.36.0 or later | 0.17.0 or later | not checked | 0.10.1 or later |
| License | OpenMDW 1.1 | Apache 2.0 | Apache 2.0 | Apache 2.0 | Apache 2.0 |

Sizes, versions and licenses come from each model's Hugging Face page and vLLM's recipes. The IFBench scores come from different test setups, so they are a hint, not a ranking.

Why the last three were not tested:

- **Qwen3.8 27B** uses all its parameters for every token, so it should be slower than the others, which use 3 to 4 billion. It is the best fallback if Qwen4 proves hard to run.
- **Gemma 4 26B** needs over twice Nemotron's memory at the published precision, with no clear advantage for this product.
- **gpt-oss 20B** fits the cheapest GPU, but is the oldest and smallest option. Consider it if cost becomes the main concern.

## What we tested

We ran PitchFight's real prompts, through the backend's own orchestrator and scoring rules, on NVIDIA's hosted API. A pass means the output was valid **and** followed the task's rules. Nemotron ran 10 times per task and Qwen4 5 times, because Qwen4's hosted queue was very slow.

| Task | What had to be right | Nemotron | Qwen4 |
|---|---|---|---|
| Judge question | One question, not repeating a finished topic | 8/10 | 4/5 |
| Follow-up question | Exactly one question | 10/10 | 2/5 |
| Retry feedback | Notices the answer improved | 10/10 | 5/5 |
| Deal negotiation | Gives a response | 10/10 | 5/5 |
| Pitch scorecard | All six dimensions, valid scores | 18/20 | 7/8 |
| Deal scorecard | All six dimensions, valid scores | 10/10 | 5/5 |
| **Total** | | **66/70 (94%)** | **28/33 (85%)** |

Two further Qwen4 requests timed out at 150 seconds and are left out, since that reflects the hosted queue and not the model.

**Telling a strong pitch from a weak one** (average pitch score out of 100, same pitch with a good or a vague answer):

| | Strong answer | Weak answer | Gap |
|---|---|---|---|
| Nemotron | 52 (39 to 62) | 33 (28 to 40) | 19 |
| Qwen4 | 47 (46 to 48) | 19 (19 to 20) | 28 |

Both ranked the answers correctly on average. Nemotron's scores vary more, and its lowest strong score (38.75) fell below its highest weak one (39.75).

**Reading the answers:**

- Both stay in character and quote the founder's own numbers, including across turns.
- **Both sometimes get numbers wrong.** Nemotron described retention rising from 37% to 52% as a drop. Qwen4 turned $240 a month into "$11,500 annualized" (it is $2,880). A founder will notice this.
- Qwen4's rule breaks were nearly all from asking two or three questions at once.

## Fix next: incomplete scorecards

In 2 of 20 pitch scorecards, Nemotron stopped after two of the six dimensions. The same happened to a deal scorecard in a short trial before this run. The prompt lists all six, so the model is skipping them. The backend correctly rejects the result, but the player gets an error and has to try again.

The current "answer in JSON" setting guarantees valid JSON, not complete JSON. vLLM can enforce an exact schema instead, which should prevent this. That changes how the scoring tasks request output, so it was left out of Phase 12.

## Hardware

We use one **H100 (80 GB, $4.29/hour on Modal)**. NVIDIA publishes a tuned recipe for this exact model and GPU, and it is the only setup we have verified (deployed again on 2026-12-29).

Nemotron's weights take 21.6 GB, which leaves room for conversation memory at our limits (32,768 tokens, 32 requests at once). An 80 GB card is more than that needs. The model card also has a recipe for the older A100, and Modal's 40 GB A100 costs $2.19/hour, about half. It would probably fit, but it is untested and likely slower.

Qwen4 also targets one H100. It needs about 40 GB of system memory on top, already set in its profile. vLLM says it fits, but publishes no H100 measurements.

## Licensing

- **OpenMDW 1.1 (Nemotron):** free to use, change and distribute, with no restrictions on outputs. If you distribute the model itself you must include the license and notices. Suing someone over the model ends your rights.
- **Apache 2.0 (the others):** free commercial use with similar notice requirements.

Neither blocks commercial use of PitchFight. This is a plain reading, not legal advice.

## Limits of this evaluation

- The samples are small, built on one invented startup and one judge persona. A gap of one or two passes means little.
- The hosted Nemotron may not run at the same precision as the compressed version on our GPU. That version has passed the smoke test and two real judge questions through the full backend, but not this evaluation.
- Qwen4's response times (often over a minute) come from a congested shared service and say nothing about its speed on our own GPU.

## Raw answers

Every answer from this run is saved in `inference/results/eval-nemotron.json` and `eval-qwen4.json`.
