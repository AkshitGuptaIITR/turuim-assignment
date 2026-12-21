# AI Knowledge Inbox: Decisions

Records what we chose, why, and what we gave up. Requirement IDs such as ING-4 refer to [Requirements.md](Requirements.md), and D1–D10 match the numbering there.

## Summary

| # | Decision | Status | Choice |
|---|---|---|---|
| D1 | Backend | **Decided** | FastAPI |
| D2 | LLM and embedding provider | **Decided** | Gemini for both |
| D3 | Storage and vector search | **Decided** | SQLite + NumPy |
| D4 | Chunking | **Decided** | Recursive |
| D5 | Retrieval | **Decided** | Top 5 chunks above a minimum relevance score |
| D6 | Ingestion timing | **Decided** | Background processing, with live status over SSE |
| D7 | Citations | **Decided** | LLM cites numbered chunks, server checks them |
| D8 | API contract | **Decided** | Seven endpoints, defined in [API.md](API.md) |
| D9 | Duplicates | **Decided** | Reject with a 409, but retry failed items |
| D10 | Frontend state | **Decided** | Plain React hooks |
| D11 | Frontend framework | **Decided** | React |
| D12 | Frontend tooling | **Decided** | TypeScript, Tailwind and Vite |
| D13 | RAG pipeline | **Decided** | Our own code, no LangChain chain |
| D14 | Chat history | **Decided** | One saved conversation, with follow-up questions |
| D15 | Viewing saved content | **Decided** | Open any item to read its full text |
| D16 | Stored URL content | **Decided** | Original HTML and extracted text |
| D17 | URL text extraction | **Decided** | trafilatura, with checks before and after |
| D18 | AI failures and observability | **Decided** | Limited retries, clear errors, and a log line for every AI call |

## Decided

### D1. Backend: FastAPI

**Choice:** One FastAPI app handles the API, ingestion, retrieval and LLM calls.

**Alternatives considered**

- **Node + Express:** would share a language with the frontend, and is equally allowed by the brief.
- **Python ingestion service with a Node API:** rejected, because two backends to run, connect and debug is too much for an API this small.

**Why**

- Python has strong libraries for extracting the main text from a web page, which affects retrieval quality (ING-4).
- Request validation is built in through Pydantic (API-1).
- It generates interactive API docs at `/docs`, so a reviewer can try the endpoints directly.
- Vector maths and the evaluation script are simple to write in Python.

**Tradeoff:** The frontend and backend use different languages, so API types can't be shared directly. With an API this small, the cost is low.

### D2. LLM and embedding provider: Gemini

**Choice:** Gemini creates the embeddings and writes the answers.

| Use | Model | Notes |
|---|---|---|
| Embeddings | `gemini-embedding-2` | 768 dimensions, one of Google's recommended sizes and a quarter of the default 3,072 |
| Answers | `gemini-3.5-flash-lite` | Fast and reliable on the free tier (see below) |

**Alternatives considered**

- **OpenAI:** would work equally well, but we have no API key.
- **`gemini-3.8-flash` for answers:** our first choice, and a stronger model. On 2026-12-21 the free tier allowed only 20 requests a day. With the same short prompt, all 6 calls in our last test took over 30 seconds or were refused as overloaded, while `gemini-3.5-flash-lite` answered all 6 in 0.9 to 4.2 seconds.
- **Local embeddings with a hosted LLM:** saved content wouldn't be sent out for embedding, but reviewers would have to download a model, and retrieved chunks would still go to the LLM.

**Why:** One API key covers both uses, and both models have a free tier, so a reviewer can run the app without paying.

**Tradeoffs**

- **Privacy:** Google uses free-tier content to improve its products. This is acceptable for a demo, but the README must say so. Production would use the paid tier, which doesn't do this.
- **Smaller answer model:** answers to harder questions may be weaker than with `gemini-3.8-flash`. In the evaluation it answered all 16 answerable questions correctly, so this hasn't mattered so far. With billing turned on, switching back only means changing `ANSWER_MODEL`.
- **Rate limits:** Google doesn't publish free-tier limits for these models. We retry within a fixed time when rate limited, then return a clear error (D18).

