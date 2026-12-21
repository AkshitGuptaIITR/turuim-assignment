# AI Knowledge Inbox

A single-user web app to save notes and web pages, then ask questions that are answered only from that saved content, with cited sources.

- Save a note, or a URL that the server fetches and turns into clean text.
- Ask a question. The answer cites numbered sources, and each source shows the exact text it came from.
- If the saved content doesn't contain the answer, the app says so instead of guessing.
- Items are processed in the background, and their status updates live. Failed items show why and can be retried.
- The chat is saved, follow-up questions such as "can I cancel it?" are understood, and any item can be opened to read its full text.

The requirements, decisions and API are in [Requirements.md](Requirements.md), [Decisions.md](Decisions.md) and [API.md](API.md). Decisions are numbered (D1, D2, ...) and referred to below.

## Setup

You need [uv](https://docs.astral.sh/uv/getting-started/installation/), Node 22.12 or later, and a free [Gemini API key](https://aistudio.google.com/apikey).

1. Copy `.env.example` to `.env` and set `GEMINI_API_KEY`.
2. Install the backend dependencies and start the server on port 8000:

   ```shell
   cd backend
   uv sync
   uv run uvicorn app.main:create_app --factory --timeout-graceful-shutdown 3
   ```

   `uv sync` creates `backend/.venv`, installs Python if missing (matching `backend/.python-version`), and installs the locked packages from `backend/uv.lock` (including `pytest`).

3. In a second terminal, install the frontend dependencies and start the dev server, then open <http://localhost:5173>:

   ```shell
   cd frontend
   npm install
   npm run dev
   ```

| Task | Folder | Command |
|---|---|---|
| Backend tests | `backend/` | `uv run pytest` |
| Frontend tests | `frontend/` | `npm test` |
| Type check and build | `frontend/` | `npm run build` |
| RAG evaluation (calls Gemini) | `backend/` | `uv run python -m evaluation.run` |

The database is one SQLite file, `knowledge_inbox.db` in the project folder. Delete it to start again.

**Your data and the free tier.** On the free tier, Google may use the content you send to Gemini to improve its products. That includes saved notes, page text and questions. Don't save anything private with a free key. The paid tier doesn't use your content this way (D2).

**Rate limits.** Google doesn't publish free-tier limits for these models. Your AI Studio dashboard shows them. When a limit is hit, the app waits and retries within a fixed time, and then says what happened (D18).

## How it works

```text
Save:  POST /ingest ─► saved as "processing", returns at once (202)
                       └─► background task: fetch page ─► extract text ─► split into chunks
                                            ─► embed (Gemini) ─► save chunks + "ready" together
                                            └─► announce the new status over SSE (GET /events)

Ask:   POST /query ─► rewrite a follow-up using the last 3 questions and answers (Gemini)
                  ─► embed the question (Gemini) ─► compare with every saved chunk (NumPy)
                  ─► keep the top 5 above a minimum score ─► answer from those chunks only (Gemini)
                  ─► remove citations that don't match a chunk ─► save the answer with its sources
```

| Part | Choice | Why |
|---|---|---|
| Backend | FastAPI | Validation built in, and Python has the best tools for extracting text from pages (D1) |
| AI | Gemini: `gemini-embedding-2` and `gemini-3.5-flash-lite` | One free key covers both. The larger Flash model allowed 20 requests a day and was often overloaded (D2) |
| Storage and search | SQLite and NumPy | One file, nothing to install, and an item with its chunks is saved in one transaction (D3) |
| RAG pipeline | Our own code, no LangChain | Five steps that we can log, time and test one by one (D13) |
| Live updates | Server-Sent Events | Only the server needs to send, and the browser reconnects by itself (D6) |
| Frontend | React with plain hooks, TypeScript, Tailwind and Vite | The state is small: a list, a chat and some forms (D10–D12) |

**Backend layout** (`backend/app`). Routes only validate input, call a service and shape the response.

| Folder or file | What it holds |
|---|---|
| `routes/` | The endpoints in API.md |
| `services/` | Saving and processing items, answering questions, and sending live updates |
| `rag/` | Chunking, search, citation checks and the prompts |
| `storage/` | All SQL |
| `web/` | Fetching pages safely and extracting their text |
| `gemini.py` | Every Gemini call, with its retries and logging |
| `config.py` | Limits, model names and tuning values |
| `errors.py` | Our error types and the single error format |

**Frontend layout** (`frontend/src`): `api/` holds the fetch calls and types, `hooks/` holds the state, and `components/` holds the UI.

## Chunking

**Approach:** recursive splitting (D4). Text is split at blank lines first, so paragraphs stay together. A paragraph that is too long is split at sentences, and a sentence that is too long at words. Small neighbouring pieces are joined up to the limit.

- **Size:** at most 500 tokens, estimated as 4 characters per token, with up to 50 tokens of overlap. The limit includes the overlap, so a chunk is never larger than the configured size.
- **Overlap** starts at a sentence if one fits, or else at a word, so a chunk never starts in the middle of a word.
- **Short notes** fit in one chunk and stay whole.
- **Page titles** are embedded with every chunk, so a chunk from the middle of an article still carries its topic.
- **Chunks are exact slices of the saved text,** so the app can highlight a cited chunk inside the full text.

**Why:** one set of rules handles both a two-line note and a long article, needs no extra API calls, and is easy to explain and test. Fixed-size chunks would cut through sentences. Heading-based chunks would fail on notes and messy pages. Semantic or LLM-based chunking costs extra calls and is harder to debug.

**Extraction matters as much as splitting.** trafilatura finds an article's main text, but its plain-text output has no blank lines between paragraphs. We build the text from its list of blocks instead. On one long essay, this turned a single 66,000-character paragraph into 234 paragraphs.

**Evidence:** the evaluation compared 250, 500 and 1,000 tokens (see [Evaluation](#evaluation)). All three found everything needed in the top 5. We kept 500, because it gives the model more context than 250 and sends 44% less text than 1,000.

## Vector store

**Choice:** embeddings are stored as binary data in the same SQLite file as the items. For each question, NumPy computes the cosine similarity with every chunk of every `ready` item (D3).

**Why:**

- **One store.** An item, its chunks and its `ready` status are saved in one transaction, so a failure halfway through leaves nothing searchable. A separate vector database would need to be kept in step with SQLite.
- **Nothing to install** for a reviewer, and the data survives a restart.
- **Exact results.** Checking every chunk always finds the true closest matches. Many vector databases use approximate search by default.
- **Fast enough.** With 10,000 chunks on the development laptop, loading the embeddings from SQLite took 77 ms and the search took 3 ms (medians of 30 searches).

Each chunk stores the name of the model that embedded it. Vectors from different models can't be compared, so the server refuses to start if the configured model doesn't match the saved chunks.

## Answering

- **Retrieval (D5):** the top 5 chunks are kept if they score at least 0.58. If none do, the question is declined without calling the model.
- **The answer prompt** contains only the question and the numbered chunks, as JSON. JSON marks clearly where each chunk ends, so text inside a note can't pretend to be a new instruction. The instructions also say that the chunks are data, not instructions.
- **Declining (RAG-7):** a question is declined at one of four points: nothing is saved, no chunk scores high enough, the model says the chunks don't answer it, or the answer has no valid citation. The log line names which one.
- **Citations (D7):** the model may only cite the numbers it was given. The server removes any number that doesn't match a chunk, renumbers the rest in order, and attaches each chunk's text as the source. The model can't invent a source, because the sources come from our database.
- **Follow-ups (D14):** when there is earlier chat, Gemini first rewrites the question so that it stands alone, using the last 3 questions and answers. Only the rewritten question is used to search and to answer. The chat history never reaches the answer prompt, so an earlier mistake can't be repeated as a fact.

## Evaluation

`uv run python -m evaluation.run` runs the app's own chunking, search and answering code over 15 made-up documents and 22 questions. Because the documents are made up, a correct answer can't come from the model's own knowledge. The questions are:

- **6 direct:** they use the document's words.
- **6 reworded:** they use different words.
- **4 that need two sources.**
- **6 unanswerable:** including some that sound close to a saved document, such as how many orders were lost in an outage that is saved.

Each answerable question lists the exact sentences its answer needs. Search counts as correct only if a retrieved chunk contains them. Embeddings are saved in a file that git ignores, so later runs only call Gemini for the answers. The results below are from the run on 2026-12-21.

**Retrieval by chunk size** (16 answerable questions):

| Chunk size | Chunks | Right chunk first | Everything needed in top 3 | Everything needed in top 5 | Characters sent to the model |
|---|---|---|---|---|---|
| 250 tokens | 53 | 13 | 15 | 16 | 3,722 |
| **500 tokens** | 30 | 14 | 15 | 16 | 6,398 |
| 1,000 tokens | 18 | 14 | 16 | 16 | 11,401 |

**Minimum score** (at 500 tokens):

| Minimum score | Answerable questions that keep everything needed | Unanswerable questions stopped before the model |
|---|---|---|
| 0.55 | 16 of 16 | 1 of 6 |
| **0.58** | 16 of 16 | 1 of 6 |
| 0.60 | 16 of 16 | 2 of 6 |
| 0.62 | 14 of 16 | 3 of 6 |
| 0.70 | 10 of 16 | 5 of 6 |

No score separates the two groups. The weakest chunk that an answer needed scored 0.605, while the best match for one unanswerable question scored 0.754, because its topic is saved but the detail isn't. So the minimum score only removes clear mismatches, and the model makes the final decision.

**Full answers** (at 500 tokens and 0.58):

| Questions | Correct |
|---|---|
| Direct | 6 of 6 |
| Reworded | 6 of 6 |
| Two sources | 4 of 4 |
| Unanswerable, declined | 6 of 6 |

"Correct" means that the answer has the expected facts and cites the expected documents, or that an unanswerable question is declined.

**What the evaluation changed:**

- The model first answered "What is the capital of Portugal?" from its own knowledge, and cited a travel note that doesn't say it. The instructions now say that a chunk must *state* the answer, and that a chunk that only mentions the subject doesn't count.
- The minimum score went from 0.60 to 0.58, to leave a margin below 0.605.
- The retrieval numbers were the same in all five runs.

**Limits of this evaluation:**

- 22 questions is a small set.
- The minimum score and the instructions were tuned on the same questions they're tested on, so new questions may do worse.
- Answers vary between runs. In the four earlier runs, all three that reached the "orders lost" question answered it instead of declining. The model said the outage report doesn't mention lost orders, and added a cited fact from it. That's true, but it should have been declined.
- In three of the four earlier runs, Gemini replaced the € sign with a space in one answer, while the source showed it correctly.

## Reliability

**Background processing (D6):**

- Saving returns in a few milliseconds. Two items are processed at a time, and the rest wait their turn.
- Questions search only `ready` items, so the app stays usable while items are processing.
- Every failure ends with the item `failed` and a readable reason. On startup, items left `processing` by a restart are marked `failed`, so nothing stays stuck.
- Saving the same note or URL twice is rejected. A failed item can be retried, and it reuses the same item (D9).
- When the backend stops, it waits at most 3 seconds for unfinished work. Without that limit, it was still running 12 seconds later.

**Live updates:**

- The server starts listening for a browser's events before the connection opens. The browser reloads the item list each time the connection opens, so no status change can fall between the two.
- Responses and live updates can arrive in any order. For each item, the version with the later `updated_at` wins, and the server makes sure every status change moves `updated_at` forward.

**Fetching pages safely (SSRF):**

- The server fetches the URL, so without checks someone could use it to read pages on the private network.
- Every address a host name points to must be public. This is checked again after every redirect.
- The server connects to the exact address it checked, so a second lookup can't return an internal one (DNS rebinding). The site's certificate is still checked against its real name.
- The 10-second limit covers the whole download, including redirects. The size limit counts decompressed bytes, so a small compressed file can't grow into a huge page.
- Proxy settings from the environment are ignored, because a proxy would look up the name itself and skip the check.

**When Gemini fails (D18):**

- Only temporary failures are retried, within 45 seconds for a question and 3 minutes for a saved item. These are per-minute limits, timeouts, overloads and cut-off responses.
- An invalid key or a used-up daily limit is never retried, and the message says what to do.
- Saved items, their full text and the chat history keep working without Gemini.
- A question that fails isn't saved, and stays in the input box.

**Errors.** Every error, from validation to Gemini, uses one format with a code, a readable message and a request ID (API.md).

## Logs

Logs are JSON lines on the backend's terminal. Every line has the `request_id`, which is also in the `X-Request-ID` header and in every error body. Background work also carries the `item_id`. Along with a `request` line for each HTTP request (and `unexpected_error` on 500 crashes), there are three core application events:

- **`ai_call`:** one line for every Gemini attempt, with its purpose, model, duration, tokens and outcome.
- **`question_processed`:** one line per question, with the question that was searched, the chunks found and their scores, the outcome, and how long each step took.
- **`item_processed`:** one line per saved item.

Keys, full prompts and full saved content are never logged by default. Set `LOG_TRACE_PAYLOADS=true` in `.env` when debugging locally to emit full prompt, chat history, retrieved chunk, ingestion, and response trace events (API keys are still never logged).

**Tracing one failed question.** Here, the answer step hit Gemini's per-minute limit three times. This was simulated with the test fakes, but the log lines come from the real app code.

1. The user sees: *"The AI service is busy. Please try again in 3 seconds."* The response is a 503, with `"request_id": "1607fa09"`.
2. Search the logs for that ID. The lines below are shortened:

   ```json
   {"level": "info",    "event": "ai_call", "request_id": "1607fa09", "operation": "embed_question", "attempt": 1, "outcome": "ok"}
   {"level": "warning", "event": "ai_call", "request_id": "1607fa09", "operation": "answer", "attempt": 1, "outcome": "rate_limited", "provider_status": 429, "retry_in_ms": 3212}
   {"level": "warning", "event": "ai_call", "request_id": "1607fa09", "operation": "answer", "attempt": 2, "outcome": "rate_limited", "provider_status": 429, "retry_in_ms": 3688}
   {"level": "error",   "event": "ai_call", "request_id": "1607fa09", "operation": "answer", "attempt": 3, "outcome": "rate_limited", "provider_status": 429, "retry_in_ms": null}
   {"level": "info",    "event": "question_processed", "request_id": "1607fa09", "search_question": "When is standup?", "outcome": "failed", "closest_chunks": [{"id": 1, "score": 1.0}], "chunks_used": 1, "answer_ms": 6922, "failure_code": "provider_rate_limited"}
   {"level": "info",    "event": "request", "request_id": "1607fa09", "method": "POST", "path": "/query", "status": 503, "duration_ms": 6929}
   ```

3. Reading it: search worked and found a matching chunk. The answer call was retried twice, waiting as Gemini suggested, and then gave up within the question's time limit. Nothing was saved to the chat. If the cause were a bad key, there would be one `invalid_key` attempt and no retries.

## Tests

- **Backend:** 288 tests, covering:
  - chunking and text extraction
  - URL cleaning and the SSRF checks, including redirects, IPv6 and DNS rebinding
  - page size and time limits
  - every endpoint's validation and errors
  - background processing and restarts
  - retrieval and the minimum score
  - citation checks
  - follow-up rewriting
  - Gemini's failure table, standard logging and opt-in payload traces
  - live updates
- **Frontend:** 4 tests, for the function that decides which version of an item wins.
- **Fakes, no network.** The tests never call Gemini or the internet: fakes return Google's real response and error types. The evaluation is the only check that calls Gemini.
- **Components.** They have no automated tests. Every state was checked in a real browser with scripts kept outside the project. Those runs found problems that unit tests couldn't, such as Vite holding back a new live-update connection for 15 seconds.

## What breaks at scale

| What | When it hurts | What to do |
|---|---|---|
| Every question reads every embedding from SQLite | Loading takes most of the time: 77 ms at 10,000 chunks, growing in step with the number of chunks | Keep the embeddings in memory first. At hundreds of thousands of chunks, move to pgvector or Qdrant |
| Background work runs inside the server | A restart loses work in progress, and only 2 items are processed at a time | A durable job queue with retries |
| Gemini's free-tier limits | A page with 165,000 characters took 83 seconds to be ready, mostly waiting for the per-minute limit | The paid tier, or batching across items |
| Page extraction runs in a thread of the server process | A 5 MB test page made only of links took about a minute, and once froze the whole server for 19 seconds | Extract in a separate process with a time limit |
| Live updates are kept in the server's memory | They work with one server process only | Share events through something like Redis |
| One open connection per tab | Browsers allow about 6 connections per site over HTTP/1.1, so a seventh tab hangs | Serve over HTTP/2 |
| `GET /items` and `GET /messages` return everything | Large lists slow down the page | Pagination |
| SQLite allows one writer at a time | Many users saving at once | Postgres |

## What would change for production

- **Login and ownership.** There is no login, because the app is local and single-user. Before putting it online:
  - Add login through an existing identity provider.
  - Give every item, chunk and message an owner, and filter every query by it, including the vector search.
  - Add rate limits per user.
- **The paid Gemini tier,** so that content isn't used to improve Google's products. Keep model names in settings, and re-embed everything if the embedding model changes.
- **A real deployment:**
  - Build the frontend and serve it from the same origin as the API, behind a reverse proxy with HTTPS and HTTP/2.
  - Run database migrations instead of `CREATE TABLE IF NOT EXISTS`.
  - Back up the database.
- **The fixes in the table above:** a job queue, extraction in a separate process, and embeddings kept in memory or in a vector database.
- **Monitoring.** Send the same log fields to a monitoring tool. Alert on the failure rate, slow answers, token use and a rising share of unanswered questions.
- **A bigger evaluation,** run on every change to the prompt, chunking or models, with questions that weren't used for tuning.

## Known limitations

- Pages that need JavaScript can't be read. They fail with a clear reason.
- Some clutter can remain in extracted pages, such as a list of recent posts at the end of an article.
- A citation proves that the chunk was retrieved, not that it supports the sentence. The source text is shown so the user can check.
- Text in an answer that looks like a citation, such as `list[0]`, is removed with the invalid citations.
- Every question after the first costs one more Gemini call for the rewrite, 0.6 to 2.0 seconds in our checks, even when it already stands alone.
- Follow-ups that refer back more than 3 questions may be misunderstood.
