# Boss model migration: Qwen2.5-7B-AWQ → Qwen3-8B-AWQ

**Decision:** the marketplace-pivot boss model is **Qwen3-8B-AWQ**, chosen for stronger
JSON / tool-calling and a reasoning ("thinking") mode, while still fitting the agreed
VRAM headroom.

This is an **operations change on the supercomputer** (`admin@100.86.188.31`), not a code
change. The gateway is already ready: it picks the model up from two env vars. Nothing in
`backend/` needs editing to switch — only to flip the env once the model is loaded.

---

## 1. Budget check (why 8B, not 14B)

| | Weights (AWQ 4-bit) | + KV cache (typical) | Fits in +2 GB headroom? |
|---|---|---|---|
| Qwen2.5-7B-AWQ (current) | ~5.5 GB | ~7–8 GB | baseline |
| **Qwen3-8B-AWQ (target)** | **~6.0 GB** | **~8–9 GB** | ✅ within +2 GB |
| Qwen3-14B-AWQ | ~9.5 GB | ~12 GB+ | ❌ needs VRAM freed elsewhere |

Approved new ceilings for this migration: **+2 GB VRAM** (→ ~19 GB enforced) and
**+7–10 GB system RAM**. The worker (Gemma-3-4B, RAM) and math (Gemma-3n, RAM) models are
unaffected. The extra RAM headroom covers vLLM's larger CPU-side buffers for the bigger
boss; it does **not** move the boss off the GPU.

## 2. Download the model (on the box)

```bash
# Use an official AWQ build only. Example (Hugging Face):
huggingface-cli download Qwen/Qwen3-8B-AWQ \
  --local-dir /home/admin/munimai/models/Qwen3-8B-AWQ
```
> Verify the served name you give vLLM (`--served-model-name qwen3-8b`) matches `LLM_MODEL`.

## 3. Serve it with vLLM on :8077 (replace the current boss process)

```bash
python -m vllm.entrypoints.openai.api_server \
  --model /home/admin/munimai/models/Qwen3-8B-AWQ \
  --served-model-name qwen3-8b \
  --quantization awq_marlin \
  --max-model-len 16384 \
  --gpu-memory-utilization 0.55 \
  --port 8077
```
Tune `--gpu-memory-utilization` so total boss VRAM stays ≤ the +2 GB ceiling (watch
`nvidia-smi`; start at 0.55 and nudge up only if KV cache is tight). Keep `--max-model-len`
no larger than the prompts actually need — it is the main KV-cache driver.

## 4. Flip the gateway (on the laptop, in `.env`)

```dotenv
LLM_MODEL=qwen3-8b
LLM_MODEL_PATH=/home/admin/munimai/models/Qwen3-8B-AWQ
```
Restart the gateway. `backend/config.py` reads these; no code edit needed.

## 5. Validate before trusting it

- `GET /health` → `model: true`.
- Run the router/tool-calling evals (the JSON tool-call suite) and the faithfulness/verifier
  evals — Qwen3's tool-call formatting differs from Qwen2.5, so **re-check that the
  verifier gate and clause-citation JSON still parse**. This is the real risk of the swap.
- Spot-check one full owner conversation and one bank sealed-file build.

## 6. Rollback (instant)

Point the env back and restart the boss process:
```dotenv
LLM_MODEL=qwen2.5-7b
LLM_MODEL_PATH=/home/admin/munimai/models/Qwen2.5-7B-Instruct-AWQ
```
Keep the Qwen2.5 weights on disk until Qwen3 has passed the evals above.

> **Finale safety:** do the swap and run the evals well before the 9 Dec freeze. If Qwen3
> fails any eval close to the deadline, roll back and ship on Qwen2.5 — the pivot does not
> depend on the model change.