**Implementation notes**

- Model names and the API key come from environment variables (NFR-5), and all Gemini calls sit in one module.
- `gemini-embedding-2` expects a different text prefix for questions and for documents. It doesn't support the older `task_type` setting.
- Each text must be sent as its own `Content`. A plain list of strings returns one combined vector, with no error.
- The embedding model name is stored with each chunk. Vectors from different models can't be compared, so changing the model means re-embedding everything.

Checked on 2026-12-20 against Google's [embeddings](https://aistudio.google.com/docs/embeddings), [pricing](https://aistudio.google.com/docs/pricing), [rate limits](https://aistudio.google.com/docs/rate-limits) and [deprecations](https://aistudio.google.com/docs/deprecations) pages.

### D3. Storage and vector search: SQLite + NumPy

**Choice:** SQLite stores items, chunks and embeddings in one file. To answer a question, NumPy compares its embedding with every stored chunk and returns the closest matches.

**Alternatives considered**

- **In-memory only:** simplest, but saved items would be lost on restart.
- **Chroma:** can run inside the app, but we would still want SQLite for items, leaving two stores to keep in sync.
- **`sqlite-vec`:** adds vector search inside SQLite, but is an extra dependency we don't need at this size.
- **pgvector or Qdrant:** built for larger workloads, and would normally mean running a separate database server.

**Why**

- The brief explicitly allows SQLite for vector storage.
- Data survives a restart, and a reviewer has no database to install.
- An item and its chunks can be saved in one transaction, so a failed ingest leaves no searchable content behind (ING-7).
- Checking every chunk finds the exact closest matches, whereas many vector databases use approximate search by default.

**Tradeoff:** Search time and memory use grow in step with the number of chunks. SQLite also allows only one writer at a time, which is fine for a single user.

**When to change it:** When there are hundreds of thousands of chunks, or many people searching at once. The likely next step is pgvector if the app uses Postgres, or Qdrant for larger workloads. Search code stays in its own module to keep that change contained.

**Measured on 2026-12-21** with 10,000 chunks, on the development laptop: loading the embeddings from SQLite took 77 ms, and finding the closest chunks took 3 ms (medians of 30 searches). Loading takes nearly all of the time, so keeping the embeddings in memory would be the first improvement, long before a vector database is needed.

### D4. Chunking: recursive

**Choice:** Split text at paragraphs first. If a paragraph is too long, split it at sentences, then at words as a last resort. Small neighbouring pieces are combined up to the size limit.

- **Short notes** that fit within the limit stay whole as one chunk.
- **Size:** about 500 tokens, with about 50 tokens of overlap. Confirmed by the evaluation (see below).
- **Page title:** included when embedding each chunk, so a chunk from the middle of an article still carries its topic.

**Alternatives considered**

- **No chunking:** fine for short notes, but a long page mixes too many topics for precise search.
- **Fixed size:** simplest, but cuts through sentences and ideas.
- **Sentence-based:** keeps sentences whole, but ignores paragraphs.
- **Structure-based (headings):** good for well-formatted articles, but notes and many pages have no clean headings.
- **Semantic:** follows topic changes, but needs extra embedding calls and is harder to debug.
- **Parent-child:** searches small chunks and sends the larger section to the LLM. More storage and retrieval logic than we need now.
- **LLM-based:** potentially the best quality, but the slowest and most expensive.

**Why:** One set of rules handles both short notes and long pages. It keeps related text together without extra API calls.

**Tradeoff:** Chunk sizes vary, and an idea that spans several paragraphs can still be split. Overlap reduces this but stores some text twice.

**Measured on 2026-12-21** with 15 documents and 16 answerable questions (EVAL-1, EVAL-3):

