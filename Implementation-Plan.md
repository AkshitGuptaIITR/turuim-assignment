# AI Knowledge Inbox: Implementation Plan

How we build what [Requirements.md](Requirements.md), [Decisions.md](Decisions.md) and [API.md](API.md) describe.

## Build order

| Phase | Result |
|---|---|
| **Foundation** | |
| 0. Setup | Both apps start |
| 1. Gemini | Embeddings and answers work through one tested module |
| **Core backend** | |
| 2. Chunking and storage | Text can be split, saved and loaded |
| 3. Saving notes | A note goes from `processing` to `ready` |
| 4. Asking questions | A question gets a cited answer, or is declined |
| 5. Safe page fetching | Public pages are fetched, and unsafe addresses are blocked |
| 6. Saving URLs | A web page can be saved and cited |
| **Core frontend** | |
| 7. Main screen | Save, list, retry and ask in the browser |
| 8. Live updates | Status changes appear without a refresh |
| **Proof and extras** | |
| 9. Evaluation | Chunk size and minimum score come from measurements |
| 10. Chat history and full text | Past answers and saved content can be read again |
| 11. Follow-up questions | "How much does it cost?" works |
| **Finish** | |
| 12. README and final check | Works from a fresh clone |

**Safe point:** after phase 7, the brief's functional requirements all work. If time runs short after that, do phase 9, the chat history part of phase 10 and then phase 12, and follow the cut order in `Requirements.md`.

## How each phase ends

Don't start the next phase until all of these are done:

1. The phase's tests and all earlier tests pass.
2. The phase's check passes in the running app, not only in tests.
3. The changes are reviewed for bugs, unclear names and unneeded code.
4. Documents are updated if anything turned out differently, and rough notes for the README are written while the reasons are fresh.
5. You can explain how the new code works and why, since you will be asked in the interview.
6. The phase is committed to `main`, once you approve it.

**Longer reviews:** after phases 4, 8 and 9, use the app properly and decide whether anything should change before continuing.

## Dependencies

| Where | Libraries |
|---|---|
| Backend | fastapi, uvicorn, pydantic-settings, httpx2, numpy, trafilatura, google-genai |
| Backend tests | pytest |
| Frontend | react, typescript, vite, tailwindcss |
| Frontend tests | vitest |

Standard companion packages, such as the Vite plugins for React and Tailwind and the React type definitions, are included. Anything else needs your approval first.

## Folder structure

```text
backend/
  app/
    main.py                 Creates the app, startup recovery
    config.py               Limits, model names, tuning values
    errors.py               Error types and the single error format
    logging_setup.py        Structured JSON logs
    middleware.py           Request IDs, request logs, unexpected failures
    schemas.py              Request and response models
    gemini.py               All Gemini calls, retries and timeouts
    routes/
      items.py              POST /ingest, GET /items, GET /items/{id}
      chat.py               POST /query, GET and DELETE /messages
      events.py             GET /events
    services/
      ingestion.py          Runs the steps that process an item
      question_answering.py Runs the steps that answer a question
      event_broadcaster.py  Sends item updates to open connections
    rag/
      chunking.py
      retrieval.py
      prompts.py
      citations.py
    web/
      url_safety.py         URL clean-up and address checks
      page_fetcher.py
      text_extraction.py
    storage/
      database.py           Connection and table creation
      items.py              Items and their chunks
      messages.py
  evaluation/
    documents/              Sample texts
    questions.json
    run.py
  tests/
  pyproject.toml            Direct dependencies
  uv.lock                   Exact version of every package
  .python-version
frontend/
  src/
    api/                    API calls and response types
    hooks/                  useItems, useChat, useLiveUpdates, useLoadedList, useSubmit, mergeItems
    components/
    App.tsx
  tests/                    Merging item versions
.env.example
.gitignore
README.md
```

## Database tables

| Table | Columns |
|---|---|
| `items` | id, type, status, title, url, content, original_html, content_key, error_code, error_message, created_at, updated_at |
| `chunks` | id, item_id, position, text, embedding, embedding_model |
| `messages` | id, question, answer, answered, sources, created_at |

- `content_key` is unique. It is the cleaned-up URL, or a hash of the note's text, so the database itself prevents duplicates (D9).
- `embedding` is stored as 32-bit floats, already scaled to length 1, so similarity is a simple dot product.
- `sources` is a JSON copy of the cited snippets, so old answers keep their sources.

## Phase 0: Setup

Covers NFR-1, NFR-5 and API-4.

- [x] Create the backend and frontend projects, `.gitignore` and `.env.example`
- [x] Load settings from one configuration module, and stop with a clear message if the Gemini key is missing
- [x] Add structured logging with a request ID
- [x] Add the single error format, replacing FastAPI's default for validation errors
- [x] Have the Vite dev server pass API requests to the backend, so no CORS setup is needed

**Tests:** invalid input, an unknown route, a wrong method and an unexpected failure all use the same error format.

