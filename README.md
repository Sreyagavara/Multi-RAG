# Secure Multi-Department RAG Assistant

A production-grade Retrieval-Augmented Generation (RAG) assistant engineered for multi-department enterprises. It combines **SQL-enforced Role-Based Access Control (RBAC)**, **Intelligent Department Routing**, **Hybrid Search (Semantic + Keyword)**, **LLM Reranking**, **Corrective Retrieval Loops**, and **Deterministic Quote Grounding** into a single PostgreSQL + `pgvector` backend[cite: 1].

The assistant answers questions strictly from documents the active user is authorized to read, prioritizes current active policy versions over superseded ones (unless historical context is explicitly requested), verifies every generated claim word-for-word against source chunks, and escalates gracefully when information is unavailable[cite: 1, 2].

---

## Key Features

* **SQL-Enforced Multi-Level Access Control**: Document visibility (`public`, `internal`, `restricted`) is enforced directly inside PostgreSQL Common Table Expressions (CTEs) *before* vector similarity or keyword ranking executes. Unauthorized documents are never retrieved, reranked, or exposed to the LLM[cite: 1].
* **Intelligent Department Router**: Before querying, a lightweight routing model inspects the departments and document titles readable by the current user and narrows the search scope to relevant departments[cite: 1].
* **Hybrid Search with Reciprocal Rank Fusion (RRF)**: Combines dense vector cosine similarity (`pgvector` HNSW index) with full-text keyword search (`tsvector` GIN index) inside a single SQL round trip[cite: 1].
* **Cross-Chunk LLM Reranking & Thresholding**: Candidate chunks are scored from `0` to `10` for direct relevance, discarding low-signal noise before context synthesis[cite: 1].
* **Self-Correcting Retrieval Loop**: If initial retrieval returns low-confidence scores or fails sufficiency grading, the system automatically rewrites the query and widens the search scope across all readable departments[cite: 1].
* **Version & Freshness Awareness**: Automatically detects whether a user is asking about current policy (`active`) or past policy (`superseded`), surfaces warnings for stale documents (>180 days old), and flags historical citations[cite: 1].
* **Deterministic Quote Grounding**: Every claim in the final response must cite a chunk number and include a verbatim quote. A Python verification pass checks character-for-character substring matches against the source chunk, triggering a retry if ungrounded[cite: 1].
* **Content-Hashed Deduplication & Upload Governance**: Prevents duplicate indexing across renamed files via SHA-256 content hashing and enforces department-level upload permissions[cite: 1].
* **Full Auditability & Execution Trace**: Logs every query, routing decision, grounding check, and document upload attempt in PostgreSQL, and exposes a step-by-step execution trace in the UI[cite: 1, 2].

---

## System Architecture & Pipeline Flow

```
[ User Request + Identity ]
            │
            ▼
┌──────────────────────────────────────────────────────────┐
│ 1. Identity & Intent Classification                      │
│    • Load user role & department from PostgreSQL         │
│    • Classify temporal intent (Current vs. Historical)   │
└───────────┬──────────────────────────────────────────────┘
            │
            ▼
┌──────────────────────────────────────────────────────────┐
│ 2. Department Router                                     │
│    • Inspects readable departments for the active user    │
│    • Narrows search scope to target department(s)        │
└───────────┬──────────────────────────────────────────────┘
            │
            ▼
┌──────────────────────────────────────────────────────────┐
│ 3. SQL RBAC + Hybrid Search (pgvector + tsvector)        │
│    • Pre-filters by visibility & status in SQL CTE       │
│    • Fuses semantic & keyword ranks via RRF              │
└───────────┬──────────────────────────────────────────────┘
            │
            ▼
┌──────────────────────────────────────────────────────────┐
│ 4. Reranking & Corrective Loop                           │
│    • LLM scores candidates (0–10); drops score < 4       │
│    • If insufficient: rewrite query & widen to all depts │
└───────────┬──────────────────────────────────────────────┘
            │
            ▼
┌──────────────────────────────────────────────────────────┐
│ 5. Grounded Generation & Verification                    │
│    • Synthesizes concise answer with verbatim quotes     │
│    • Python verifies exact quote match & logs audit row  │
└──────────────────────────────────────────────────────────┘
```

---

## User Interface & Access Control Demonstrations

### 1. Engineering View (`Alice, engineering`)
When logged in as **Alice** (Engineering), the document table dynamically filters to show `public` documents, company-wide `internal` documents, and `restricted` documents belonging strictly to `engineering` (such as `Information security policy`), while completely hiding HR and Finance restricted policies[cite: 1, 3].

![Engineering View - Alice](screenshots%202026-11-23%20153631.png)

### 2. HR View & Grounded Q&A (`Bob, HR`)
When switching to **Bob** (HR), the `Information security policy` (restricted to Engineering) disappears and `Compensation adjustment policy` (restricted to HR) becomes visible[cite: 1, 2]. Asking *"how many leaves are given for each employee"* routes specifically to `hr`, retrieves the active leave policy, verifies the supporting quote, and exposes the full execution trace under **what it did**[cite: 1, 2].

![HR View and Grounded Answer - Bob](screenshots%202026-11-23%20153951.png)

---

## Access Control Matrix