| Chunk size | Right chunk first | Everything needed in the top 3 | Everything needed in the top 5 | Characters sent to the LLM |
|---|---|---|---|---|
| 250 tokens | 13 of 16 | 15 of 16 | 16 of 16 | 3,722 |
| **500 tokens** | 14 of 16 | 15 of 16 | 16 of 16 | 6,398 |
| 1,000 tokens | 14 of 16 | 16 of 16 | 16 of 16 | 11,401 |

All three sizes work, and a difference of one question is too small to mean much. We keep 500 as the middle: it gives the LLM more context than 250, and sends 44% less text than 1,000.

**When to change it:** If the right chunk is found but lacks enough context to answer, try parent-child next.

### D5. Retrieval: top 5 chunks above a minimum score

**Choice:** Rank every chunk by cosine similarity to the question, drop any below a minimum score, and send at most 5 to the LLM.

If no chunk passes, skip the LLM call and say the saved content doesn't cover the question (RAG-7).

**Alternatives considered**

- **Always send the top 5:** simpler, but passes irrelevant text to the LLM when nothing matches.
- **Send every chunk above the score:** the prompt size becomes unpredictable.
- **Keyword and vector search combined:** better for exact names and codes, but more to build and tune.
- **Reranking:** a second model reorders the results. Often more accurate, but adds a call and a delay to each question.

**Why:** Five chunks of about 500 tokens keep the prompt small, at roughly 2,500 tokens of context. The minimum score filters out weak matches.

**Tradeoff:** A minimum score that is too high rejects good questions, and one that is too low lets noise through. The right value also depends on the embedding model, so it must be set again if the model changes.

**Measured on 2026-12-21** with 16 answerable and 6 unanswerable questions (EVAL-2):

| Minimum score | Answerable questions that keep everything needed | Unanswerable questions stopped |
|---|---|---|
| 0.55 | 16 of 16 | 1 of 6 |
| **0.58** | 16 of 16 | 1 of 6 |
| 0.60 | 16 of 16 | 2 of 6 |
| 0.62 | 14 of 16 | 3 of 6 |
| 0.70 | 10 of 16 | 5 of 6 |

- **Minimum score: 0.58.** The weakest chunk that an answer needed scored 0.605, so 0.60 would leave almost no margin. Rejecting a good question is worse than an extra LLM call, because the LLM can still decline.
- **No score separates the two groups.** The best match for one unanswerable question scored 0.754, higher than most correct ones, because its topic is saved but the detail isn't. The minimum score only removes clear mismatches, and the LLM makes the final decision.
- **Limit: 5 chunks.** One question needed the fourth chunk, so 3 would be too few.

**When to change it:** If questions about exact names or codes miss the right chunk, add keyword search first.

### D6. Ingestion timing: background processing with live status

**Choice:**

1. `POST /ingest` validates the input, saves the item as `processing` and returns 202 straight away.
2. A FastAPI background task fetches the page, splits it into chunks, creates the embeddings and saves them.
3. The item becomes `ready`, or `failed` with a reason the user can read.
4. The server announces the change over SSE (Server-Sent Events) at `GET /events`, and the UI updates the item.

Questions search only `ready` items, so the user can keep browsing and asking while new content is processed.

**Rules that keep it reliable**

- **The database holds the real status.** SSE only announces changes, and failure reasons are saved with the item.
- **Missed events:** the UI reloads `GET /items` whenever the connection opens or reconnects.
- **Server restarts:** on startup, any item still `processing` is marked `failed`, so nothing stays stuck.
- **No half-saved content:** an item's chunks and its `ready` status are saved in one transaction.
- **Immediate and later errors:** an empty note or malformed URL is rejected at once, and no item is created. Problems found while fetching, including blocked internal addresses, mark the item as `failed`.
- **Incomplete answers:** while items are processing, the UI says they aren't included in answers yet.

**Alternatives considered**

