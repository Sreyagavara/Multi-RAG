# Secure Multi-Department RAG Assistant

A RAG assistant over company documents. Each department has its own folder of
documents. Before searching, a **router** picks which departments are worth
searching, and every search still runs inside the asker's permissions.

## What is different from the single-RAG version

| Step | Single RAG | Multi RAG |
| --- | --- | --- |
| Documents | one flat folder | `data/<department>/`, header must match the folder |
| Search scope | every readable chunk | only the departments the router picks |
| Wrong guess | n/a | retry widens to all departments |
| Audit | question, sources | also which departments were searched |
| Measuring | by hand | `eval.py` compares router on and off |

The router only narrows the search. Access control stays in SQL, so a bad
route can never reveal a document the person may not read.

## Run it

1. `cp .env.example .env` and put your own `OPENAI_API_KEY` in it.
2. `docker compose up -d` (Postgres with pgvector, on port 5434)
3. `uv sync`
4. `uv run upload.py data` (indexes every department folder)
5. `uv run ask.py` (demo questions) or `uv run ask.py "your question" alice`
6. `uv run uvicorn assistant.api:app --reload` (web page at http://127.0.0.1:8000)
7. `uv run eval.py` (router on vs off)

People: alice (engineering), bob (hr), carol (finance), guest (outside).

## Adding a department

Create `data/<name>/`, add `.md` or `.txt` files whose header says
`department: <name>`, then run `uv run upload.py data/<name>`. The router picks
it up automatically, because its menu is built from the documents in the
database.

## How a question flows

who is asking -> current or old -> **route** -> hybrid search -> rerank ->
judge -> (rewrite and widen if needed) -> answer with verified quotes -> audit
