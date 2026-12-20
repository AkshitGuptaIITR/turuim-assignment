# AI Knowledge Inbox: Implementation Plan

How we build what [Requirements.md](Requirements.md), [Decisions.md](Decisions.md) and [API.md](API.md) describe. Each phase ends with something that works and a check that proves it. Start a phase only when the previous check passes.

## Build order

| Phase | Result | Type |
|---|---|---|
| 0. Setup | Both apps start, and Gemini behaves as we expect | Foundation |
| 1. Notes to answers | Save a note and get a cited answer through the API | Core |
| 2. URLs | Save a web page and get a cited answer | Core |
| 3. Frontend | Do all of this in the browser, with live status | Core |
| 4. Evaluation | Measured chunk size and minimum score | Standout |
| 5. Extras | Chat history, full text view and follow-ups | Added |
| 6. README and final check | Works from a fresh clone | Required |

**After phase 3, every functional requirement in the brief works.** If time is short, go from there to phase 4, then 6, and skip what remains of phase 5.

## Folder structure

```text
backend/
  app/
    main.py                 Creates the app, startup recovery
    config.py               Limits, model names, tuning values
    errors.py               Error types and the single error format
    logging_setup.py        Structured logs with request IDs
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
  requirements.txt
frontend/
  src/
    api/                    API calls and response types
    hooks/                  useItems, useChat, useLiveUpdates
    components/
    App.tsx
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

- [ ] Create the backend and frontend projects, `.gitignore` and `.env.example`
- [ ] Add configuration, structured logging and the single error format
- [ ] Start up with a clear message if the Gemini key is missing
- [ ] Have the Vite dev server pass API requests to the backend, so no CORS setup is needed
- [ ] Try Gemini with a small throwaway script

**Needs from you:** a Gemini API key in `.env`.

**Check:** both apps start, and the script confirms that:

- embedding several texts in one call returns a separate 768-number vector for each text
- the answer model can return structured JSON
- both models are available on your key's free tier

If any of these fail, adjust the plan before building on them.

## Phase 1: Notes to answers

Covers ING-1, ING-3, ING-7 to ING-9, RAG-1 to RAG-9, API-1 to API-4, NFR-1, NFR-4.

- [ ] Create the tables and storage functions
- [ ] Build recursive chunking, estimating 4 characters per token
- [ ] Build the Gemini module: question and document prefixes, batching, a short retry and timeouts
- [ ] Build `POST /ingest` for notes, with background processing, duplicate handling and retry
- [ ] Mark leftover `processing` items as `failed` on startup
- [ ] Build `GET /items`
- [ ] Build retrieval with a temporary minimum score, which phase 4 will replace
- [ ] Build `POST /query`: prompt, structured answer, citation checks and saving the message
- [ ] Log timings for each step

**Tests:** chunk boundaries, sizes and overlap; ranking and minimum score; invalid citations removed; duplicates and retry; failed items not searchable; error format.

**Check:** with the real API, save three notes, ask about one and get the right citation. Then ask something unrelated and get `answered: false`.

## Phase 2: URLs

Covers ING-2, ING-4 to ING-6, ING-10.

- [ ] Clean up URLs and check that every address they resolve to is public
- [ ] Connect to the exact address that was checked, so it can't change between the check and the request
- [ ] Follow redirects ourselves and check each one
- [ ] Stop downloads that pass the size or time limit
- [ ] Extract text with `trafilatura` and reject pages with almost none
- [ ] Store the original HTML and extracted text, and connect URLs to the existing processing steps

**Tests:** `localhost`, private and link-local addresses, IPv6 forms and redirects to internal addresses are blocked; timeouts, wrong content types, oversized pages and empty pages each give the right error code. All use fake responses.

**Check:** save a real article and get an answer citing it. Save an internal address and see it fail with `blocked_url`.

## Phase 3: Frontend

Covers UI-1 to UI-9.

- [ ] Write the API module and response types
- [ ] Build the note and URL form, with errors next to the input
- [ ] Build the item list with status, failure reason and retry
- [ ] Build the question box, answer and source snippets
- [ ] Add loading, error and empty states, and the note about items still processing
- [ ] Build `GET /events` and connect live updates

The SSE step comes last, so polling can replace it if it takes too long.

**Tests:** the broadcaster sends updates to every open connection and forgets closed ones.

**Check:** in the browser, save a slow page, ask about an older item while it processes, and watch the status change without a refresh. Stop and restart the backend, and confirm the list recovers.

**This is the safe point:** all of the brief's functional requirements work. Only the README is missing.

## Phase 4: Evaluation

Covers EVAL-1 to EVAL-3.

- [ ] Write the sample documents and about 15 questions, including some that can't be answered
- [ ] Compare retrieval at 250, 500 and 1,000 tokens, saving embeddings so repeat runs use fewer calls
- [ ] Use the scores to choose the chunk size and the minimum score
- [ ] Run full answers only with the chosen settings, to save the free-tier limit
- [ ] Time the search over 10,000 made-up chunks, which needs no Gemini calls

**Check:** one command prints the results. Update D3, D4 and D5 with the measured values, even if they don't support our starting choices.

**Be honest about the limits:** 15 questions is a small set, and the minimum score is tuned on the same questions it's tested on. The README should say so.

## Phase 5: Extras

Covers UI-10, UI-11, RAG-10. Build in this order:

- [ ] Show saved chat history, and add clearing it
- [ ] Open an item to read its full text, including from a citation
- [ ] Rewrite follow-up questions using the last 3 question-and-answer pairs

**Tests:** history is never sent in the answer prompt; the first question skips the rewrite; clearing the chat keeps saved items.

**Check:** ask a question, then a follow-up such as "how much does it cost?", and get a correct cited answer. Refresh, and the chat is still there.

## Phase 6: README and final check

- [ ] Write setup steps, architecture, tradeoffs, scale limits, production changes and evaluation results
- [ ] State that the Gemini free tier uses submitted content to improve Google's products
- [ ] Check that no keys or database files are in git
- [ ] Remove unused code and dependencies
- [ ] Clone into a new folder and follow only the README

**Check:** every item in the definition of done in `Requirements.md` passes.

## Main risks

| Risk | What we do |
|---|---|
| Free-tier limits slow down development or the evaluation | Use fakes in tests, save evaluation embeddings, and send chunks in batches |
| The extras use up the time | Keep to the build order and stop at the safe point if needed |
| The minimum score rejects good questions | Set it from measured scores, and keep it low, since the LLM can also decline |
| Estimating tokens from characters is inaccurate for some languages | Chunks stay far below the model's 8,192-token limit, so nothing is cut off |
| Open SSE connections stop the server from shutting down | Set a shutdown time limit on the server |
