# Model benchmarks

Nemotron 3.5 Lightning 30B on our own vLLM server and on NVIDIA's hosted API, using identical prompts.

**Result:** our server is faster and far more consistent, especially for long answers: a 500-token answer takes 2.6 s instead of 15.9 s. The hosted API starts short answers sooner from our test location and costs no GPU time, but it rejected 8% of requests for exceeding its rate limit.

## Side by side

2026-12-29, 20 requests per row, streaming, thinking off, temperature 0.2. Cells show **P50 / P95**.

| Prompt / output tokens | In flight | Latency, vLLM | Latency, hosted | Generation tok/s, vLLM (P50) | Generation tok/s, hosted (P50) |
|---|---|---|---|---|---|
| 143 / about 37 | 1 | 1.40 / 1.42 s | **1.08** / 3.09 s | 138 | 50 |
| 143 / about 37 | 4 | **1.47** / 1.76 s | 2.00 s / - | 146 | 28 |
| 952 / 250 | 1 | **1.88** / 1.89 s | 6.75 s / - | 338 | 40 |
| 950 / 250 | 4 | **2.25** / 2.26 s | 6.30 / 11.32 s | 240 | 43 |
| 3,363 / 500 | 1 | **2.64** / 2.67 s | 15.88 / 34.24 s | 351 | 32 |
| 3,364 / 500 | 4 | **3.45** / 3.49 s | 12.89 / 26.00 s | 236 | 41 |

| Prompt / output tokens | In flight | TTFT, vLLM | TTFT, hosted | Failed, vLLM | Failed, hosted |
|---|---|---|---|---|---|
| 143 / about 37 | 1 | 1.15 / 1.16 s | 0.41 / 1.02 s | 0/20 | 0/20 |
| 143 / about 37 | 4 | 1.22 / 1.50 s | 0.42 s / - | 0/20 | 2/20 |
| 952 / 250 | 1 | 1.14 / 1.15 s | 0.54 s / - | 0/20 | 8/20 |
| 950 / 250 | 4 | 1.21 / 1.23 s | 0.51 / 0.75 s | 0/20 | 0/20 |
| 3,363 / 500 | 1 | 1.22 / 1.25 s | 0.48 / 0.69 s | 0/20 | 0/20 |
| 3,364 / 500 | 4 | 1.34 / 1.37 s | 0.51 / 0.79 s | 0/20 | 0/20 |
| **Total** | | | | **0/120 (0%)** | **10/120 (8.3%)** |

"-" means fewer than 20 requests succeeded, too few for a P95. All hosted failures were HTTP 429 (too many requests). The averages, minimums and maximums are in the raw data.

## Why our time to first token looks slow

Most of it is distance, not the model. The OpenAI library opens a new connection for each streamed request, and the test machine is far from our server's region (US East). Measured directly on short prompts:

| | TTFT (P50) |
|---|---|
| New connection per request, as in the benchmark | 1.14 s |
| Open connection reused | 0.39 s |
| Of which network round trip | 0.31 s |

The model itself therefore needs roughly 0.1 s. A backend running in or near US East should see a TTFT well under half a second. Ordinary (non-streamed) backend calls already reuse connections.

## Cold start

| Step | Time |
|---|---|
| First request until the server answers | **291 s** (4 min 51 s) |
| First answer after that | 1.7 s |

This is one measurement, with the model already in the cache volume. Loading the weights took about 35 s; most of the rest was vLLM preparing and warming up the model.

While the GPU starts, Modal rejects requests with HTTP 503 straight away instead of queueing them.

## Cost

The full session (cold start, all checks, 120 benchmark requests and the 10-minute idle window) ran for about 20 minutes and cost **$1.43**, of which $1.40 was the H100. The GPU then shut down on its own, about 10 minutes after the last request.

| | Self-hosted | NVIDIA hosted |
|---|---|---|
| Pay for | $4.29 per GPU-hour while running, idle time included | No GPU cost to us; subject to account limits |
| After an idle period | About 5 minutes of 503 errors | No wait observed |
| Limits | One GPU, configured for up to 32 requests at once (4 tested) | Requests per minute |

## Which to use

- **Development and occasional use:** hosted. There is no cold start or GPU bill. Set `MODEL_REQUEST_TIMEOUT=60` or more: the slowest benchmark request took 54 s, over the 30-second default.
- **Demos and steady traffic:** self-hosted, warmed up beforehand. Scorecards arrive several times sooner and nothing is rate-limited.

## Earlier hosted run

The same benchmark ran against the hosted API earlier that day with different session IDs in the prompts. Long answers were quicker then (P50 10.85 s against 15.88 s) and the failure rate was higher (16 of 120). Hosted speed clearly varies by time of day, so treat its figures as a snapshot.

## Method

- Tool: `inference/benchmark.py --seed final` for both providers. Each prompt starts with a unique ID so prefix caching can't flatter the results, and the seed makes the prompts identical on both sides.
- **Latency:** from sending the request to the end of the stream. **TTFT:** to the first piece of answer text. Both include the network.
- **Generation tok/s:** output tokens after the first, divided by the time between first and last. Counts come from the server. For the short prompt this covers only about 0.25 s per request on vLLM, so it is less precise.
- vLLM ran first and the hosted API a few minutes later, from the same machine.
- With 20 samples, P95 is the second-slowest request: a rough guide.
- Medium and long answers were cut at their token limit on purpose, to keep lengths equal.
- NVIDIA doesn't disclose its GPU or model precision. Ours is 1x H100, vLLM 0.27.1, NVFP4.

Raw data in [`inference/results/`](../inference/results/):

| File | Contents |
|---|---|
| `vllm-nemotron.json` | Self-hosted benchmark |
| `nvidia-hosted-nemotron-final.json` | Hosted benchmark compared above |
| `vllm-live-checks.txt` | Cold start, authentication, streaming, timeout and connection checks |
| `nvidia-hosted-nemotron.json`, `...-rerun-*.json` | Earlier hosted run and its two repeated settings |
