# RelayX — Exact Endpoint and Tool-Name Crosswalk

**Reviewed source baseline:** main at `ae5c7b83934c45cf146a0e569c913b423abfabd2` (PR #214 merge, 27 December 2026).
**Purpose:** preserve exact source-backed API and adapter names for the submission and judge walkthrough. This file is an implementation crosswalk, not proof that an unavailable external competition brief has been matched line-by-line.

## 1. RelayX HTTP API

### Health and tenant

| Method | Exact path | Status / use |
|---|---|---|
| `GET` | `/health/live` | Implemented liveness check |
| `GET` | `/health/ready` | Implemented readiness check; checks database availability |
| `GET` | `/api/v1/tenants/self` | Implemented authenticated tenant self-read |

### Customer web-chat

All paths below are under `/api/v1/customer`. The persistent router is opt-in non-production and is not mounted as a public production customer service.

| Method | Exact path |
|---|---|
| `POST` | `/api/v1/customer/session/exchange` |
| `GET` | `/api/v1/customer/session` |
| `POST` | `/api/v1/customer/session/csrf/rotate` |
| `GET` | `/api/v1/customer/conversation` |
| `POST` | `/api/v1/customer/conversation/messages` |
| `POST` | `/api/v1/customer/conversation/messages/{message_id}/render-ack` |
| `POST` | `/api/v1/customer/conversation/proposals/{proposal_id}/confirm` |
| `GET` | `/api/v1/customer/pincodes/{pin}` |

Important state names remain exact and distinct: `QUEUED`, `AVAILABLE`, `DISPLAYED`, `CONFIRMED`, `STOP`. `QUEUED` is accepted durable inbound work; `DISPLAYED` is a web-chat render acknowledgement; neither is a carrier delivery receipt.

### Operations API

All paths below are under `/api/v1/ops`.

| Method | Exact path | Status |
|---|---|---|
| `GET` | `/api/v1/ops/brands` | Implemented |
| `GET` | `/api/v1/ops/brands/{brand_id}` | Implemented |
| `GET` | `/api/v1/ops/conversations` | Partial conversation directory |
| `GET` | `/api/v1/ops/metrics` | Partial metrics projection |
| `GET` | `/api/v1/ops/conversations/{conversation_id}` | Partial bounded detail projection |
| `GET` | `/api/v1/ops/conversations/{conversation_id}/timeline` | Partial timeline projection |
| `POST` | `/api/v1/ops/conversations/{conversation_id}/takeover` | Implemented with verified permission + Idempotency-Key |
| `POST` | `/api/v1/ops/conversations/{conversation_id}/release` | Implemented with verified permission + Idempotency-Key |

Do not substitute older proposed paths `/api/v1/ops/dashboard` or `/api/v1/ops/queue`; those are not the current endpoints. The current conversation-list search does not support AWB, customer name, phone or address search.

### Evaluation API

The evaluation router is an opt-in, non-production surface. It must not be represented as the production customer-chat API. Confirm the exact currently mounted route family and feature flags in `backend/app/api/routes/evaluation.py` and `backend/app/main.py` before using it in a judge script.

## 2. Delhivery TMS sandbox/API contract

The exact endpoint strings retained in the repository TMS contract include:

| Method | Exact path | Purpose |
|---|---|---|
| `POST` | `/v1/sandbox/tenants` | Sandbox tenant provisioning |
| `POST` | `/v1/sandbox/ndr` | Create a synthetic NDR for testing |
| `GET` | `/v1/ndr?status=open&page=1&per_page=50` | Open NDR feed |
| `GET` | `/v1/ndr?status=closed&page=1&per_page=50` | Closed NDR feed |
| `GET` | `/v1/ndr?awb={awb}` | NDR lookup by AWB |
| `GET` | `/v1/shipments/{awb}` | Shipment snapshot / state |
| `GET` | `/v1/pincodes/{pincode}` | Pincode validity/serviceability |
| `POST` | `/v1/shipments/{awb}/reattempt` | Reattempt write |
| `POST` | `/v1/shipments/{awb}/address` | Address write |
| `POST` | `/v1/shipments/{awb}/payment-mode` | COD-to-prepaid write |
| `POST` | `/v1/shipments/{awb}/rto` | RTO write |
| `POST` | `/v1/shipments/{awb}/opt-out` | TMS opt-out write |
| `POST` | `/v1/webhooks` | Sandbox webhook registration |

The exact query strings above document contract examples; pagination values are parameters, not literal shipment data. All TMS writes require the same immutable `Idempotency-Key` for replay of the same logical operation and payload. Ambiguous writes are not blindly retried.

## 3. Source-level adapter/tool names

These are the exact current Python adapter method names. They are not exposed as arbitrary LLM tools.

**Read-only adapter:** `backend/app/integrations/tms/client.py`

- `TmsClient.get_ndr_page`
- `TmsClient.iter_ndr_records`
- `TmsClient.get_shipment`
- `TmsClient.get_pincode`

**Separate, gated one-shot write adapter:** `backend/app/integrations/tms/write_client.py`

- `TmsWriteClient.schedule_reattempt`
- `TmsWriteClient.correct_address`
- `TmsWriteClient.convert_to_prepaid`
- `TmsWriteClient.confirm_rto`
- `TmsWriteClient.record_opt_out`

The read client deliberately exposes no POST/PUT/PATCH/DELETE method. The write adapter requires a trusted write-control snapshot and immutable idempotency key; the local judge demo does not invoke it.

**Bounded local demo command names:**

- `python -m app.cli.seed_demo_data`
- `python -m app.cli.run_demo_once`
- `python -m app.cli.issue_demo_operator_token`

**Provider composition candidate (not merged/active on main):**

- `python -m app.cli.check_llm` — synthetic-only connectivity probe proposed in Draft PR #209. Do not claim a real provider connection until an approved credential and an actual synthetic probe are run and recorded.

## 4. Exact-brief compliance limitation

The source repository contains the Pilot Pack TMS specification and the implemented API contract, but the original unlocked competition brief with its complete endpoint/tool-name checklist and unlock timestamp was not found in the connected file library. Therefore:

- The endpoint and method names above are preserved exactly as recorded in current source/contract docs.
- This crosswalk is suitable for a source-backed submission review.
- **Do not mark “matches the original brief exactly” as verified** until the actual unlocked brief is compared line-by-line. Do not rename or alias routes to guess at a missing list.