- **The request waits until the item is ready:** simplest, but the user waits on slow pages and failures aren't kept.
- **Polling `GET /items`:** less code and would work, but updates arrive late and most requests return nothing new. This is the fallback if time runs short.
- **WebSockets:** two-way, which we don't need.
- **Celery or Redis queue:** survives restarts, but is too much infrastructure for this app.

**Tradeoff:** A restart loses work in progress, and the user has to retry it. Events are sent from memory, so this works with only one server process.

**When to change it:** In production, use a durable job queue with automatic retries. With several server processes, share events through something like Redis.

### D7. Citations: numbered chunks, checked by the server

**Choice:**

1. The server numbers the retrieved chunks in the prompt.
2. The LLM returns its answer with the numbers it used, or says the chunks don't contain the answer.
3. The server removes any number that doesn't match a retrieved chunk (RAG-8).
4. The response includes the source item and snippet for each remaining citation.

If no valid citation remains, the question is treated as unanswered rather than showing an answer without a source.

**Alternatives considered**

- **List all retrieved chunks as sources:** simplest, but shows sources the answer didn't use.
- **Ask the LLM to write out URLs or quotes:** it can invent or alter them.

**Why:** The LLM only picks from numbers we gave it, and the snippets come from our database, so it can't invent a source.

**Tradeoff:** This proves that a cited chunk exists, not that it supports the claim. Showing the snippets lets the user check for themselves.

**When to change it:** If wrong citations turn out to be common, add a check that each cited chunk supports the answer.

### D8. API contract

**Choice:** The full contract is in [API.md](API.md). The main choices are:

- **One `POST /ingest` body** with a `type` of note or URL, which decides the other required field.
- **One error format** for every endpoint, with a stable code, a readable message and a request ID.
- **An unanswered question is a 200** with `answered: false`, because the app worked correctly.
- **Gemini rate limits return 503, not 429,** because the user didn't send too many requests.
- **`DELETE /messages`** clears the chat, so the user can start fresh in the single conversation (D14).

**Alternatives considered**

- **Separate endpoints for notes and URLs:** the brief asks for one `POST /ingest`.
- **FastAPI's default error format:** differs between validation errors and other errors.

**Tradeoff:** There is no pagination, so `GET /items` and `GET /messages` grow with the saved data. This is fine for one user.

**When to change it:** Add pagination when there are too many items or messages to load at once.

### D9. Duplicates: reject, but retry failed items

**Choice:** Submitting something already saved depends on the existing item's status:

| Existing item | Result |
|---|---|
| `ready` or `processing` | Rejected with a 409 that identifies the existing item |
| `failed` | The same item is processed again |

The rule covers both URLs and identical notes, so retrying works the same way for each.

**Alternatives considered**

- **Allow duplicates:** copies of the same text would fill the top 5 results and push out other sources.
- **Replace the old version:** useful for pages that change, but old citations would point to text that no longer exists.

**Why:** It protects retrieval quality, and the UI's retry button needs no endpoint of its own. It sends the same content to `POST /ingest`, loading a note's full text from `GET /items/{id}` (D15) first.

**Tradeoff:** A page that has changed since it was saved can't be refreshed.

**When to change it:** If users need current versions of pages, add a refresh action.

### D10. Frontend state: plain React hooks

**Choice:** Three feature hooks, each with one job:

- **Items:** load the list, add an item and retry a failed one.
- **Chat:** load the history and ask questions.
- **Live updates:** hold the SSE connection and pass changes to the items hook.

Two small shared hooks handle common mechanics: `useLoadedList` manages fetching and merging list updates for both items and chat, and `useSubmit` runs one action at a time and tracks whether it's running or why it failed (used by the save form, question box, retry button and clear-chat button).

API calls sit in a separate module, so components and hooks don't build requests themselves.

**Alternatives considered**

- **TanStack Query:** handles caching and refetching well, but SSE already keeps the list current, and there is little else to cache.
- **Redux or Zustand:** useful when many distant components share state, which isn't the case on one screen.

