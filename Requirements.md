# AI Knowledge Inbox: Requirements

A single-user web app to save notes and URLs, then ask questions and get answers based only on the saved content, with cited sources.

**Timebox:** 6–12 hours of work, within 2–3 calendar days.

Each requirement is tagged by origin:

- **[Brief]**: stated in the assignment
- **[Added]**: not stated; our addition, because the app would be incomplete or unsafe without it

## 1. Functional requirements

### Ingestion

| ID | Requirement | Origin |
|---|---|---|
| ING-1 | User can save a plain text note | Brief |
| ING-2 | User can save a URL, and the server fetches the page content | Brief |
| ING-3 | Raw content is stored with a timestamp and source type (note or URL) | Brief |
| ING-4 | Readable text is extracted from the HTML before chunking | Added |
| ING-5 | A URL that times out, returns an error, isn't a supported content type, is too large or has no usable text fails with a specific message | Added |
| ING-6 | URLs that resolve to internal or private addresses are rejected, including after redirects (SSRF) | Added |
| ING-7 | A failed item stays in the list with its reason and can be retried, but none of its content is searchable | Added |
| ING-8 | Saving returns immediately, and the item is processed in the background with a status: processing, ready or failed | Added |
| ING-9 | Content that is already saved or being processed is not saved twice | Added |
| ING-10 | For a URL, both the original page as fetched and the extracted text are stored | Added |

### Retrieval and answering

| ID | Requirement | Origin |
|---|---|---|
| RAG-1 | Content is split using a deliberate, explainable chunking strategy | Brief |
| RAG-2 | An embedding is generated for each chunk | Brief |
| RAG-3 | Embeddings are kept in a lightweight vector store | Brief |
| RAG-4 | A question retrieves the most relevant chunks | Brief |
| RAG-5 | The retrieved chunks and the question are sent to an LLM | Brief |
| RAG-6 | The answer is returned with cited sources | Brief |
| RAG-7 | If the saved content doesn't contain the answer, the app says so instead of guessing | Added |
| RAG-8 | Every citation maps to a chunk that was actually retrieved | Added |
| RAG-9 | Saved content is treated as data, so instructions inside a page are not followed | Added |
| RAG-10 | Follow-up questions are understood using recent messages, but answers come only from saved content | Added |

### Frontend

| ID | Requirement | Origin |
|---|---|---|
| UI-1 | Form to add a note or URL | Brief |
| UI-2 | List of saved items | Brief |
| UI-3 | Interface to ask a question | Brief |
| UI-4 | Answer shown with its source snippets | Brief |
| UI-5 | React with hooks and reasonable state management | Brief |
| UI-6 | Clarity takes priority over visual polish | Brief |
| UI-7 | Loading, error and empty states for saving, listing and asking | Added |
| UI-8 | Item status updates live, and failures show their reason and a retry button | Added |
| UI-9 | The user can browse items and ask questions while other items are processing | Added |
| UI-10 | Chat history is saved and shown again after a refresh | Added |
| UI-11 | The user can open a saved item to read its full text | Added |

## 2. API

The brief requires the first three endpoints. The others support features we added. Exact request and response shapes are in [API.md](API.md).

| Endpoint | Purpose | Expected failures | Origin |
|---|---|---|---|
| `POST /ingest` | Save a note or URL | Invalid input, duplicate | Brief |
| `GET /items` | List saved items with their status | Storage failure | Brief |
| `POST /query` | Ask a question | Invalid input, embedding or LLM provider failure | Brief |
| `GET /items/{id}` | Read an item's full text | Item not found | Added |
| `GET /messages` | Load chat history | Storage failure | Added |
| `DELETE /messages` | Clear chat history | Storage failure | Added |
| `GET /events` | Receive live status updates (SSE) | Dropped connection | Added |

Page fetch and embedding failures during ingestion happen after the response, so they appear on the item instead.

| ID | Requirement | Origin |
|---|---|---|
| API-1 | Inputs are validated on the server | Brief |
| API-2 | Status codes distinguish bad input, upstream failures and internal errors | Brief |
| API-3 | Error messages are clear, and naming is consistent | Brief |
| API-4 | All errors share one response shape | Added |

Asking a question with nothing saved, or one the content can't answer, is a normal successful response, not an error.

## 3. Non-functional requirements

| ID | Requirement | Origin |
|---|---|---|
| NFR-1 | Structured logging | Brief |
| NFR-2 | Separation of concerns, with no god files or copy-pasted logic | Brief |
| NFR-3 | Clear naming | Brief |
| NFR-4 | Logs can be traced per request, with timings for the fetch, embedding, retrieval and LLM steps | Added |
| NFR-5 | API keys come from environment variables and are never committed or logged | Added |
| NFR-6 | Automated tests cover chunking, retrieval, URL safety and API validation | Added |
| NFR-7 | Every AI call is logged with its purpose, model, duration, token use and outcome, and each question logs what was retrieved and why it was or wasn't answered | Added |
| NFR-8 | Temporary AI failures are retried within a fixed time, then end in a clear message. Saved items and chat history stay available. | Added |

## 4. Standout feature: RAG evaluation

**[Added]** One command runs a fixed set of about 20 questions over sample documents, some of them deliberately unanswerable. It reports:

| ID | Measure |
|---|---|
| EVAL-1 | How often the correct source appears in the retrieved chunks |
| EVAL-2 | How often unanswerable questions are correctly declined |
| EVAL-3 | How retrieval results change across 2–3 chunk sizes |

The results go in the README as evidence for the chunking choice. Build this only after the core flow works.

## 5. README deliverables

- [x] Setup and run steps **[Added]**
- [x] Chunking approach and rationale **[Brief]**
- [x] Vector store choice and rationale **[Brief]**
- [x] What breaks at scale **[Brief]**
- [x] What would change for production **[Brief]**
- [x] Evaluation results **[Added]**

## 6. Constraints and scope

**Allowed stack**

- Backend: Node + Express, or FastAPI
- AI: OpenAI or an equivalent API; local embeddings are allowed
- Storage: SQLite, in-memory or a simple vector store
- Frontend: React; Tailwind and shadcn are optional

**Out of scope**

- Excluded by the brief: full auth systems, Kubernetes, overengineered infrastructure
- Excluded by us to protect the timebox: multiple users, multiple conversations, file uploads, editing items, crawling beyond the given URL, pages that need JavaScript to render

**If time runs short**

Simplify or cut in this order, and never at the expense of a [Brief] requirement:

1. Follow-up questions (RAG-10): keep the history, but treat each question on its own
2. Live updates (UI-8): replace SSE with polling
3. Full text view (UI-11): keep `GET /items/{id}`, because retrying a failed note uses it

## 7. Decisions

Choices, reasoning and open questions are tracked in [Decisions.md](Decisions.md).

## 8. Definition of done

- [x] All **[Brief]** requirements work end to end from a fresh clone, following only the README
- [x] A saved note and a saved URL can each be cited in an answer
- [x] An unanswerable question is declined
- [x] A bad URL shows a clear error in the UI and can be retried
- [x] While one item is processing, older items can be asked about, and opened unless the full text view was cut
- [x] Saved items and chat history are still there after a restart
- [x] Tests pass, and the evaluation results are in the README
