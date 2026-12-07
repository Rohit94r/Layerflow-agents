# Models

Agents never name a model. They ask for a **role**, and the role maps to the model in `.env` (or per workspace in
Settings → Models). Everything runs on local Ollama (CPU) by default.

| Role | Default model | RAM | Used for |
| --- | --- | --- | --- |
| `fast` | `qwen2.5:3b-instruct` | ~2.5 GB | extraction, intent, tagging, alt text, outlines, lead-score reasons, onboarding voice summary |
| `writer` | `qwen2.5:7b-instruct` (Q4) | ~4.7 GB | evidence-backed blog sections, advisor summaries |
| `embed` | `nomic-embed-text` | ~0.3 GB | dedupe, change detection |
| `vision` (optional) | `moondream` | ~1.7 GB | image understanding for alt text (`MODEL_VISION=moondream`) |

Rules first, model second: keyword matrices, clusters, doorway-page checks, SEO lengths, JSON-LD, lead scores,
dedupe and the quality checklist are deterministic Python. A model output never overrides a rule. If the writer
is unavailable, the fast model writes instead, and the item is flagged `model_fallback: true` for review.

## On a Hostinger KVM 4 (4 vCPU / 16 GB)

`OLLAMA_MAX_LOADED_MODELS=2`, `OLLAMA_KEEP_ALIVE=30m`, `OLLAMA_NUM_PARALLEL=1`, `OLLAMA_MEM_LIMIT=10g`: the fast model
and the embedder stay warm, and the writer loads when a writing step runs. Expect 6–15 minutes per article. Measure
on your server and record the numbers here:

```bash
cd apps/api && .venv/Scripts/python ../../scripts/bench_model.py --runs 3     # from your PC, against the same Ollama
```

## Options

| Want | Change in `.env` | Trade-off |
| --- | --- | --- |
| Lower RAM (8 GB machine) | `MODEL_WRITER=qwen2.5:3b-instruct` | weaker long-form prose |
| Better writing (KVM 8+) | `MODEL_WRITER=qwen2.5:14b-instruct` | ~9 GB, about 2× slower |
| GPU host | `OLLAMA_BASE_URL=http://<gpu-host>:11434`, remove `local-model` from `COMPOSE_PROFILES` | extra machine, 5–10× faster |
| Hosted / other API | `MODEL_PROVIDER=openai_compat` + `OPENAI_COMPAT_BASE_URL` + `OPENAI_COMPAT_API_KEY` | per-token cost |
| One workspace on a different model | Settings → Models (workspace `platform_models` override) | per workspace |

After changing models: `./scripts/vps/pull-models.sh && docker compose -f docker-compose.yml up -d api worker`.

The model gateway has a circuit breaker: after 3 failures in a row it stops calling the endpoint for 60 s, so a dead
model fails steps fast instead of hanging every run.
