# AI Knowledge Inbox

A single-user web app to save notes and URLs, then ask questions answered only from that content, with cited sources.

> Work in progress. The notes at the end are rough, and become the full README in phase 12.

## Setup

You need [uv](https://docs.astral.sh/uv/getting-started/installation/), Node 22.12 or later, and a free [Gemini API key](https://aistudio.google.com/apikey).

1. Copy `.env.example` to `.env` and set `GEMINI_API_KEY`.
2. Start the backend:

   ```shell
   cd backend
   uv run uvicorn app.main:create_app --factory --timeout-graceful-shutdown 3
   ```

   The first run installs Python and the packages if they're missing.

3. In a second terminal, start the frontend, then open <http://localhost:5173>:

   ```shell
   cd frontend
   npm install
   npm run dev
   ```

To run the tests, use `uv run pytest` in `backend/` and `npm test` in `frontend/`.

## Notes for the full README

**Phase 0**

- uv manages Python and the packages. One command sets up the backend, and the lock file gives every clone the same versions.
- The server refuses to start without a Gemini key, and names the missing setting without printing any values.
- Logs are JSON lines. Every response has an `X-Request-ID` header, and the same ID is in the error body and the logs.
- Unexpected errors are caught in our own middleware. FastAPI's handler for them runs outside all middleware, so its responses would have no request ID.
- The Vite dev server passes API requests to the backend, so the browser sees one origin and no CORS setup is needed.

**Phase 1**

- Answers come from `gemini-3.5-flash-lite`, not the larger `gemini-3.8-flash`, which allowed only 20 free requests a day and was often overloaded. Measurements are in D2.
- The Gemini time limit covers the whole question, not each call, so three slow calls in a row can't add up to minutes.
- A daily limit and a per-minute limit are both HTTP 429. Only the per-minute one is retried, because waiting can't fix the other.
- Passing Gemini a plain list of texts returns one combined vector with no error, so the code checks that it gets one vector per text.

**Phase 2**

- The chunk limit includes the overlap, so a chunk is never larger than the configured size.
- The overlap starts at a sentence if one fits, or else at a word, so a chunk never starts in the middle of a word unless the text has no spaces.
- A chunk that can't fit another whole paragraph is closed early. Sizes vary, but paragraphs stay together where possible.
- Chunks and the `ready` status are saved in one transaction. A test fails the save halfway through and checks that nothing is left behind.
- Each database use opens its own connection, because SQLite connections can't be shared between threads.

**Phase 3**

- Saving returns in a few milliseconds, because embedding happens after the response.
- Two items are processed at a time. The others wait their turn, and their time limit starts only when their turn comes.
- The duplicate check and the save are one transaction, and the database also enforces unique content, so saving the same note twice at once can't create two items.
- Background work runs inside the server, so a restart loses it. On startup, unfinished items are marked as failed and can be retried.
- Background log lines carry the ID of the request that started them, plus the item ID.

**Phase 4**

- A question can be declined at four points: nothing is saved, no chunk scores high enough, the model says the chunks don't answer it, or the answer has no valid citation. The log names which one it was.
- Similarity scores aren't spread over 0 to 1. In a check with 12 notes, the right notes scored 0.72 to 0.80, but unrelated ones still scored about 0.52 to 0.64.
- Because those ranges are close, the minimum score only removes clear mismatches. The model makes the final decision to decline.
- Chunks go into the prompt as JSON, so text inside a note can't pretend to be the end of a chunk or a new instruction block.
- When a question is declined, the user sees our own fixed message, never the model's text, because that text has no source.
- The search reads every embedding from SQLite for each question. See phase 9 for how long that takes.

**Phase 5**

- A URL is fetched by the server, so without checks someone could use it to read pages on the private network (SSRF). Every address a site resolves to must be public, and this is checked again after each redirect.
- We connect to the exact IP address that was checked. Looking the name up a second time could return a different, internal address (DNS rebinding). The site's certificate is still checked against its real name.
- The 10-second limit covers the whole download, including redirects, so a site can't hold a connection open by sending a little at a time.
- The size limit counts decompressed bytes while downloading, so a small compressed file can't grow into a huge page.
- Proxy settings from the environment are ignored, because a proxy would look up the name itself and skip the check. The app therefore can't fetch pages on a network that only allows access through a proxy.

**Phase 6**

- `trafilatura` finds the main content, but its text output has no blank lines between paragraphs, and chunking splits on those first. So we build the text from its list of blocks instead. One long essay went from a single 66,000-character paragraph to 234 paragraphs.
- A page with fewer than 100 characters of text fails with `no_readable_text`. Two pages that need JavaScript still gave 57 and 73 characters, such as "You need to enable JavaScript to run this app."
- The page's text is saved before the embeddings are created. If Gemini fails, the user can still read the page, but it isn't searchable. A retry fetches the page again.
- Extraction runs in a separate thread. Normal pages took under a second, except the first one after a server start, which took 2.6 seconds. In a test, extracting a Wikipedia article delayed other work by 15 ms at most.
- Gemini's free per-minute limit slows down long pages. A page with 165,000 characters took 83 seconds to become ready, and most of that was waiting for the limit.
- Known limits: pages that need JavaScript can't be read, and some clutter remains, such as a list of recent posts at the end of an article.

**Phase 7**

- The server checks all input, and the form shows its message next to the field. The rules exist in one place, so the two sides can't disagree.
- If saving or asking fails, the user's text stays in the box. It's cleared only after it worked.
- Saved text, page titles and answers are always shown as plain text, so HTML inside a note or a page can't run in the browser.
- While a request runs, inputs are read-only instead of disabled, because disabling an input loses the keyboard focus.
- There are no automated tests for the components. Every state was checked in a real browser with a script outside the project, using fake Gemini responses for the failures.

**Phase 8**

- The server starts listening for a connection before it opens it. The browser reloads the list right after that, so no status change can fall in between.
- Responses and live updates can arrive in any order. One small function decides which version of an item wins, and it's the one part of the frontend with automated tests. They use Node's own test runner, so there's no extra dependency.
- A browser stops reconnecting after an error response, which Vite sends while the backend is down. The app then tries again every 2 seconds.
- Checking in a real browser found two problems that the tests couldn't. Vite held back a new connection until its first data arrived, up to 15 seconds later, so the server now sends a comment at once. Vite also kept connections open after the backend had stopped, so its config now closes them.
- The server waits at most 3 seconds for unfinished work when it stops. Without that limit it was still running after 12 seconds, because one item was being processed. Interrupted items are marked as failed on the next start.
- Known limit: each tab keeps one connection open, and browsers allow about six per site over HTTP/1.1, so a seventh tab would hang. HTTP/2 removes this limit.

**Phase 9**

- `uv run python -m evaluation.run` in `backend/` runs the evaluation with the app's real chunking, search and answering code. The 15 documents are made up, so a correct answer can't come from the model's own knowledge.
- Each question lists the exact sentences its answer needs. Search counts as correct only if a retrieved chunk contains them, which is a fair comparison between chunk sizes.
- **Retrieval:** for all 16 answerable questions, everything needed was in the top 5 chunks, at 250, 500 and 1,000 tokens. We kept 500. The tables are in D4 and D5.
- **Answers, in the last full run:** 16 of 16 answerable questions were correct and cited the right sources. 5 of 6 unanswerable questions were declined.
- **The one that wasn't declined:** asked how many orders were lost in an outage, the app said that the saved content doesn't mention any, and added a cited fact from the report. That's true, but our rule says it should be declined. It happened in all three runs that reached this question.
- **What the evaluation changed:** the model first answered "What is the capital of Portugal?" from its own knowledge, and cited a travel note that doesn't say it. The instructions now say that a chunk must state the answer. The minimum score also went from 0.60 to 0.58, to leave a margin.
- **Search speed** with 10,000 chunks on the development laptop: about 80 ms to load the embeddings and 3 ms to search them.
- **Limits:** 22 questions is a small set. The minimum score and the instructions were tuned on the same questions they're tested on, so new questions may do worse. Answers also vary a little between runs. In three of four runs, Gemini replaced the € sign with a space in one answer, while the source snippet showed it correctly.

**Phase 10**

- The chat history is saved in SQLite, so it survives a restart and can be read while Gemini is unavailable. A test restarts the app and checks that loading the history makes no Gemini call.
- The history reloads together with the item list whenever the live connection opens. After the backend restarts, the page catches up without a refresh.
- Clearing the chat asks for confirmation first, and the question says that saved items stay. Message IDs aren't used again after clearing, because another open tab may still show the old messages.
- The full text opens in the browser's own `<dialog>`, which keeps the focus inside, closes with Escape and returns the focus afterwards. Opened from a source, it highlights the cited part and scrolls to it. This always works, because chunks are exact slices of the saved text.
- Checked in a real browser: two questions asked, the backend restarted, the page refreshed, and both answers came back with their sources.

**Phase 11**

- A follow-up such as "can I cancel it?" means nothing to a search on its own. So Gemini first rewrites it into a question that stands alone, using the last 3 questions and answers, and only that question is used to search and to answer. The chat history never reaches the answer prompt, so an earlier mistake can't be repeated as a fact.
- The first question, and the first one after clearing the chat, skips the rewrite. When nothing is saved, no Gemini call is made at all.
- If the rewrite fails or comes back empty, the user gets a Gemini error. Searching with the unrewritten question would quietly find the wrong content.
- The summary log line shows the question that was searched and how long the rewrite took, so a poor rewrite can be spotted.
- **Checked with real Gemini** on the evaluation documents, in one conversation of 8 questions:
  - Follow-ups were rewritten correctly. "Can I cancel it for free?" became "Can I cancel my stay at Casa do Mirante for free?", and was answered from the trip note.
  - Two changes of topic, to the bike and then to standup, weren't mixed up with the earlier questions.
  - "Who decided to move it?" was rewritten to mention standup, and declined, because the note doesn't say.
  - Each rewrite took 0.6 to 2.0 seconds.
- **Cost:** every question after the first needs one more Gemini call, even when it already stands alone, because only the model can tell.
- The evaluation now clears the chat before each question, so its questions aren't read as follow-ups. Its retrieval results were the same as in phase 9. In this run, all 22 answers were correct, including the "orders lost" question that was answered in earlier runs. Answers vary between runs.

**For the production section**

- There is no login, because the app is local and single-user. Before putting it online: add login through an existing identity provider, give every item, chunk and message an owner and filter every query by it, including the vector search, and add rate limits per user.
- Extract pages in a separate process with a time limit. A 5 MB test page made only of links took about a minute, and once blocked the whole server for 19 seconds.