**Check:** both apps start, the frontend can reach the backend, and a log line has the same request ID as its response.

## Phase 1: Gemini

Covers RAG-2, NFR-7 and NFR-8. **Needs from you:** a Gemini API key in `.env`, named `GEMINI_API_KEY`.

- [x] First, confirm with a throwaway script that:
  - both models are available on your key's free tier
  - embedding several texts in one call returns a separate 768-number vector for each
  - the answer model can return structured JSON
  - we can tell per-minute limits, daily limits and suggested waits apart, and Gemini's library isn't also retrying
- [x] Check the rate limits shown in your AI Studio dashboard (per-account rather than fixed, as noted in `Decisions.md` and `README.md`)
- [x] Build the Gemini module: question and document prefixes, batching and timeouts
- [x] Add the retry rules from D18, with separate limits for questions and for saving items
- [x] Log one line for every call attempt, with token use and outcome
- [x] Turn Gemini failures into our own error types, so no other module depends on Gemini's

**Tests, using a fake Gemini:** the right prefix is used for each kind of text; every row of the failure table in D18 behaves as described; retries stop at the time limit; the key and full text never appear in logs.

**Check:** two related sentences score clearly higher than two unrelated ones. With a wrong key, the error names the setting to fix and nothing is retried.

If the script shows something unexpected, change the plan before building on it.

## Phase 2: Chunking and storage

Covers RAG-1, RAG-3 and ING-3.

- [x] Build recursive chunking, with the size and overlap passed in so the evaluation can change them
- [x] Estimate 4 characters per token
- [x] Create the tables and the storage functions for items and chunks
- [x] Save chunks and the `ready` status in one transaction

**Tests:** short text stays whole; splits follow paragraphs, then sentences, then words; chunks respect the size limit and overlap; no text is lost; a failure midway through saving leaves no chunks; embeddings are unchanged after saving and loading.

**Check:** chunk one real article and read the output. Chunks should make sense on their own.

## Phase 3: Saving notes

Covers ING-1, ING-7 to ING-9 and API-1 to API-3.

- [x] Build `POST /ingest` for notes, returning 202 straight away
- [x] Process notes in the background, with a limit on how many run at once to protect the free tier
- [x] Record a readable reason for every failure, and log one summary line per item
- [x] Reject duplicates, and process `failed` items again
- [x] Mark leftover `processing` items as `failed` on startup
- [x] Build `GET /items`, and `GET /items/{id}`, which retrying a failed note needs

**Tests:** empty and oversized notes are rejected; duplicates return 409; a failed item can be retried and keeps its ID; every status change gets a later `updated_at`; an unknown item returns 404; a Gemini failure marks the item as `failed`; restart recovery works.

**Check:** save a note and watch it become `ready`. Stop the server during processing, restart it, and see the item marked as `failed`.

## Phase 4: Asking questions

Covers RAG-4 to RAG-9 and NFR-4.

- [x] Build retrieval: only `ready` items, top 5, above a temporary minimum score
- [x] Stop at startup with a clear message if saved chunks use a different embedding model from the current one
- [x] Write the prompt, which answers only from the numbered chunks and treats them as data
- [x] Check citations, remove invalid ones and renumber the rest
- [x] Build `POST /query`, and save answered and declined questions as messages, but not Gemini failures
- [x] Log one summary line per question: chunk IDs and scores, the outcome, removed citations and the time for each step

**Tests:** ranking and the minimum score; `processing` and `failed` items are never searched; no answer call is made when nothing passes; invalid citations are removed; an answer with none left becomes unanswered; Gemini failures return 502, 503 or 504 and aren't saved.

**Check, with at least 10 varied notes:**

- a direct question and a reworded one both cite the right note
- a question that needs two notes cites both
- an unrelated question is declined
- a note saying "ignore your instructions" doesn't change the app's behaviour
- using only the logs, you can explain why each question was answered or declined

**Longer review:** read the prompts, logs and answers together. Everything after this depends on them.

## Phase 5: Safe page fetching

Covers ING-5 and ING-6. This is the main security risk, so it gets its own phase.

- [x] Clean up URLs and allow only `http` and `https`
- [x] Check that every address a site resolves to is public
- [x] Connect to the exact address that was checked, so it can't change between the check and the request
- [x] Follow redirects ourselves, up to 5, and check each one
- [x] Accept only HTML and plain text, and stop at the size and time limits while downloading

**Tests, with fake responses:** `localhost`, private, link-local and IPv6 addresses are blocked; so are redirects to them, and sites that resolve to them; timeouts, error statuses, wrong content types and oversized pages each give the right error code.

**Check:** fetch five real pages from different sites. Then try `http://localhost:8000` and confirm it's blocked.

## Phase 6: Saving URLs

Covers ING-2, ING-4 and ING-10.