**Why:** The brief asks for hooks and reasonable state management (UI-5). The app has one screen and two main pieces of data: items and messages.

**Tradeoff:** We handle loading, error and out-of-order updates ourselves. For example, an older response must not overwrite a newer SSE update.

**When to change it:** If the app gains more screens that share or refetch the same data, add TanStack Query.

### D11. Frontend framework: React

**Choice:** React with hooks.

**Why:** The brief requires it (UI-5), so no alternatives were considered.

### D12. Frontend tooling: TypeScript, Tailwind and Vite

**Choice:** TypeScript for the code, Tailwind for styling, and Vite to run and build the app.

**Alternatives considered**

- **JavaScript:** less setup, but mistakes in API response handling only show up when the app runs.
- **Plain CSS:** no dependency, but more files and naming to manage.
- **shadcn:** polished components, but more than this UI needs, since clarity matters more than looks (UI-6).
- **Next.js:** adds server features we don't need, because FastAPI is the backend.

**Why:** Types document the API responses and catch mismatches early. Tailwind keeps styling quick and next to the markup.

**Tradeoff:** The TypeScript types for API responses are written by hand, so they must be updated whenever the backend changes.

**When to change it:** If the API grows, generate the types from FastAPI's OpenAPI schema.

### D13. RAG pipeline: our own code, no LangChain chain

**Choice:** Write the steps directly: embed the question, find the closest chunks, build the prompt, call the LLM, and check the citations.

**Alternatives considered**

- **LangChain's `RetrievalQA` chain:** deprecated, and moved to the separate `langchain-classic` package in LangChain 1.0.
- **Current LangChain:** focused on agents, which this app doesn't need.

**Why**

- The flow is only five steps, so a framework saves little.
- Each step can be logged, timed and tested separately (NFR-4, NFR-6).
- We control how unanswerable questions and citations are handled (RAG-7, RAG-8).
- SQLite + NumPy (D3) would need a custom LangChain retriever anyway.

**Tradeoff:** We write and maintain the prompt, retries and provider calls ourselves, and don't get LangChain's ready-made integrations.

**When to change it:** If the app needs many providers or data sources, or multi-step agents.

### D14. Chat history: one saved conversation with follow-ups

**Choice:** Questions and answers are saved in SQLite with their citations, and `GET /messages` loads them when the app opens. There is one continuous conversation.

A follow-up such as "how much does it cost?" makes no sense to vector search on its own. When there is earlier conversation:

1. The LLM gets the new question and the last 3 question-and-answer pairs, and rewrites the question so it stands alone.
2. The rewritten question is used to search the saved content.
3. A second LLM call gets only the rewritten question and the retrieved chunks, and writes the answer.

The first question in a conversation skips the rewrite.

History is kept out of the answer step so that every answer comes from saved content. Otherwise, the LLM could repeat an earlier mistake as if it were a fact.

**Alternatives considered**

- **No history:** all the brief asks for, but answers disappear on refresh.
- **Show history without follow-ups:** simpler, but a chat that forgets the last message feels broken.
- **Multiple conversations:** needs conversation management in the UI and API, for little benefit here.
- **Send the whole chat to the LLM:** the prompt grows with every message, and earlier answers could be treated as facts.
- **Summarise older chat into memory bullet points:** keeps long chats small, but needs extra LLM calls, can drop details such as names or prices, and carries any mistake into later questions.

**Tradeoff:** Each follow-up needs one extra LLM call, which adds delay and uses the free-tier limit. A poor rewrite can also retrieve the wrong chunks, so the rewritten question is logged. Follow-ups that refer back more than 3 questions may be misunderstood, and requests about the chat itself, such as "make that shorter", won't work well.

**When to change it:** If users often refer back to much older messages, keep the last 3 pairs word for word and summarise older ones into memory bullet points. Use the bullets only to rewrite questions, never as a source for answers.

