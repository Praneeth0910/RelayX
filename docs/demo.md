# RelayX local judge demo

This is a **local, synthetic-data demonstration MVP**, not a production deployment or a claim that the complete Dellivery problem statement is finished.

## What the demo proves

- A synthetic NDR shipment and one-time customer link are seeded into PostgreSQL 16.
- The customer uses the real cookie-backed RelayX web-chat API: link exchange, CSRF, inbound-message idempotency, persisted conversation, render acknowledgement, proposal preview and explicit confirmation.
- A local demo worker uses the deterministic reattempt parser only. It makes no LLM/provider call.
- The proposal becomes a durable Action/Outbox only after the customer explicitly confirms it.
- The Ops UI reads the same tenant-scoped PostgreSQL records and supports authenticated conversation lookup, timeline review and human takeover/release.
- STOP uses the real customer-wide suppression path.

The seeded shipment and customer are synthetic. No actual AWB, phone number or customer address is stored. The demo worker publishes web-chat responses into RelayX's database read model; it does not call SMS, WhatsApp or another messaging provider.

## What is intentionally not simulated as success

- TMS reads and writes are not performed by this demo.
- An explicit customer confirmation is not a TMS acceptance.
- Action/Outbox state remains pending or moves to human review until authoritative TMS evidence exists.
- No shipment is labelled Resolved or Rescued on the strength of a mock executor.
- No external LLM, SMS, WhatsApp, email or voice provider is invoked.
- The strict deterministic reattempt parser accepts the structured command shown in the initial greeting. Other text that cannot be deterministically interpreted is escalated to human review.

## Requirements

- Docker Desktop / Docker Compose v2 with PostgreSQL 16 image access.
- Python 3.11+ for generating local environment files.
- Node.js 20+ and npm for the frontend.

## Start the isolated local profile

From the repository root:

~~~bash
python scripts/prepare_demo_env.py
docker compose --env-file .env.demo --profile demo up --build -d
~~~

The environment generator creates .env.demo and frontend/.env.local with random, purpose-separated local keys. Both files are ignored by Git. It refuses to overwrite either file.

Seed a fresh synthetic case and its one-time link:

~~~bash
# English (default)
docker compose --env-file .env.demo exec api python -m app.cli.seed_demo_data

# Hinglish, Hindi script, or Tamil script
docker compose --env-file .env.demo exec api python -m app.cli.seed_demo_data --language hinglish
docker compose --env-file .env.demo exec api python -m app.cli.seed_demo_data --language hi
docker compose --env-file .env.demo exec api python -m app.cli.seed_demo_data --language ta
~~~

The command prints a conversation UUID, language, and one-time customer URL. Keep that URL local and open it once in a private/incognito browser window. The grant is consumed when the session is exchanged. Each language link gets its own conversation; all cases share one synthetic demo customer so STOP remains customer-wide.

Issue the short-lived demo operator token:

~~~bash
docker compose --env-file .env.demo exec api python -m app.cli.issue_demo_operator_token
~~~

Paste the printed token into **Operations → Connect session**. It expires after 15 minutes and is accepted only by the explicitly enabled local demo verifier for the configured demo tenant. It is held in browser memory only.

Start the frontend in a second terminal:

~~~bash
cd frontend
npm ci
npm run dev
~~~

Open http://localhost:3000. Use **Customer chat** for the one-time link and **Operations** for the authenticated dashboard and queue.

## Suggested judge walkthrough

1. Open the one-time customer link in a private browser window. Show the welcome message and the synthetic NDR context.
2. Reply with the exact command printed in the welcome message, using its language-specific slot word. Examples (replace the example date with the actual suggested date in your greeting): English `REATTEMPT 2026-12-28 afternoon`; Hinglish `REATTEMPT 2026-12-28 dopahar`; Hindi `REATTEMPT 2026-12-28 दोपहर`; Tamil `REATTEMPT 2026-12-28 மதியம்`.
3. Wait for the local deterministic worker to process the message. Show the proposed reattempt slot and explain that interpretation is not authorization.
4. Explicitly confirm the proposal. Show the customer confirmation and the durable Action/Outbox record in Ops. Explain that the external TMS write is disabled, so no TMS acceptance or rescue is claimed.
5. Send STOP in a fresh seeded customer conversation to demonstrate permanent customer-wide suppression and the no-post-STOP boundary.
6. In Ops, open the conversation by its UUID, inspect the append-only timeline, then demonstrate takeover and release with the authenticated demo operator token.

For repeatable runs, seed another case with the command above. Each seed creates a fresh one-time grant and conversation under the same synthetic demo customer. STOP is customer-wide and permanent for that synthetic customer; use a newly prepared demo database if you need to replay the STOP scenario from a clean state.

## Shutdown and reset

Stop the containers but keep the local database:

~~~bash
docker compose --env-file .env.demo --profile demo down
~~~

Delete the local synthetic database volume only when you explicitly want a clean reset:

~~~bash
docker compose --env-file .env.demo --profile demo down -v
~~~

Do not commit .env.demo, frontend/.env.local, one-time grant links or issued operator tokens.

## Scope boundary

This profile is intended for a judge walkthrough on localhost only. The worker is a bounded local demo loop, not the approved production M2 worker/scheduler architecture. The demo does not complete the full TMS Experiment A, privacy-approved model benchmark, production deployment, or the remaining M0–M10 release gates.
