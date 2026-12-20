# AI Knowledge Inbox: API Contract

**Status:** Approved (decision D8 in [Decisions.md](Decisions.md)).

| Endpoint | Purpose | Success |
|---|---|---|
| `POST /ingest` | Save a note or URL, or retry a failed one | 202 |
| `GET /items` | List saved items | 200 |
| `GET /items/{id}` | Read one item, including its full text | 200 |
| `POST /query` | Ask a question | 200 |
| `GET /messages` | Load chat history | 200 |
| `DELETE /messages` | Clear chat history | 204 |
| `GET /events` | Receive live item updates (SSE) | 200 |

## Conventions

- Requests and responses are JSON, except `GET /events`.
- Field names use `snake_case`. Times are UTC in ISO 8601 format, always with milliseconds. IDs are integers.
- Leading and trailing spaces are removed from text inputs before they are checked.
- Every response has an `X-Request-ID` header. The same ID appears in error bodies and logs.

## Errors

Every error has the same shape, including validation errors, which replace FastAPI's default format:

```json
{
  "error": {
    "code": "invalid_input",
    "message": "Enter a full web address starting with http:// or https://.",
    "details": { "field": "url" },
    "request_id": "b7f3c1d2"
  }
}
```

- `code` is stable, for code to check.
- `message` is safe to show to the user.
- `details` is an object or `null`.

| Status | Code | When |
|---|---|---|
| 404 | `item_not_found` | No item has this ID |
| 404 | `not_found` | The address doesn't match any endpoint |
| 405 | `method_not_allowed` | The endpoint exists, but doesn't support this method |
| 409 | `duplicate_item` | The content is already `ready` or `processing` |
| 422 | `invalid_input` | The body is missing, malformed or outside the limits |
| 500 | `internal_error` | Unexpected failure. The message is generic, and the cause is only logged. |
| 502 | `provider_error` | Gemini failed or returned an unusable response |
| 503 | `provider_rate_limited` | Gemini's rate limit was still exceeded after retrying |
| 504 | `provider_timeout` | Gemini took too long to respond |

**When Gemini fails:** the message says what went wrong and what to do next (D18). For `provider_rate_limited`, `details` says how long to wait, for example `{ "retry_after_seconds": 20 }`, and the response has a matching `Retry-After` header. If the daily limit is used up or the wait is unknown, the value is `null` and there is no header.

Rate limiting returns 503 rather than 429, because the limit is between our server and Gemini, not between the user and our server.

## The item object

```json
{
  "id": 12,
  "type": "url",
  "status": "ready",
  "title": "How SQLite Works",
  "url": "https://example.com/sqlite",
  "preview": "SQLite is a small, fast database engine that...",
  "error": null,
  "created_at": "2026-12-20T10:15:00.120Z",
  "updated_at": "2026-12-20T10:15:04.385Z"
}
```

| Field | Notes |
|---|---|
| `type` | `note` or `url` |
| `status` | `processing`, `ready` or `failed` |
| `title` | The first line of a note, or the page title, shortened to 100 characters. `null` until a page is fetched, or if it has no title. |
| `url` | `null` for notes |
| `preview` | The first 200 characters of text. `null` until a page is fetched. |
| `error` | `null` unless `status` is `failed`, then an object with `code` and `message` |
| `updated_at` | Changes with every status change, and is always later than the previous value |

### Reasons an item can fail

| Code | When |
|---|---|
| `blocked_url` | The address, or one it redirects to, is internal or private |
| `fetch_timeout` | The page took too long to respond |
| `fetch_failed` | The site couldn't be reached, or returned an error status |
| `unsupported_content` | The address isn't an HTML or plain text page |
| `content_too_large` | The page, or the text extracted from it, is over the size limit. Text is never cut to fit. |
| `no_readable_text` | No usable text was found, for example because the page needs JavaScript |
| `provider_error`, `provider_rate_limited`, `provider_timeout` | Creating the embeddings failed, for the same reasons as above |
| `interrupted` | The server restarted during processing |
| `internal_error` | Unexpected failure |

