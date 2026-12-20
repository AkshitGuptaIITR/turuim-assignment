# AI Knowledge Inbox

A single-user web app to save notes and URLs, then ask questions answered only from that content, with cited sources.

> Work in progress. The notes at the end are rough, and become the full README in phase 12.

## Setup

You need [uv](https://docs.astral.sh/uv/getting-started/installation/), Node 22.12 or later, and a free [Gemini API key](https://aistudio.google.com/apikey).

1. Copy `.env.example` to `.env` and set `GEMINI_API_KEY`.
2. Start the backend:

   ```shell
   cd backend
   uv run uvicorn app.main:create_app --factory
   ```

   The first run installs Python and the packages if they're missing.

3. In a second terminal, start the frontend, then open <http://localhost:5173>:

   ```shell
   cd frontend
   npm install
   npm run dev
   ```

To run the backend tests, use `uv run pytest` in `backend/`.

## Notes for the full README

**Phase 0**

- uv manages Python and the packages. One command sets up the backend, and the lock file gives every clone the same versions.
- The server refuses to start without a Gemini key, and names the missing setting without printing any values.
- Logs are JSON lines. Every response has an `X-Request-ID` header, and the same ID is in the error body and the logs.
- Unexpected errors are caught in our own middleware. FastAPI's handler for them runs outside all middleware, so its responses would have no request ID.
- The Vite dev server passes API requests to the backend, so the browser sees one origin and no CORS setup is needed.
