# DPDP Shield

## 1. What it does

DPDP Shield helps Indian support and KYC teams mask sensitive identifiers before sending text to an OpenAI-compatible model, enforce purpose-specific consent and erase local user links in one call.

**Run the demo** with Python 3.12 or later and Make on Linux or macOS. The first run installs dependencies into a local virtual environment. No model key or cloud account is required.

```sh
make demo
```

Open [the playground](http://127.0.0.1:8000). Use the generated examples only. The demo trusts the caller's user ID and has no authentication. Keep it on loopback.

| Task | Command |
|---|---|
| Container alternative | `docker compose up --build` |
| Tests and lint | `make test lint` |
| Regenerate reports and README tables | `make eval` |
| Run the benchmark alone after setup | `.venv/bin/python -m eval.run_eval` |
| Inspect API operations | [Local API docs](http://127.0.0.1:8000/docs) |

Without Make, install with `python -m pip install -e ".[dev]"` in a fresh virtual environment and run `python -m uvicorn app.main:create_app --factory --host 127.0.0.1 --port 8000 --no-access-log`.

## 2. Architecture

```mermaid
flowchart TD
    C[Client] --> P[Chat proxy]
    P --> G{Active consent for purpose?}
    G -->|No| B[Block and audit]
    G -->|Yes| D[Normalize and detect]
    D -->|Error or timeout| B
    D --> V[Request token map]
    V -->|Masked messages| U[Mock or HTTP model]
    U --> R[Reply with optional restoration]
    R --> C
    R --> A[(Metadata audit)]
    B --> A
    C -->|DELETE| E[Erasure transaction]
    E --> X[Purge consent, leases and cache]
    X --> Y[Unlink audit and verify counts]
    Y --> S[Signed receipt]
```

The proxy locks the user before reading consent. SQLite uses WAL and a write transaction begun with `BEGIN IMMEDIATE`. This serializes writers, including during the upstream call. PostgreSQL uses a transaction-scoped advisory lock per user. An erasure waits for a call already inside its transaction. A subsequent call must obtain consent again.

The detector folds Unicode with original character offsets, scores context, then resolves overlaps by confidence and length. Identical raw values of the same class share a placeholder across all messages in a request. Account numbers and IFSC codes both count under BANK. Original values stay in memory. A lease holds only request metadata, and the session cache holds a counter and timestamp. No plaintext mapping is stored in SQLite.

### API walkthrough

```sh
base=http://127.0.0.1:8000
curl -sS "$base/v1/users/demo-user/consent" -H 'Content-Type: application/json' \
  -d '{"purpose":"customer_support","rehydrate":false}'
curl -sS "$base/v1/chat/completions" -H 'Content-Type: application/json' \
  -H 'X-User-Id: demo-user' -H 'X-Purpose: customer_support' \
  -d '{"model":"demo","messages":[{"role":"user","content":"Mera refund status check karo"}]}'
curl -sS "$base/v1/users/demo-user/consent"
curl -sS -X DELETE "$base/v1/users/demo-user/consent/customer_support"
curl -sS -X DELETE "$base/v1/users/demo-user/data" > receipt.json
curl -sS "$base/v1/erasures/verify" -H 'Content-Type: application/json' --data-binary @receipt.json
```

Choose `customer_support`, `kyc_intake` or `billing_help`. A new grant increments the version for that purpose. Both grant field `rehydrate` and chat field `rehydrate_response` must be true to restore placeholders. Unknown parameters, unapproved models, streaming, multimodal input and tools are rejected. Supported sampling fields are `temperature`, `top_p` and `max_tokens`. The API accepts text-only user, system, developer and assistant messages.

| Environment variable | Behavior |
|---|---|
| `UPSTREAM_URL` | Full chat completions URL. Leave unset for the deterministic local echo. Remote connections require HTTPS. |
| `UPSTREAM_API_KEY`, `ALLOWED_MODEL` | Server-side bearer credential and permitted model. Model defaults to `demo`. Incoming credentials and user headers stay local. |
| `DATABASE_URL` | Defaults to `sqlite:///.state/shield.db`. For PostgreSQL, run `.venv/bin/python -m pip install -e '.[postgres]'` after setup and configure a `postgresql://` URL. Use a dedicated database. |
| `SHIELD_SECRET` | Stable secret of at least 32 bytes. Defaults to a locally generated key in `.state/key`. Keep it consistent across instances. Losing it breaks existing lookups and receipt verification. |
| `DETECTOR_TIMEOUT_MS`, `VAULT_TTL_S`, `UPSTREAM_TIMEOUT_S` | Defaults are 350 ms, 30 seconds and 10 seconds respectively. The HTTP timeout applies to network operations. |

The Compose configuration uses a named volume for local state. Set environment variables in the launching shell. The benchmark always injects a synthetic spy and temporary SQLite database.

### Repository map

| Path | Responsibility |
|---|---|
| `app/main.py`, `app/config.py` | Application factory, safe responses and configuration |
| `app/api/` | Chat, consent, erasure, receipt verification and UI endpoints |
| `app/detection/` | Normalization, validators, Hinglish rules, baseline and hybrid masking |
| `app/storage/`, `app/services/` | Database locking, metadata, vault, erasure, cost and upstream adapters |
| `app/ui/` | Local HTML, CSS and JavaScript |
| `eval/`, `scripts/`, `tests/` | Dataset, scorer, report renderer and verification suite |

## 3. Evaluation

<!-- metrics -->

Seed **74219** produces **300 messages** with **346 labeled values**. The split includes 60 hard negatives, 100 single-value messages, 60 mixed messages and 80 noisy messages.

| Exact span | Labels | Regex precision | Regex recall | Regex F1 | Shield precision | Shield recall | Shield F1 |
|---|---:|---:|---:|---:|---:|---:|---:|
| AADHAAR | 67 | 80.9524% | 76.1194% | 78.4615% | 100.0000% | 100.0000% | 100.0000% |
| PAN | 69 | 89.8305% | 76.8116% | 82.8125% | 100.0000% | 100.0000% | 100.0000% |
| PHONE | 75 | 39.2157% | 26.6667% | 31.7460% | 100.0000% | 100.0000% | 100.0000% |
| UPI | 65 | 76.2712% | 69.2308% | 72.5806% | 100.0000% | 100.0000% | 100.0000% |
| BANK | 70 | 67.5000% | 77.1429% | 72.0000% | 100.0000% | 100.0000% | 100.0000% |

| Outbound check | Naive regex | DPDP Shield |
|---|---:|---:|
| Hard negatives flagged | 42/60 (70.0000%) | 0/60 (0.0000%) |
| Full raw values sent | 76/346 (21.9653%) | 0/346 (0.0000%) |

The [first run](eval/results/initial/latest.json) leaked 5 complete values and flagged 6 hard negatives. [Inspect the original errors](eval/results/initial/errors.json). Abbreviated account labels and an unfamiliar payment provider explained the misses. Bare tracking numbers explained the false positives. The revised rules recognize more account abbreviations and payment verbs, and use nearby reference labels to distinguish shipments from mobiles.

<!-- /metrics -->

**Interpretation.** The same synthetic development set informed rule changes and scoring. This is a regression result. Real conversations may differ substantially. The generator constructs labels as it joins fragments and shares the checksum function with the detector. No production chats are included. Format-valid synthetic identifiers could coincide with issued identifiers. Never use them to initiate a payment or identity lookup.

Each algorithm sees the same messages through the actual proxy. A spy captures the exact outbound object. The harness checks it against the scorer's prediction and fails on disagreement. A leak means the full original labeled substring survives in outbound message text. Partial fragments and reconstructed values can escape this metric. A hard negative fails if any span was predicted.

Exact span requires matching class and both offsets. Exact value requires matching class and raw substring. Containment requires the predicted interval to cover the entire label with the correct class. Matches are one-to-one. Precision divides true positives by predictions, recall by labels and F1 is their harmonic mean. Zero denominators score zero. [Full report](eval/results/latest.json) · [Exact-span errors](eval/results/errors.json). Error exports deliberately include synthetic text and must never receive production inputs.

## 4. Design choices

| Decision | Why it matters |
|---|---|
| Local rules and checksums | Each match is explainable. A valid format alone cannot prove identity. |
| Consent before dispatch | Missing consent, a purpose mismatch or a detector timeout blocks the request. |
| Request-scoped placeholders | Repeated values share a token. Restoration requires consent and an explicit request. |

<details>
<summary>Three next improvements</summary>

1. Test local named entity recognition on independently labeled Hinglish conversations.
2. Authenticate tenants and coordinate erasure across replicas, caches and backups.
3. Manage signing and identity keys separately, with rotation and migration support.

</details>

## 5. Cost and speed

<!-- timing -->

With the local mock, 95% of Shield requests finished within **17.94 ms**. Estimated input change per 1,000 requests was **-2,210 tokens**.

<details>
<summary>Compare latency, token counts and estimated costs</summary>

| Measurement | Naive regex | DPDP Shield |
|---|---:|---:|
| Masking p50 / p95 / p99 (ms) | 0.013375 / 0.039028 / 0.135463 | 0.071098 / 0.274562 / 0.463239 |
| Local proxy p50 / p95 / p99 (ms) | 12.428933 / 20.394943 / 30.690304 | 9.756514 / 17.935785 / 53.114872 |
| Mean local proxy (ms) | 13.506986 | 11.496510 |
| Estimated input tokens before masking | 4,098 | 4,098 |
| Estimated input tokens after masking | 3,784 | 3,435 |
| Token change per request | -1.046667 | -2.210000 |
| Token change per 1,000 | -1,046.667 | -2,210.000 |
| Compute USD per 1,000 | 0.000324168 | 0.000275916 |
| Input + compute USD per 1,000 | 0.002216168 | 0.001993416 |
| Change vs. raw input USD per 1,000 | +0.000167168 | -0.000055584 |

**Timing.** 5 warm masking passes and 2 full proxy passes include local processing only. The proxy test covers consent, masking, SQLite and a mock upstream.

**Cost model.** Round each message up to one token per 4 UTF-8 bytes. Assume USD 0.15 per million input tokens and USD 0.000024 per second of mean proxy time. The baseline for cost changes is raw input alone. The mock incurs no API fees.

</details>

<!-- /timing -->

## 6. Limits and verification

**Use synthetic data on localhost.** The demo trusts the user ID header. Authenticate callers and restrict consent and erasure routes before sharing a deployment.

- **Detection** can miss unfamiliar formats and values split across messages. Names, ordinary email, images and documents are outside scope.
- **Erasure** verifies local database records. A signed receipt cannot prove deletion from backups, browsers or external services.

<details>
<summary>What the tests verify</summary>

| Check | Evidence |
|---|---|
| Consent, timeouts and restoration expiry | [Core tests](tests/test_core.py) |
| Masked payloads and credential isolation | [Boundary tests](tests/test_boundary.py) · [HTTP tests](tests/test_http.py) |
| Log privacy, erasure rollback and receipt integrity | [Storage tests](tests/test_storage.py) |
| Reproducible data and report consistency | [Evaluation tests](tests/test_eval.py) |

A timed-out worker may finish in the background. Clearing a mapping does not guarantee physical memory zeroization. If a network call or database commit fails, delivery may be uncertain.

Erasure removes user links but retains audit metadata. An unknown user and a previously erased user both return `already_erased: true` when no linked records remain. New requests create new audit rows.

</details>

### 60-second demo

| Time | Try it | Look for |
|---|---|---|
| 0–10 s | Run **Mixed KYC** with a fresh user | Consent block |
| 10–25 s | Grant consent and run again | Highlighted placeholders in the outbound message |
| 25–35 s | Switch to **KYC intake** and retry | Purpose mismatch |
| 35–50 s | Return to **Customer support**, revoke consent and erase twice | Verified receipt, then an already-erased result |
| 50–60 s | Open **Eval scorecard** | Leak rates and latency for both detectors |
