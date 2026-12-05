# Agentic RAG Platform

Full-stack **Agentic Retrieval-Augmented Generation (RAG)** application featuring a multi-agent **LangGraph + FastAPI** backend, **PostgreSQL** (`AsyncPostgresSaver` + SQLAlchemy/Alembic), **ChromaDB** + **Cohere** reranking, a **Golden Q&A** fast-path override cache, **Human-in-the-Loop (HITL)** audit escalation with **Telegram** admin alerts, and a **React + TypeScript + Vite** frontend.

---

## Repository Structure

```text
agentic-rag/
├── app/                      # FastAPI + LangGraph backend (Poetry, Python 3.13+)
│   ├── alembic/              # Database migrations
│   ├── evals/                # LangSmith evaluation dataset, judges, and runner
│   ├── src/
│   │   ├── agent/            # LangGraph workflow, prompts, retriever, Golden Q&A cache
│   │   ├── api/v1/           # Auth, Chat (SSE & sync), Documents, Audit, Golden Q&A routes
│   │   ├── core/             # Config, DB engine, JWT security, Postgres checkpointer
│   │   ├── models/           # SQLAlchemy ORM models (User/RBAC, DocumentSource, AuditLog)
│   │   ├── schemas/          # Pydantic v2 request/response schemas
│   │   ├── scripts/          # DB seeding (seed_admin.py)
│   │   └── services/         # Background document indexer & Telegram alerting
│   └── tests/                # Pytest unit & integration test suites
├── docs/screenshots/         # UI & Telegram alert screenshots
├── docker-compose.yml        # Full-stack Compose (pgvector + backend + frontend)
└── frontend/                 # React 19 + TypeScript + Vite SPA
    └── src/
        ├── config/           # Industry-adaptable domain configuration (domain.config.ts)
        ├── context/          # Auth/RBAC context & partitioned localStorage thread store
        ├── features/         # Chat UI, Login, Audit Queue, Documents, Golden Q&A Console
        └── lib/              # Fetch API client & POST ReadableStream SSE client
```

---

## Key Features

### Multi-Agent RAG Pipeline & Persistent Memory
- **LangGraph Orchestration (`app/src/agent/main.py`):** Routes queries through `initial_agent` (intent & clarification check) → `decomposer_agent` → parallel `retriever_agent` (ChromaDB) → `reranker_agent` (Cohere `rerank-v4.0-fast`) → `synthesizer_agent` → `validator_agent` with targeted retry routing.
- **PostgreSQL Checkpointer (`app/src/core/checkpointer.py`):** Persists conversation state across turns via `AsyncPostgresSaver`, namespaced per `thread_id = {user:{id}|anon}:conv:{conversation_id}`.

### Real-Time SSE Streaming & Error-Cause Escalation
- **SSE-over-`POST` (`POST /api/v1/chat/stream`):** Streams live node-by-node `status` stages (`understanding`, `planning`, `searching`, `reranking`, `synthesizing`, `validating`), `sources`, `token`s, `audit_escalation`, and `done` events (with `POST /api/v1/chat/query` as synchronous fallback).
- **HITL Audit & Telegram Alerts:** Inquiries scoring below the confidence threshold—or encountering upstream errors—are persisted to `AuditLog` (`pending`) and sent to Telegram with root-cause classification (`low_confidence`, `rate_limit`, `network_error`, `retrieval_error`, `llm_error`), query/answer excerpts, and source document attachments.

### Knowledge Base & Golden Q&A Hotfixes
- **Background Document Indexing (`POST /api/v1/documents/upload`):** Accepts `.pdf`, `.docx`, and `.txt` (up to 50 MB), tracks status (`pending` → `vectorizing` → `indexed` / `failed`) and `chunk_count`, and embeds chunks into ChromaDB via FastAPI `BackgroundTasks`.
- **Golden Q&A Override Cache (`/api/v1/golden-qa/`):** Fast-path LLM semantic cache over `golden_qa.md` (with `difflib` fallback) returning verified operator overrides immediately at `1.0` confidence before invoking the full graph.

### Dual-Zone Frontend (`frontend/`)
- **End-User Chat:** Supports anonymous or authenticated threads, live SSE progress, `AbortController` stop button, collapsible source citations, and user-friendly escalation notices (never exposing raw `confidence_score`).
- **RBAC-Gated Operator Console (`/ops/*`):** Audit Queue with one-step **Resolve & Promote to Golden Q&A**, Document upload + live polling while `pending`/`vectorizing`, and Golden Q&A CRUD + `/check` sandbox.