Access rules are enforced in SQL across three visibility tiers and four seeded user profiles[cite: 1]:

| User | Department | Employee | Accessible Visibility Tiers |
| :--- | :--- | :--- | :--- |
| `alice` | `engineering` | `true` | `public`, `internal`, `restricted (engineering)` |
| `bob` | `hr` | `true` | `public`, `internal`, `restricted (hr)` |
| `carol` | `finance` | `true` | `public`, `internal`, `restricted (finance)` |
| `guest` | `none` | `false` | `public` only |

* **Upload Rules**: Guests cannot upload documents. Employees can only upload documents matching their own department, and only `support` can publish `public` documents[cite: 1].

---

## Tech Stack

* **Backend Framework**: FastAPI, Uvicorn, Pydantic[cite: 1]
* **LLM & Embeddings**: OpenAI (`gpt-4o-mini` for routing, reranking, grading, rewriting, and synthesis; `text-embedding-3-small` for 1536-dim embeddings) via `langchain-openai`[cite: 1]
* **Text Splitting**: Two-stage splitting (`MarkdownHeaderTextSplitter` on `##` headings followed by `RecursiveCharacterTextSplitter`) via `langchain-text-splitters`[cite: 1]
* **Database & Vector Store**: PostgreSQL 17 with `pgvector` (HNSW cosine index) and native `TSVECTOR` (GIN full-text index), managed via `psycopg` and `psycopg-pool`[cite: 1]
* **Frontend**: Vanilla HTML/CSS/JavaScript single-page interface (`web/index.html`)[cite: 1]
* **Infrastructure & Tooling**: Docker Compose, `uv` package manager, Python 3.13+[cite: 1]

---

## Project Structure

```text
multi-rag-project/
├── assistant/
│   ├── api.py          # FastAPI HTTP endpoints (/health, /documents, /ask, /)
│   ├── config.py       # Centralized hyperparameters, model names, and thresholds
│   ├── generation.py   # Structured answer drafting, verbatim quote verification, warnings
│   ├── ingestion.py    # Header parsing, RBAC upload checks, SHA-256 hashing, chunking
│   ├── models.py       # Core dataclasses (User, SourceDocument, Chunk, Hit, Citation, Answer)
│   ├── pipeline.py     # End-to-end RAG orchestration, routing, and corrective loop
│   ├── repository.py   # All PostgreSQL queries, connection pooling, and SQL RRF hybrid search
│   └── retrieval.py    # Query embedding and LLM candidate reranking
├── data/
│   ├── engineering/    # checkout-error-codes.md, incident-runbook.md, security-policy.md
│   ├── finance/        # discount-approvals.md, travel-policy-v2.md, travel-policy-v3.md
│   ├── hr/             # compensation-policy.md, leave-policy.md
│   └── support/        # refund-policy.md, shipping-policy.md, warranty-policy.md
├── eval/
│   └── questions.json  # Evaluation dataset covering routing, RBAC refusals, and versioning
├── prompts/            # Externalized prompt templates (answer, grade, intent, rerank, rewrite, route)
├── web/
│   └── index.html      # Interactive web UI with document manager, user switcher, and trace viewer
├── ask.py              # CLI tool for running demo or ad-hoc queries
├── eval.py             # Benchmark script comparing router ON vs. OFF
├── upload.py           # CLI batch document ingestion script
├── schema.sql          # Database schema, indexes, and seeded user profiles
├── docker-compose.yml  # PostgreSQL 17 + pgvector container definition
└── pyproject.toml      # Project dependencies and metadata
```

---

## Getting Started

### Prerequisites
* Python 3.13+
* `uv` package manager
* Docker & Docker Compose
* An OpenAI API key

### Installation & Setup

1. **Configure environment variables**
   Create a `.env` file in the project root:
   ```env
   OPENAI_API_KEY=your_openai_api_key_here
   DATABASE_URL=postgresql://rag:ragsecret@localhost:5434/multiragdb
   ```

2. **Start PostgreSQL with `pgvector`**
   ```bash
   docker compose up -d
   ```

3. **Install Python dependencies**
   ```bash
   uv sync
   ```

4. **Index the sample department documents**
   ```bash
   uv run upload.py data
   ```

5. **Run the Web Application**
   ```bash
   uv run uvicorn assistant.api:app --reload
   ```
   Open `http://127.0.0.1:8000` in your browser[cite: 1, 2].

---

## CLI Usage & Evaluation

### Run Terminal Queries
Run the built-in multi-role demo suite:
```bash
uv run ask.py
```
Or ask a specific question as a specific user (`alice`, `bob`, `carol`, or `guest`):
```bash
uv run ask.py "What does ERR-4010 mean?" alice
uv run ask.py "How long does a refund take?" guest
```

### Benchmark Router Performance
Compare answer accuracy, routing precision, and average latency with the department router enabled vs. disabled:
```bash
uv run eval.py
```

### Add a New Department
1. Create a new folder `data/<department_name>/`.
2. Add Markdown (`.md`) or text (`.txt`) files containing the required frontmatter header (`title`, `department`, `visibility`, `version`, `status`, `effective`, `updated`).
3. Run `uv run upload.py data/<department_name>`. The router automatically discovers the new department from the database.
