# easy-query-and-view

A text to SQL with dashboard Agentic AI Project that let the user query about the business data in natural language and get the visualization and report of the query.

## QueryCanvas AI

Turn a business question into a dashboard, inspect the SQL behind it and follow up in context. QueryCanvas runs locally with PostgreSQL, FastAPI, LangGraph and React. Enable Gemini, Groq, or both when you want hosted reasoning. An offline planner is available without an API key.

![Sales dashboard with a previous-year comparison](reports/dashboard.png)

## Try the diagnostic demo

Ask **“Show December 2026 revenue”**. Compare orders, discounts and average order value with November. Order volume grew, but the lower average value more than offset those extra orders. Follow up with **“Break it down by region”** or **“Show only Electronics”**. Inspect each widget's SQL, change the layout and save a version.

[December investigation](reports/december.png) · [Schema discovery](reports/catalog.png) · [Operations](reports/operations.png) · [Local benchmark](reports/RESULTS.md) · [Threat model](SECURITY.md)

## Run locally

With Docker Desktop running, launch `./start.ps1` in PowerShell. The script generates strong local secrets in an ignored .env if it is missing. On other systems copy .env.example to .env and set unique random values for PG_OWNER_PASSWORD, QC_PASSWORD and ADMIN_TOKEN before running `docker compose up --build -d`. Open [the app](http://127.0.0.1:8090) after initialization. Use the ADMIN_TOKEN value only in the private Operations screen.

The bootstrap SQL runs once on an **empty, dedicated database** and changes public privileges. For existing two-year installations, use a fresh Compose project and separate volumes, for example `docker compose -p querycanvas36 up --build -d`. Keep the old database for rollback. No in-place data migration is performed. Stop with `docker compose down` using the same project name.

## Three synthetic workspaces

| Dataset | Business questions |
|---|---|
| ShopSphere | 203,940 orders, returns, operating costs, promotions, segments, average order value and margins |
| CloudMetrics | 36,000 subscriptions, monthly recurring revenue, cancellations and closing subscriber counts |
| StockFlow | 2,160 product, month and depot observations, inbound and outbound units and stock shortages |

Months 0–35 run from January 2024 to December 2026. Amounts are stored in cents, margins in basis points. Closing balances use the final month. Revenue excludes full returns. Missing customer segments become Unknown. The six widget types include up to three KPI cards, comparison, ranking, table, regional split and highlights. The order and selection come from a validated plan. The SQL compiler queries four shared aggregates to support verification. Explanations, change contributions and 20% review flags are computed from the results. They cannot establish causality.

## Accounts and catalog

- The demo opens with an isolated guest session. Register via **Account** with a lowercase username and a password of at least 12 characters. This creates a personal organization with the same synthetic source data and private definitions, history and saved versions. Guest versions do not transfer.
- Select a dataset and grant another registered username a role under **Account**. Recipients switch organizations in their Account panel. Viewers open shared versions only. Business users ask questions and share their saved versions. Analysts also edit definitions and refresh metadata. Administrators manage access and embedding indexes.
- **Catalog** discovers allowed PostgreSQL columns and relationship keys, tests connectivity, and lets analysts review synonyms, descriptions and example questions. Calculation rules stay in code. The optional QC_SALES_DSN, QC_SAAS_DSN and QC_INVENTORY_DSN profiles are set on the server and must provide the matching analytics views and analytics.links under qc_reader. Profiles are global. No real customer records or arbitrary schema onboarding are supported in this release.
- **History** reopens previous plans without calling an LLM. **Saved views** versions filters and layout. **Demo guide** includes a fault simulation. Retry refreshes the entire snapshot.

## Enable inference

The default QC_PROVIDERS=local makes no inference requests. To exercise the hosted path, configure server-only variables in .env, then recreate the app. Use a free-tier project with billing disabled if you need a hard zero-spend limit. Never paste secrets into questions, logs, screenshots or Git.

| Variable | Purpose |
|---|---|
| QC_PROVIDERS | gemini,groq for Gemini first, groq,gemini to reverse the order, or one provider |
| GEMINI_API_KEY and GROQ_API_KEY | Only keys for enabled providers are needed. Missing keys disable that provider. |
| GEMINI_MODEL | gemini-3.5-flash-lite by default, or gemini-3.8-flash |
| GROQ_MODEL | openai/gpt-oss-20b by default, or openai/gpt-oss-120b via Groq |
| QC_EMBEDDINGS | Set to gemini with Gemini enabled, then select **Index reviewed metrics** as an administrator. Resume indexing by clicking again. |
| QC_LOCAL_FALLBACK | 1 allows a rule-based answer on availability errors. 0 surfaces outages when a configured chain fails. |
| INFRA_USD | Monthly infrastructure estimate included in the $40 budget guard |
| QC_DEMO | Set to 0 to require registered accounts. Registration remains open for local synthetic demos. |

Eligible questions go to the first configured provider with an API key. Each request includes the question, approved metric descriptions and up to two prior plans. Filters and saved views do not invoke models. LangGraph retrieves relevant definitions, requests a structured plan, checks it against typed constraints and rejects unauthorized or unsupported decisions. Rate limits and transport failures can use the next provider. Refusals and invalid plans stop before SQL. A selected provider may see the question even on a free plan. Use synthetic data only.

The local path uses keyword and glossary matching. Optional Gemini Embedding 2 vectors are cached by organization, catalog content and version. Semantic scoring combines lexical matches with inner products using pgvector in Compose or Python on native PostgreSQL. Providers receive no database result rows. Set Langfuse and STARTTLS mail variables in .env.example only via a private .env. Local operations logs have a 14-day window and daily aggregates have 90 days.

## Test and reproduce

For native development, use Python 3.13, Node 22+, Chrome and PostgreSQL 17 or 18. Bootstrap a fresh dedicated database with `psql -X -f seed.sql` as owner, with QC_PASSWORD configured for the reader. Then use only PGHOST, PGPORT, PGUSER=qc_reader, PGPASSWORD and PGDATABASE for the application. Native programs read process environment variables. Compose loads .env for you.

```sh
python -m pip install -r requirements-dev.txt
npm ci
npm run build
python -m pytest -q
python evaluate.py local
python gates.py
python -m uvicorn app:app --host 127.0.0.1 --port 8090 --no-access-log --no-proxy-headers
```

For browser tests, set QC_BENCHMARK=1, a private QC_STATE file and ADMIN_TOKEN on a disposable loopback server on port 58090. Leave inference, email and trace export disabled. Run `python journey.py`, `python smoke.py`, `python race.py`, `python smoke.py --load` and `python alert_demo.py` in a second shell using the same settings. Never run a shared server with QC_BENCHMARK=1.

### Live evaluation

Run `python evaluate.py` with one of **direct-gemini**, **direct-groq**, **gemini**, **groq**, or **agent**. Direct modes measure single-KPI SQL. Provider modes request structured dashboard plans and apply lexical retrieval. Agent mode uses the configured route. The synthetic benchmark has no signed-in organization, so evaluate the optional embedding index separately. Check fallback counts and exclude degraded runs from live model claims. Each mode evaluates 300 cases three times. The default batch is ten cases. Set QC_BATCH to change it, then repeat the same command to resume .local checkpoints. Follow-ups may use two calls. Run only with appropriate quota and billing limits. Do not change model or dataset mid-run.

Use the providers' current quotas and prices when interpreting results. [Google pricing](https://ai.google.dev/gemini-api/docs/pricing) · [Google quotas](https://ai.google.dev/gemini-api/docs/rate-limits) · [Groq limits](https://console.groq.com/docs/rate-limits). The local ledger reserves a conservative billable estimate even on free plans. It cannot enforce a provider's billing policy.

This repository covers local phases 1–7. Deployment, production identity, multi-tenant data isolation and recovery exercises on live infrastructure are deferred.