### LangSmith Evaluation Suite (`app/evals/`)
- **4-Metric LLM-as-Judge Pipeline (`app/evals/evaluators.py`):** Evaluates `context_recall`, `context_precision`, `faithfulness`, and `answer_relevance` (normalized `0.0`–`1.0`) using `gemini-2.5-flash` structured-output judges.
- **Dataset & Golden Q&A Sync (`app/evals/run_eval.py`):** Runs against `app/evals/dataset.json` via LangSmith (`--sync-dataset`, `--include-golden-qa`, `--prefix`).

### Production Hardening & Containerization
- **Readiness Probe & Env-Configured CORS (`app/src/core/main.py`):** `GET /health` verifies PostgreSQL (`SELECT 1`) and `pgvector` extension availability (`503` if degraded); `CORS_ORIGINS` restricts allowed browser origins via environment config.
- **Rate Limiting & Structured Logging:** `slowapi` rate limits (`CHAT_RATE_LIMIT_AUTH`, `CHAT_RATE_LIMIT_ANON`) backed by `UPSTASH_REDIS_URL` with in-memory fallback, plus `X-Request-ID` tracing and `LOG_FORMAT=json|console` output.
- **Docker & Compose:** Multi-service `docker-compose.yml` orchestrating `pgvector/pgvector:pg16`, the FastAPI backend (`app/Dockerfile`), and the Nginx-served React frontend (`frontend/Dockerfile`, `frontend/nginx.conf` with SSE buffering disabled).

---

## Screenshots

### User Interface
| Chat Landing (`/`) | Grounded Answer & Citations (`/`) |
| :---: | :---: |
| ![User Chat Landing](docs/screenshots/user-chat-landing.png) | ![User Chat with Citations](docs/screenshots/user-chat-citations.png) |

### Operator Console (`/ops/*`)
| Operator Login (`/login`) | Audit Queue (`/ops/audit`) |
| :---: | :---: |
| ![Operator Login](docs/screenshots/admin-login.png) | ![Audit Queue](docs/screenshots/admin-audit-queue.png) |

| Documents Knowledge Base (`/ops/documents`) | Golden Q&A Console (`/ops/golden-qa`) |
| :---: | :---: |
| ![Documents Knowledge Base](docs/screenshots/admin-documents.png) | ![Golden Q&A Console](docs/screenshots/admin-golden-qa.png) |

### Telegram HITL Escalation Alerts
<img src="docs/screenshots/telegram-audit-alert.jpg" alt="Telegram Audit Alert" width="360" />

---

## Getting Started

### 1. Backend (`app/`)

```powershell
cd app
poetry install
```

Configure `app/.env` with your environment variables:

```env
DATABASE_URL=postgresql+asyncpg://user:password@host/dbname?ssl=require
SECRET_KEY=your-32-byte-minimum-secret-key
GOOGLE_API_KEY=your-google-api-key
GROQ_API_KEY=your-groq-api-key
COHERE_API_KEY=your-cohere-api-key

# Optional: Telegram Admin Alerts
TELEGRAM_BOT_TOKEN=your-telegram-bot-token
TELEGRAM_ADMIN_CHAT_ID=your-chat-id
```

Run migrations, seed the initial admin/RBAC baseline, and start the API server:

```powershell
poetry run alembic upgrade head
poetry run python -m src.scripts.seed_admin
poetry run uvicorn src.core.main:app --reload
```

Default seeded admin credentials (override via `SEED_ADMIN_EMAIL` / `SEED_ADMIN_PASSWORD`): `admin@academy.edu` / `AdminPassword123!`.
Interactive API docs are available at `http://localhost:8000/docs`.

### 2. Frontend (`frontend/`)

```powershell
cd frontend
npm install
npm run dev
```

The Vite dev server runs on `http://localhost:5173` and proxies `/api` requests to the backend (or configure `VITE_API_BASE_URL`).

### 3. Full Stack with Docker Compose

From the repository root (with your API keys set in `app/.env`):

```powershell
docker compose up --build
```

Run migrations on a fresh local database volume:

```powershell
docker compose exec backend alembic upgrade head
```

- **Frontend:** `http://localhost`
- **Backend API & Docs:** `http://localhost:8000` / `http://localhost:8000/docs`

---

## Testing & Verification

### Backend
```powershell
cd app
poetry run python -m pytest
poetry run pyright src/
```

### LangSmith RAG Evaluation
```powershell
cd app
poetry run python -m evals.run_eval --sync-dataset --include-golden-qa
```

### Frontend
```powershell
cd frontend
npx tsc --noEmit
npm run build
```