**Build order:** Save and show history first, then add follow-ups.

### D15. Viewing saved content

**Choice:** The list shows each item's title or URL, type, date, status and a short preview. Opening an item loads its full saved text from `GET /items/{id}`.

**Why:** Users can check what was actually extracted from a page, and read the source behind a citation. Keeping full text out of `GET /items` keeps the list small.

**Alternative considered:** Returning full text in `GET /items` needs no extra endpoint, but each list load would send every saved page.

**Tradeoff:** One more endpoint and view to build.

### D16. Stored URL content: original HTML and extracted text

**Choice:** The server fetches a page once and stores two versions with the item in SQLite:

- **Original page**, exactly as fetched. This is the raw content the brief asks for (ING-3).
- **Extracted text**, without menus, ads or footers. This is used for chunking and for reading the item in the app.

The original HTML stays on the server and is never returned by the API. For a note, the text the user typed is already the raw content.

**Alternatives considered**

- **Extracted text only:** smaller, but anything the extraction missed is lost unless the page is fetched again.
- **URL only, fetched when needed:** slow, and fails if the page changes or goes offline.

**Why:** Answers keep working if the page changes or disappears. Text extraction or chunking can be improved later without fetching every page again. Keeping the HTML on the server also avoids displaying untrusted HTML in the browser.

**Tradeoff:** The database grows by up to 5 MB per page, and the saved copy can go out of date.

**When to change it:** At scale, move the original pages to file or object storage and keep only a reference in the database.

### D17. URL text extraction: trafilatura

**Choice:** Use the `trafilatura` library to keep a page's main content and drop menus, ads, sidebars, footers, scripts and comments. It runs as one step in a short pipeline:

1. **Before fetching:** allow only `http` and `https`, and block internal or private addresses, including after redirects (ING-6).
2. **On the response:** accept only HTML or plain text, within the size and time limits in [API.md](API.md) (ING-5).
3. **Extraction:** `trafilatura` finds the main content in HTML pages (ING-4). Plain text skips this step.
4. **Cleanup:** remove extra spaces and repeated blocks, but keep paragraph breaks, because chunking splits on them first (D4).
5. **Final check:** if almost no text is left, the item fails with `no_readable_text`. If there is more than the limit, it fails with `content_too_large`, because cutting the text would make answers incomplete without the user knowing.

**Alternatives considered**

- **BeautifulSoup:** good for reading HTML, but we would have to write our own rules for what counts as a menu or ad, and every site is different.
- **An LLM:** handles messy pages well, but is slower, uses the free-tier limit and could change the wording.

**Why:** Clutter in the text leads to poor chunks and weak search results. `trafilatura` is built for this job and works across many page layouts without rules for each site.

**Tradeoffs**

- No extractor is perfect, so some pages will lose useful text or keep some clutter. The original HTML is stored (D16), so extraction can be improved and run again.
- Pages that need JavaScript to load usually have too little text and fail at step 5.
- Extraction removes clutter, not malicious instructions. The LLM prompt must still treat saved content only as data (RAG-9).

**When to change it:** If many useful pages need JavaScript, load them in a headless browser before extraction.

### D18. AI failures and observability

**Choice:** Retry only failures that are likely to be temporary, within a fixed time. Then fail with a message that says what to do next. Log every Gemini call, including the ones that succeed.

#### How the app behaves

| What goes wrong | Retry? | What the user is told | Code |
|---|---|---|---|
| Per-minute rate limit | Yes, using Gemini's suggested wait if it gives one | The AI service is busy, and when to try again | `provider_rate_limited` |
| Daily limit used up | No, waiting won't help | The daily AI limit is used up, and saved items can still be read | `provider_rate_limited` |
| Timeout | Yes | The AI service took too long, try again | `provider_timeout` |
| Gemini is down or overloaded | Yes | The AI service is unavailable, try again | `provider_error` |
| Invalid key or unknown model | No | Which setting to check | `provider_error` |
| Response is cut off or isn't valid JSON | Once | The AI service gave an unusable answer, try again | `provider_error` |
| Gemini's safety filter blocks the request | No | The AI service wouldn't process this content | `provider_error` |
| Gemini rejects the request for any other reason | No | The AI service couldn't process this request | `provider_error` |

