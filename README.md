# IncidentPilot

![screenshot](docs/screenshot.jpeg)

An agent that finds cloud misconfigurations, retrieves the matching runbooks and policies (RAG), proposes
one fix, waits for a human to approve it, applies it, and **only counts it as resolved when a deterministic
re-scan passes**. The model proposes; the checks decide.

> The AWS account is **simulated** with [moto](https://github.com/getmoto/moto), running in-process with
> fake credentials. Nothing here can touch a real AWS account.

**Live demo:**[Live link](https://incidentpilot-gl0j.onrender.com/) · **Stack:** FastAPI, boto3 + moto, Gemini, Postgres + pgvector, Docker, Render

## How it works

```mermaid
flowchart LR
  A[Scan simulated AWS] --> B[Finding]
  B --> C[Retrieve runbooks and policies]
  C --> D[Planner: Gemini or fixed rules]
  D --> E{Allowlist and resource guard}
  E -->|rejected| X[plan_failed]
  E -->|valid| F[Human approves]
  F --> G[Apply tool]
  G --> H[Re-scan]
  H -->|passes| I[resolved]
  H -->|fails| J[failed]
```

- **Checks** (`app/scanner.py`): S3 Block Public Access, S3 default encryption, S3 versioning, SSH open to
  `0.0.0.0/0`, RDP open to `0.0.0.0/0`.
- **Tools** (`app/tools.py`): four fix tools plus `escalate_to_human`. The agent may only call these, and only
  on the exact resource in the finding it is working on.
- **Retrieval** (`app/rag.py`): 25 short runbooks, postmortems and policies (`app/knowledge.py`), embedded and
  searched by cosine similarity, in memory or in Postgres with pgvector.
- **Policy awareness:** one document says `acme-public-assets` is intentionally public. A planner that reads
  it should escalate instead of blocking the public website; a fixed-rule planner would break the site.
- **Audit log** of every plan, approval, apply and verification.

## Run locally

```bash
pip install -r requirements-dev.txt
pytest -q && ruff check .
uvicorn app.main:app --reload          # http://localhost:8000
```

With no environment variables it runs in **demo mode**: fixed-rule planner and word-matching retrieval, clearly
labelled in the UI. Set `GEMINI_API_KEY` for AI planning and semantic retrieval.

| Variable | Purpose | Default |
| --- | --- | --- |
| `GEMINI_API_KEY` | Enables Gemini planning and embeddings | unset (demo mode) |
| `GEMINI_MODEL` | Planner model | `gemini-2.5-flash` |
| `GEMINI_EMBEDDING_MODEL` / `EMBED_DIM` | Embedding model and size | `gemini-embedding-001` / `768` |
| `DATABASE_URL` | Postgres with pgvector; otherwise in-memory | unset |
| `MAX_MODEL_CALLS_PER_HOUR` | Cost cap for a public demo | `60` |

## Deploy (free tiers)

1. **Database:** create a [Neon](https://neon.tech) project and copy its connection string (keep `sslmode=require`).
   The app runs `CREATE EXTENSION IF NOT EXISTS vector` itself.
2. **Backend and UI (one service):** on [Render](https://render.com), create a Web Service from this repo
   (Docker, `render.yaml` included). Set `GEMINI_API_KEY`, `GEMINI_MODEL` and `DATABASE_URL`.
3. Open the Render URL. The free tier sleeps when idle, so the first load can take about a minute.

Keep it to **one worker**: the simulated AWS account lives in process memory.

## Measure it

```bash
GEMINI_API_KEY=... python -m evaluation.run_eval     # writes results/eval.json
```

Compares keyword vs vector retrieval (hit@1, hit@3, MRR on 20 labelled queries) and remediation with and
without retrieval (correct action, resolved after re-scan). Offline runs print a warning and should not be quoted.

### Results

Run with: planner `gemini-2.5-flash`, embeddings `gemini-embedding-001`, 20 labelled queries, 9 seeded findings.

| Retrieval | hit@1 | hit@3 | MRR |
| --- | ---: | ---: | ---: |
| Keyword baseline | 0.95 | 1.00 | 0.975 |
| Vector search | 0.90 | 1.00 | 0.950 |

| Remediation | Correct action | Resolved after re-scan | Planner errors |
| --- | ---: | ---: | ---: |
| Without retrieval | 8 / 9 | 9 / 9 | 0 |
| With retrieval | 8 / 9 | 7 / 9 | 1 |

## Known limitations

- Simulated AWS only; five check types. Not a replacement for real CSPM tools.
- Incident state and the audit log are in memory and reset on restart.
- Tests use a fake LLM and a lexical embedder. Live Gemini and live pgvector behaviour must be verified by running
  the app with real keys.
- 25 documents is a small corpus; a keyword baseline can already do well on it. Report what the evaluation shows.
- Public demo has no authentication; it relies on a call cap and the sandbox being fake.
