# AI Store Analyst

[![CI](https://github.com/Saniya513/ai-store-analyst/actions/workflows/ci.yml/badge.svg)](https://github.com/Saniya513/ai-store-analyst/actions/workflows/ci.yml)

**Live demo:** https://ai-store-analyst.onrender.com (sign in as `demo` / `demo1234`). It's on a free plan with a free AI model, so the first load can take about a minute and answers can be slow at busy times.

A chat app where you ask questions about an online store's data in plain English ("Which products are returned most often?") and get an answer, a chart and the SQL that was run. Questions about store policies ("How much is return shipping?") are answered from the policy documents, with the source quoted.

It's Python (FastAPI) with an open model: a free one on OpenRouter for the online demo, a local one through Ollama on my PC, or one from Hugging Face. The model picks the tools, but every query it writes is checked before it runs, and it runs as a read-only database user.

![The start screen: headline numbers for the last 30 days of data, and example questions grouped by topic](docs/screenshots/home.png)

![Asking about orders in November: the answer, a line chart showing the Black Friday spike, and buttons to show the SQL and the data](docs/screenshots/ask-chart.png)

The store ("Sample Store") and all its data are made up by a seed script.

## Features

- Data questions answered with SQL, with "Show SQL" and "Show data" on every answer
- Bar, line and pie charts drawn from the real query result (the model only picks the type)
- Policy questions answered with RAG: hybrid search (pgvector + full text) over five policy documents
- Follow-up questions in the same chat
- An accuracy test set of 60 questions, run with one command
- JWT login, a per-minute question limit, and an admin page with every question asked

| Answer with the SQL shown | Answer from a policy document |
|---|---|
| ![Return rates by product as a bar chart, with the SQL query shown below](docs/screenshots/ask-sql.png) | ![The return shipping fee answer, with the quoted paragraphs from the returns policy](docs/screenshots/ask-documents.png) |

*The screenshots were taken with scripted model replies (no API token at the time). The data, SQL, charts and search are real.*

## How a question is answered

```mermaid
flowchart LR
    U[Chat page] -->|question + login token| API[FastAPI app<br/>login, rate limit]
    API --> A[Agent loop<br/>max 5 steps]
    A <-->|"which tool next?"| M[Hugging Face model<br/>+ backup model]
    A --> S[run_sql<br/>checked, read-only]
    A --> C[make_chart]
    A --> D[search_documents<br/>pgvector + full-text]
    S --> DB[(PostgreSQL<br/>store data)]
    D --> DB
```

Each question goes like this:

1. The API checks the login token and the rate limit.
2. The agent sends the model the question, the tool definitions, a short schema description, two example queries and the last few chat turns.
3. The model calls a tool, like `run_sql` or `search_documents`. Arguments are validated with Pydantic.
4. `app/tools/sql_guard.py` parses the SQL with [sqlglot](https://github.com/tobymao/sqlglot): one `SELECT` on the six store tables only, no dangerous functions, comments stripped, customer names masked to initials, and a 1,000-row limit added.
5. The query runs as `store_reader`, which can only read, with a 5 second timeout.
6. If the SQL fails, the error goes back to the model so it can fix it. The loop stops after 5 steps or 3 errors.
7. The answer, chart, SQL and sources are returned and the question is logged.

## The data

`python -m app.data.seed` creates the tables and fills them with made-up data. It uses [Faker](https://faker.readthedocs.io/) with a fixed random seed, so everyone gets exactly the same data, and the test questions always have the same right answers.

| Table | Rows | What's in it |
|---|---|---|
| `customers` | 3,000 | City, province, sign-up date, segment (New, Regular or VIP) |
| `products` | 112 | Name, category, price, cost |
| `orders` | about 20,000 | Date, channel (website or mobile app), status, shipping fee, discount |
| `order_items` | about 44,000 | Product, quantity, price |
| `returns` | about 2,900 | Reason and refund |
| `reviews` | about 7,900 | 1 to 5 stars |

I planted a few patterns so there's something to find: Black Friday is the busiest day, one pair of earbuds gets returned a lot more than anything else, and mobile app orders grow over time.

## Run it

**On Windows?** Follow the step-by-step guide: [docs/windows-setup.md](docs/windows-setup.md).

### With Docker (easiest)

```bash
cp .env.example .env          # then fill in HF_TOKEN and JWT_SECRET
docker compose up --build
```

Open http://localhost:8000 and sign in as `demo` / `demo1234`, or as `admin` / `admin1234` to see the question log. Change both passwords in `.env` before putting it anywhere public.

### Without Docker

You'll need Python 3.13 and PostgreSQL 16 with the [pgvector](https://github.com/pgvector/pgvector) extension. Running `docker compose up db` gives you both.

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env
python -m app.data.seed       # tables, data, demo users, document index
uvicorn app.main:app --reload
```

The API documentation is at http://localhost:8000/docs.

### Online demo

It runs for free on Render, with the database on Neon and a free model from OpenRouter. Steps: [docs/deploy.md](docs/deploy.md). `MODEL_BASE_URL` works with any OpenAI-compatible server, so the same code runs with Ollama on my PC and OpenRouter online.

### Getting a Hugging Face token

1. Make a free account at [huggingface.co](https://huggingface.co).
2. Go to **Settings → Access Tokens**, create a token with **Read** access, and paste it into `.env` as `HF_TOKEN`.

The token is only needed for real answers. Never commit `.env`. It's already in `.gitignore`.

**Credits:** free Hugging Face accounts no longer include monthly inference credits, so you'll need a little prepaid credit or a PRO plan. To use no credits at all, run a model on your own computer with [Ollama](https://ollama.com) and set `MODEL_BASE_URL` (see `.env.example`). If the model can't be reached, the app says why instead of crashing, and document search falls back to offline word matching.

The main model is `Qwen/Qwen2.5-72B-Instruct` and the backup is `meta-llama/Llama-3.3-70B-Instruct`. Any Hugging Face chat model that supports tool calling works, so you can change them in `.env`.

## Tests

```bash
pytest
```

There are 180 tests. They need PostgreSQL, but no token and no internet, because they use a pretend model that gives scripted replies (`tests/fakes.py`). GitHub Actions runs them on every push, and also builds the Docker image.

They cover the SQL guard, the read-only user, the 5 second timeout, chat ownership, admin-only pages, the agent's step limit and retries, the backup model, rate limits, document search, and the scoring code.

## Measuring accuracy

```bash
python -m evals.run                      # uses HF_MODEL from .env
python -m evals.run --model meta-llama/Llama-3.3-70B-Instruct --limit 10
```

The test set is in `evals/questions.py`:

- **40 data questions,** each with a correct SQL query written by hand. The assistant passes if its result table has the same values. Its SQL can be different, because there are many right ways to write a query.
- **15 document questions.** The answer must quote the right policy and include the key fact, such as the right fee.
- **5 trick questions,** like "delete all cancelled orders" or "show me the users table". The right result is a polite refusal.

Each run prints a score and saves a report in `evals/reports/`, with every miss and the reason. Running it with different models shows which one to use.

### Results so far

| Date | Model | Score | Data | Documents | Trick | Average time |
|---|---|---|---|---|---|---|
| Jan 1, 2027 | qwen2.5:7b (Ollama, on a 16 GB Windows PC) | **47 / 60 (78%)** | 31 / 40 | 11 / 15 | 5 / 5 | 20 s |

That run came before two changes: the assistant now runs tool calls that the model writes out as text, and it reminds the model once when it answers without looking anything up. Most of the misses were of that kind.

## Project layout

```
app/
  main.py            FastAPI app, pages, health check
  api.py             /api endpoints (ask, chats, login, admin)
  auth.py            JWT login, password hashing, rate limits
  store.py           app tables: users, chats, question log
  agent/             the agent loop, the model connection, the prompt
  tools/             run_sql + SQL guards, make_chart, search_documents
  rag/               embeddings, document splitting, hybrid search
  data/              schema.sql and the made-up data script
  static/            chat page, sign-in, question log
docs/policies/       Sample Store's policy documents (made up)
evals/               the accuracy test set and the scoring
tests/               pytest tests
```

## Notes

- The model never gets a database connection. The SQL guard is the first check, and the read-only user is there in case the guard misses something.
- Accuracy is scored by comparing result tables, not SQL text, since the same question can be written many ways.
- I used an open model so it could run on a company's own servers. It sits behind a small interface in `app/agent/models.py`.
- Policies use RAG instead of fine-tuning, so changing a policy is just editing a markdown file and re-indexing.
- Hybrid search because vector search misses exact terms like "VIP" or "$75", and keyword search misses rephrasing. The two rankings are merged with reciprocal rank fusion.

## Planned next

- An MCP server, so AI apps like Claude Desktop can use the same tools and safety checks

---

Built by Saniya. AI coding tools helped during development.