**How long we retry.** These are starting values:

| | Question | Saving an item |
|---|---|---|
| Retries after the first attempt | 2 | 4 |
| Time limit for each attempt | 15 seconds | 30 seconds |
| Total time allowed | 45 seconds | 3 minutes |
| Why | Someone is waiting | It runs in the background, so it can be more patient |

Waits get longer after each attempt and include a small random delay, so that several items don't all retry together. If the suggested wait doesn't fit in the time left, we stop straight away. The limit for each attempt stops one stuck call from using all the time. In phase 1, embedding calls took about half a second and answers up to 4.4 seconds.

**What keeps working when Gemini doesn't:** the saved items, their full text and the chat history, because none of them need Gemini. The user's question stays in the input box, and failed items keep their reason and a retry button.

#### What we log

**One line for every Gemini call attempt:**

```json
{
  "level": "warning",
  "event": "ai_call",
  "request_id": "b7f3c1d2",
  "operation": "answer",
  "model": "gemini-3.5-flash-lite",
  "attempt": 1,
  "duration_ms": 840,
  "outcome": "rate_limited",
  "provider_status": 429,
  "retry_in_ms": 2000,
  "input_tokens": null,
  "output_tokens": null,
  "finish_reason": null
}
```

`operation` is `embed_document`, `embed_question`, `rewrite` or `answer`. Background work also logs the `item_id`. Thinking counts as output tokens, and embedding calls have no token counts because Gemini doesn't report them.

**One summary line for every question.** Some AI failures raise no error, so this line records what is needed to spot them: the rewritten question, the IDs and scores of the retrieved chunks, whether it was answered, the reason if not, how many invalid citations were removed, and the time taken by each step.

**One summary line for every saved item:** final status, failure code, number of chunks and the time taken by each step.

| Level | Used for |
|---|---|
| `info` | Successful calls, `item_processed` and `question_processed` summaries (including failed outcomes), and HTTP `request` logs |
| `warning` | Retried `ai_call` attempts and `question_processed` summaries with removed citations |
| `error` | Final `ai_call` failures (including an invalid key or unknown model) and `unexpected_error` crashes |

Never logged by default: API keys, full prompts or full saved content. Chunk IDs are enough to look up the text. For local debugging, setting `LOG_TRACE_PAYLOADS=true` enables opt-in payload trace logs (`ai_prompt`, `ai_response`, `chat_memory`, `vector_retrieval`, `answer_checked`, `page_fetched`, `page_extracted`, `ingestion_chunks`) while still never logging API keys.

**Alternatives considered**

- **Retry everything:** wastes the free-tier limit on failures that can't succeed, such as an invalid key.
- **Switch to another model on failure:** keeps answers coming, but their quality would be untested by our evaluation. It can't work for embeddings, since vectors from different models can't be compared.
- **An observability platform such as Langfuse or OpenTelemetry:** useful in production, but extra setup for a reviewer. Structured logs hold the same basic facts.

**Tradeoffs**

- A question can take up to 45 seconds before it fails.
- If one batch of an item's chunks fails for good, the whole item fails, and a retry embeds all of it again. This keeps half-saved items out of search.
- Finding patterns means searching the logs, because there is no dashboard or alerting.

**When to change it:** In production, send the same data to a monitoring tool. Alert on failure rate, slow answers, token use and a rising share of unanswered questions.

**Checked in phase 1:** a real daily limit error names its limit (`quotaId`) with `PerDay` in it and gives a wait in seconds. We didn't see a per-minute limit error, so any other rate limit is treated as temporary. Google's Python library doesn't retry unless it's asked to.

## Open

None.