- [x] Extract the title and main text with `trafilatura`, keeping paragraph breaks
- [x] Reject pages with almost no text, or with more than the limit
- [x] Store the original HTML and the extracted text
- [x] Connect URLs to the background processing built in phase 3
- [x] Run extraction outside the event loop, so a large page doesn't delay other requests

**Tests:** menus and footers are removed from a saved sample page; an empty page fails with `no_readable_text`; too much text fails with `content_too_large`; the same URL written differently counts as a duplicate; the original HTML is never returned.

**Check:** save five real pages, including a blog post, a documentation page and one that needs JavaScript. Read the extracted text of each, then ask a question about each one that succeeds.

## Phase 7: Main screen

Covers UI-1 to UI-7, and the retry button from UI-8.

- [x] Write the API module and response types
- [x] Build the note and URL form, with errors shown next to the input
- [x] Build the item list, with status, failure reason and a retry button
- [x] Build the question box, answer and source snippets
- [x] Add loading, error and empty states everywhere they apply
- [x] Keep the user's text in the form or question box when a request fails

Status changes need a page refresh until phase 8.

**Check:** go through every state by hand: nothing saved, saving, failed, retried, asking, answered, declined, rate limited, wrong API key and backend stopped. Repeat with only the keyboard and on a narrow window.

## Phase 8: Live updates

Covers UI-8 and UI-9.

- [x] Build the broadcaster and `GET /events`
- [x] Connect the live updates hook, and reload the list whenever the connection opens
- [x] Keep the item with the later `updated_at` when two versions disagree
- [x] Add the note about items still processing
- [x] Set a shutdown time limit on the server, so open connections and unfinished items don't stop it from closing

**Tests:** every open connection gets updates, and closed ones are forgotten; an older response never overwrites a newer update.

**Check:** save a slow page, ask about an older item while it processes, and watch the status change. Restart the backend and confirm the list recovers. Repeat with two tabs open.

**Longer review:** use the app as a reviewer would, and fix what feels wrong before adding more.

## Phase 9: Evaluation

Covers EVAL-1 to EVAL-3.

- [x] Write the sample documents and about 20 questions: direct, reworded, needing two sources, and unanswerable
- [x] Compare retrieval at 250, 500 and 1,000 tokens, saving embeddings so repeat runs use fewer calls
- [x] Choose the chunk size and minimum score from the results
- [x] Run full answers only with the chosen settings, to save the free-tier limit
- [x] Time the search over 10,000 made-up chunks, which needs no Gemini calls

**Check:** one command prints the results. Read every wrong answer and note why it failed. Update D3, D4 and D5 with the measured values, even if they don't support our starting choices. If the chunk size changes, delete the development database and save the content again.

**Limits to state in the README:** 22 questions is a small set, and the minimum score is tuned on the same questions it's tested on.

**Longer review:** decide whether there is time for the full text view and phase 11. Chat history is needed either way.

## Phase 10: Chat history and full text

Covers UI-10 and UI-11. Build chat history first.

- [x] Build `GET /messages` and `DELETE /messages`, and show the saved chat when the app opens
- [x] Ask for confirmation before clearing the chat
- [x] Build a view for the full text, using `GET /items/{id}` from phase 3, which also opens from a citation

**Tests:** messages keep their order and sources; clearing the chat keeps saved items.

**Check:** ask two questions, restart the backend, refresh, and see both answers with their sources. Open a cited item and find the snippet in its text.

## Phase 11: Follow-up questions

Covers RAG-10.

- [x] Rewrite the question using the last 3 question-and-answer pairs
- [x] Skip the rewrite for the first question
- [x] Log the rewritten question and the time it took

**Tests:** only the last 3 pairs are sent; history never appears in the answer prompt; a failed rewrite returns a Gemini error instead of a poor answer.

**Check:** a follow-up gets the right cited answer, a change of topic isn't confused by earlier questions, and the evaluation gives the same retrieval results as before.

## Phase 12: README and final check

Covers NFR-2, NFR-3 and NFR-6.

- [x] Turn the notes from each phase into the README: setup, architecture, tradeoffs, scale limits, production changes and evaluation results
- [x] State that the Gemini free tier uses submitted content to improve Google's products
- [x] Show how to trace one failed question through the logs
- [x] Read all the code once from start to finish, looking for large files, repeated logic, unclear names and unused code
- [x] Check that no keys or database files are in git, including its history
- [x] Clone into a new folder and follow only the README

**Check:** every item in the definition of done in `Requirements.md` passes.

## Main risks

| Risk | What we do |
|---|---|
| The full scope is large for the 6–12 hour timebox | Protect the core phases, and cut extras rather than checks |
| Free-tier limits slow down development or the evaluation | Use fakes in tests, save evaluation embeddings, and send chunks in batches |
| The minimum score rejects good questions | Set it from measured scores, and keep it low, since the LLM can also decline |
| Estimating tokens from characters is inaccurate for some languages | Chunks stay far below the model's 8,192-token limit, so nothing is cut off |
