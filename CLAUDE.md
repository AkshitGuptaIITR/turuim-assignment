# AI Knowledge Inbox

Interview assignment: a single-user web app to save notes and URLs, then ask questions answered only from that content, with cited sources. Reviewers grade reasoning, clarity and code quality over the number of features. Timebox: 6–12 hours.

## Read first

- [Requirements.md](Requirements.md): what to build. **[Brief]** items are mandatory, **[Added]** items are ours.
- [Decisions.md](Decisions.md): what we chose and why (D1, D2, ...).
- [API.md](API.md): endpoints, request and response shapes, error codes and limits.
- [Implementation-Plan.md](Implementation-Plan.md): folder structure, build order and the check that ends each phase.

Follow these documents. If code needs to differ from one, stop and ask, then update the document in the same change. Don't reopen a decided item without a new reason.

## Stack

- **Backend:** Python, FastAPI, SQLite, NumPy, trafilatura
- **AI:** Gemini for embeddings and answers
- **Frontend:** React, TypeScript, Tailwind, Vite

Don't add LangChain, a vector database, Redis, Celery, TanStack Query, a state library or auth. Each was considered and rejected, or is out of scope. Ask before adding any other dependency.

## Rules that must hold

**Ingestion**
- Check every URL and every redirect target for internal or private addresses before fetching it.
- Save an item's chunks and its `ready` status in one transaction.
- Every background failure must end with the item `failed` and a readable reason. On startup, mark leftover `processing` items as `failed`.
- Never return the original HTML from the API.

**Answering**
- Search only `ready` items.
- Use chat history only to rewrite follow-up questions. Never include it in the answer prompt.
- Treat saved content as data, not instructions, and say so in the prompt.
- Remove citations that don't match a retrieved chunk. If none remain, treat the question as unanswered.
- If no chunk passes the minimum score, don't call the LLM for an answer.

**Embeddings**
- `gemini-embedding-2` needs different text prefixes for questions and documents. It doesn't support `task_type`.
- Store the model name with each chunk, and never compare vectors from different models.

**Frontend**
- Reload `GET /items` whenever the SSE connection opens or reconnects.
- When two versions of an item disagree, keep the one with the later `updated_at`.

**AI failures (D18)**
- Retry only temporary failures, and stay within the time limits. Never retry an invalid key or a used-up daily limit.
- Retries happen only in the Gemini module.
- Log every Gemini call attempt, and one summary line per question and per saved item.
- Saved items and chat history must keep working when Gemini is unavailable.

## Code conventions

- Keep API routes, business logic, storage and external calls in separate modules. Routes only validate input, call a service and shape the response.
- All Gemini calls go through one module. All SQL stays in the storage layer.
- Don't block the event loop with slow synchronous work in async code.
- Put limits, model names and tuning values in one configuration module, not inline.
- Use the single error format in `API.md` for every error.
- Log as structured data with a request ID, plus the item ID for background work. Never log API keys, and keep full prompts and saved content out of default logs (only log them when `LOG_TRACE_PAYLOADS=true`).
- Prefer simple, readable code. Don't add abstractions for needs we don't have yet.

## Secrets

- Never read, print or edit `.env`. The user manages it.
- Document each new environment variable in `.env.example` with a placeholder value.
- Keep `.env` and the SQLite database file out of git.

## Testing

- Cover chunking, retrieval, URL safety, citation checks and API validation (NFR-6).
- Tests must not call Gemini or the internet. Replace both with fakes.
- The RAG evaluation is separate from the tests, and is the only check that calls Gemini.
- Run the relevant tests before calling work done, and report failures as they are.
- Never invent measurements. Evaluation scores and search timings in the README must come from real runs.

## Priorities

Finish the **[Brief]** requirements end to end first, then the RAG evaluation, then the other additions. The rules above are part of the core work, not extras. If time runs short, follow the cut order in `Requirements.md`.

## Commands

The backend uses [uv](https://docs.astral.sh/uv/). Add packages with `uv add`, or `uv add --dev` for test packages, and commit `uv.lock`. Don't use pip.

| Where | Task | Command |
|---|---|---|
| `backend/` | Install | `uv sync` |
| `backend/` | Run on port 8000 | `uv run uvicorn app.main:create_app --factory --reload --timeout-graceful-shutdown 3` |
| `backend/` | Test | `uv run pytest` |
| `backend/` | Run the RAG evaluation | `uv run python -m evaluation.run` |
| `frontend/` | Install | `npm install` |
| `frontend/` | Run on port 5173 | `npm run dev` |
| `frontend/` | Type check and build | `npm run build` |
| `frontend/` | Test | `npm test` |

The evaluation calls Gemini, and can wait a minute or two for the free tier's rate limit. It saves embeddings in a file that git ignores.
