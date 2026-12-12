# Knowledge Brain API (Task 1)
Base URL `http://localhost:8001` · interactive docs at `/docs` · auth: header `X-API-Key` if `KB_API_KEY` is set · every response carries `x-request-id` (send your own to trace).

| Method + path | Purpose |
|---|---|
| `POST /query` | Ask a question. Body: `{question, escalate=true, requester?, top_k?, mode?}` |
| `POST /ingestion/run` | Start an incremental crawl (202). 409 if one is running |
| `GET /ingestion/status` | running?, progress, counts, last run report (added/updated/removed/failed) |
| `POST /escalations` · `GET /escalations?status=open` | create / list expert tasks |
| `POST /escalations/{id}/resolve` | expert answer `{answer, expert, scope: general|customer_specific, expires_at?}` |
| `POST /escalations/{id}/approve` | reviewer `{reviewer}`; only general-scope answers become searchable |
| `GET /health` | status, LLM mode, counts |

`POST /query` response:
```json
{"status":"answered|insufficient_evidence|error","answer":"...","sources":[{"title":"","url":"","section":"","relevance":0.42,"from_expert":false}],
 "images":[{"image_url":"","article_url":"","description":""}],"confidence":"high|medium|low|none","needs_human":false,
 "escalation_id":null,"coverage":0.83,"model":"claude-sonnet-5-5|offline-extractive","latency_ms":12}
```
- `confidence` is coarse and model-reported, **not** a calibrated probability.
- `coverage` is the retrieval relevance gate (0..1). Below the threshold we answer `insufficient_evidence` without calling a model.
- On `insufficient_evidence`, an escalation task is created (deduplicated) and its id returned.
- Errors: 401 bad key, 409 conflict, 422 invalid body. Clients should treat timeouts as "knowledge unavailable", never as "no".