## Endpoints

### `POST /ingest`

The `type` field decides which other field is required.

```json
{ "type": "note", "content": "Standup moved to 10am on Tuesdays." }
```

```json
{ "type": "url", "url": "https://example.com/sqlite" }
```

**202:** Returns the item with `status: "processing"`. If the same content had `failed` before, the existing item is processed again and keeps its ID.

**Retrying from the UI:** send the same request again. For a note, load its full text from `GET /items/{id}` first, because `GET /items` returns only a preview.

**409 `duplicate_item`:** `details` identifies the existing item, for example `{ "item_id": 12 }`.

**422 `invalid_input`:** No item is created. A URL must start with `http://` or `https://`, and can't contain a username or password.

**What counts as a duplicate:** notes with identical text, or URLs that match after lowercasing the scheme and host, and removing the default port and any `#fragment`. An empty path is the same as `/`.

### `GET /items`

**200:** Returns all items, newest first. There is no pagination.

```json
{ "items": [] }
```

### `GET /items/{id}`

**200:** Returns the item object plus `content`, its full text. For a URL, this is the text extracted from the page. The original HTML is stored but never returned (D16). `content` is `null` if the page hasn't been fetched.

**404 `item_not_found`**

### `POST /query`

```json
{ "question": "How does SQLite store data?" }
```

**200:** Returns a message object.

```json
{
  "id": 31,
  "question": "How does SQLite store data?",
  "answered": true,
  "answer": "SQLite stores the whole database in a single file [1].",
  "sources": [
    {
      "number": 1,
      "item_id": 12,
      "type": "url",
      "title": "How SQLite Works",
      "url": "https://example.com/sqlite",
      "snippet": "The complete database is stored in a single file on disk...",
      "score": 0.82
    }
  ],
  "created_at": "2026-12-20T10:20:00.640Z"
}
```

- Markers such as `[1]` in `answer` match `number` in `sources`. Sources are numbered in the order they are first cited.
- `snippet` is the full text of the cited chunk. `score` is its similarity to the question.
- Recent messages are used to understand follow-up questions (D14).

If the saved content doesn't contain the answer, or nothing is saved yet, the response is still a 200, with `answered: false`, an explanation in `answer` and an empty `sources` list.

**422, 502, 503, 504:** See [Errors](#errors). Questions that fail this way are not added to the chat history. Questions answered with `answered: false` are.

### `GET /messages`

**200:** Returns all message objects, oldest first.

```json
{ "messages": [] }
```

### `DELETE /messages`

**204:** Clears the chat history, so the next question starts fresh. Saved items are not affected. Message IDs are not used again after clearing.

### `GET /events`

A `text/event-stream` connection that stays open. The server sends one event type, `item_updated`, each time an item's status changes. Its data is the full item object on one line, shortened here:

```text
event: item_updated
data: {"id": 12, "type": "url", "status": "ready", ...}
```

A comment line is sent when the connection opens, and every 15 seconds after that to keep it open.

**Rules for the client**

1. Reload `GET /items` each time the connection opens or reconnects, because missed events are not sent again.
2. When two versions of an item disagree, keep the one with the later `updated_at`. An event can arrive before the response to `POST /ingest`, and the older response must not overwrite it.

## Limits

Starting values, set in one configuration module.

| Limit | Value |
|---|---|
| Note length | 1–20,000 characters |
| URL length | 2,048 characters |
| Question length | 1–1,000 characters |
| Page download size | 5 MB |
| Text extracted from a page | 100–200,000 characters |
| Page fetch time | 10 seconds in total |
| Redirects | 5 |
| Time for one Gemini call | 15 seconds for a question, 30 seconds for saving an item |
| Total time for a question, including retries | 45 seconds |
| Total AI time for saving an item, including retries | 3 minutes |
