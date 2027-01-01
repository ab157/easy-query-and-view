# Local release check • three-year dataset

The application was exercised on Windows using PostgreSQL 18, Python 3.13, one Uvicorn process, React and Chrome. All operations were on loopback with synthetic business records. Provider HTTP responses were simulated in contract tests. No paid or free live model accuracy is claimed.

## Independent measurements

| Measure | Observed |
|---|---:|
| Backend suite including role, session and outage tests | 98 passed |
| Original security cases | 50 passed |
| Regional and other widget failures across five scopes | 20 passed |
| Rapid filter changes with old replies delayed | 30 passed |
| Dashboard generation and browser timing | 5 contexts, 100 requests per workload |
| Correct focused dimension | 273/285 each run, 95.79% |
| Correct primary KPI and grouped results | 285/285 each run |
| Expected clarification or refusal | 15/15 each run |
| Requested dataset represented in top four retrieved definitions | 285/285 each run |
| Provider cost on offline path | $0 |

The 300 questions comprise 130 commerce, 90 subscription and 80 inventory scenarios. All three deterministic passes returned the same scores. The [machine-readable results](local.json) include the 12 missed cases in every pass. In several requests specifying all regions and a different grouping the local rules preferred region. The primary numeric measure was still correct. Chart focus is scored from the plan. Visual design, complete natural language understanding, real users, data quality upstream of the views and generalization to new schemas have not been measured. These are frozen, template-based regression scenarios. Do not tune on them and then claim an independent test.

| Workload | First widget p95 | Browser completion p95 | Requests/s |
|---|---:|---:|---:|
| Repeated local questions | 381 ms | 410 ms | 7.95 |
| Bypass result cache | 385 ms | 411 ms | 10.27 |
| Change region | 337 ms | 359 ms | 14.14 |
| Cached plan and save | 304 ms | 330 ms | 13.70 |

[Latency data](latency.json) includes browser rendering using frame callbacks. Warm database buffers and repeated questions favor this workload. The load driver disables the demo rate limit for the private run. No external network latency is included. Live targets remain 8 s to the first widget and 20 s to completion at p95, with separate reporting for rate limits, provider fallback, refusals and unavailable requests. Run a live benchmark on the intended deployment before making service promises.

## Review evidence

[Overview](dashboard.png) · [Mobile](mobile.png) · [Metadata](catalog.png) · [December analysis](december.png) · [Recovery](recovery.png) · [Tracing](operations.png) · [Incident drill](alert.png)

The browser workflow registered a disposable account, refreshed the catalog, assigned a synonym, asked a December revenue question, removed the table, saved a version and shared it. The integration suite separately checked viewer-only access and revocation. The local alert drill used five denied requests. Langfuse, SMTP, remote retention and the Docker pgvector backend require separate live verification.

## Cost comparison

The app estimates billable equivalents even when a provider applies free quotas. No measured 25% optimization claim can be made until the hosted baselines run. Compare cost at the same correctness threshold. Include retries, multi-turn calls, model version, embedding spend, quota exhaustion and any infrastructure charges. The original two-year benchmark is archived separately in original-150.json.
