# Inference: self-hosted model serving

Runs PitchFight's model on a Modal GPU with vLLM, behind an OpenAI-compatible HTTP API.

```
FastAPI backend  ->  Modal proxy (auth)  ->  vLLM on 1x H100  ->  Nemotron 3.5 Lightning
```

The backend talks to it over HTTP only, through `backend/app/ai/providers/vllm.py`. Nothing here is installed into the backend's virtualenv, and no model runs on your own machine.

| File | Purpose |
|---|---|
| `config.py` | Models that can be served (profiles), GPU, limits, cache volumes |
| `serving.py` | Builds the `vllm serve` command and waits until it is ready |
| `modal_app.py` | The Modal deployment |
| `smoke_test.py` | Checks a deployed server without the backend |
| `benchmark.py` | Latency, TTFT and tokens/sec, for this server or NVIDIA's hosted API |
| `results/` | Raw benchmark and evaluation data |
| `tests/` | Local tests, no GPU or network |

Related: [model choice](../docs/MODEL_EVALUATION.md), [measurements](../docs/MODEL_BENCHMARKS.md), [first deployment log](./PHASE_12A_RESULTS.md).

## Cost

Rates from `modal billing rates` on 2026-12-29: an H100 is **$4.29/hour**, plus small CPU and memory charges.

- **Deploying does not start the GPU.** It starts with the first request, and any request starts it, including a health check or `/v1/models`.
- **It then runs until 10 minutes after the last request** (`SCALEDOWN_WINDOW_SECONDS`). One stray request therefore costs the cold start plus 10 minutes, roughly $1.
- **At most one GPU runs at a time** (`max_containers=1`).
- For scale: a full test session on 2026-12-29 (cold start, all checks, benchmark, idle window) cost $1.43.

Never point an uptime monitor at this server: it would keep the GPU running all day, about $103.

## One-time setup

```bash
pip install -r inference/requirements.txt
modal setup                                          # log in
modal secret create huggingface-secret HF_TOKEN=...  # model downloads
modal workspace proxy-tokens create                  # prints a wk-... / ws-... pair
```

The proxy token is what clients authenticate with; requests without it are rejected. Export it for the scripts here, and put it in `.env` for the backend. Never commit it.

```bash
export MODAL_KEY=wk-...
export MODAL_SECRET=ws-...
```

## Deploy, check, stop

```bash
modal deploy inference/modal_app.py                  # prints the server URL
python inference/smoke_test.py https://<server-url>  # starts the GPU
modal app logs pitchfight-nemotron-inference
modal app stop pitchfight-nemotron-inference         # stops the GPU and removes the deployment
```

The very first start also downloads about 22 GB into the `pitchfight-hf-cache` volume. Later starts reuse it and take about 5 minutes. `smoke_test.py` does not wait, so rerun it if it fails with a 503 while the GPU is starting. If the model fails to load, the container now fails immediately with vLLM's exit code instead of holding the GPU for the 20-minute startup limit.

After `modal app stop`, deploy again before the next use.

### Serving the other model

`config.py` defines two profiles. `nemotron` is the default and is validated. `qwen` (Qwen4-35B-A3B) follows vLLM's published recipe but **has not been deployed yet**. It becomes a separate Modal app, so it doesn't replace Nemotron.

```bash
INFERENCE_PROFILE=qwen modal deploy inference/modal_app.py
INFERENCE_PROFILE=qwen python inference/smoke_test.py https://<qwen-server-url>
modal app stop pitchfight-qwen-inference
```

In PowerShell, set it first: `$env:INFERENCE_PROFILE = "qwen"`.

## Use it from the backend

In `.env`:

```env
MODEL_DEFAULT_ALIAS=nemotron
MODEL_NEMOTRON_BASE_URL=https://<server-url>
MODEL_NEMOTRON_NAME=pitchfight-nemotron
MODAL_KEY=wk-...
MODAL_SECRET=ws-...
MODEL_REQUEST_TIMEOUT=30
```

Set `MODEL_DEFAULT_ALIAS=nvidia` for NVIDIA's hosted API, or `fake` for canned answers. No code changes either way. To check a provider through the backend's own model layer:

```bash
cd backend
python -m scripts.test_real_model nemotron   # starts the GPU
python -m scripts.test_real_model nvidia
```

The GPU takes about 5 minutes to start. Until it is ready, Modal rejects every request immediately and the API returns HTTP 503, so a longer timeout does not help. Any request triggers the start: send one 5 to 10 minutes before a demo, then another to confirm.

## Streaming

Send `"stream": true` to `/v1/chat/completions` and vLLM answers with Server-Sent Events. Always send `"chat_template_kwargs": {"enable_thinking": false}` too: with thinking on, short answers come back empty.

```bash
curl -N https://<server-url>/v1/chat/completions \
  -H "Authorization: Bearer $MODAL_KEY.$MODAL_SECRET" -H "Content-Type: application/json" \
  -d '{"model": "pitchfight-nemotron", "stream": true, "max_tokens": 100,
       "messages": [{"role": "user", "content": "Ask a founder one sharp question."}],
       "chat_template_kwargs": {"enable_thinking": false}}'
```

In the backend, use `ModelClient.stream()`; see the [model abstraction guide](../docs/architecture/MODEL_ABSTRACTION_GUIDE.md).

## Benchmark

```bash
# This server (starts the GPU)
python inference/benchmark.py https://<server-url> --output inference/results/vllm-nemotron.json

# NVIDIA's hosted API (needs NVIDIA_API_KEY exported)
python inference/benchmark.py --provider nvidia \
  --model nvidia/nemotron-3.5-lightning-30b-a3b --output inference/results/nvidia-hosted-nemotron.json
```

The same `--seed` sends the same prompts, so use one seed to compare providers, and a new one to repeat a run on a server that is still warm. If the GPU is off, the benchmark waits for it to start.

By default it sends 20 requests for each of three prompt sizes, one at a time and then four at a time. A cold start is recorded separately and never mixed into the results.

## Tests

```bash
cd inference
python -m pytest
```

## Known limits

- If vLLM crashes after it has started, such as running out of GPU memory mid-request, the container isn't replaced until Modal scales it down. Clients see errors until then; `modal app stop` and a new deploy fix it immediately.
- Running these commands on Windows may need `PYTHONUTF8=1`, because the Modal CLI prints characters the default console encoding rejects.
