# RelayX local judge demo

This is a **local, synthetic-data demonstration MVP**, not a production deployment or a claim that the full delivery-recovery problem is complete.

## What the demo proves

- A synthetic NDR shipment and one-time customer link are seeded into PostgreSQL 16.
- The customer uses the real cookie-backed RelayX web-chat API: one-time link exchange, CSRF, idempotent inbound messages, persisted conversation, render acknowledgement, proposal preview and explicit confirmation.
- Customer turns are processed only when an operator manually invokes the bounded one-shot CLI. The command exits after at most 10 turns by default (hard maximum 25).
- The one-shot command publishes at most 25 web-chat messages by default (hard maximum 100) into RelayX's database read model. It does not call an external delivery provider.
- A proposal becomes a durable Action/Outbox only after the customer explicitly confirms it.
- The Ops UI reads the same tenant-scoped PostgreSQL records and supports authenticated conversation lookup, timeline review and human takeover/release.
- STOP uses the real customer-wide suppression path and rejects subsequent inbound messages.

The seeded shipment and customer are synthetic. No actual AWB, phone number or customer address is stored.

## What is intentionally not simulated as success

- TMS reads and writes are not performed by this demo.
- An explicit customer confirmation is not a TMS acceptance.
- Action/Outbox state remains pending or moves to human review until authoritative TMS evidence exists.
- No shipment is labelled Resolved or Rescued on the strength of customer confirmation or a mock executor.
- No external LLM, SMS, WhatsApp, email or voice provider is invoked.
- The strict deterministic reattempt parser accepts the structured command shown in the initial greeting. When no deterministic interpretation is available, the interpreter has no provider attached and the turn fails closed to human review.
- There is no demo worker service, scheduler, background loop or automatic restart. Each processing batch is a separate, manually invoked process that exits.

## Requirements

- Docker Desktop / Docker Compose v2 with PostgreSQL 16 image access.
- Python 3.11+ for generating local environment files.
- Node.js 20+ and npm for the frontend.

## Start the isolated local profile

From the repository root:

~~~bash
python scripts/prepare_demo_env.py
docker compose --env-file .env.demo up --build -d api
~~~

Compose starts only PostgreSQL, the one-shot migration dependency and the API. It does not start a customer worker or scheduler.

The environment generator creates .env.demo and frontend/.env.local with random, purpose-separated local keys. Both files are ignored by Git. It refuses to overwrite either file.

## Seed a case and publish its welcome message

~~~bash
# English (default)
docker compose --env-file .env.demo exec api python -m app.cli.seed_demo_data

# Hinglish, Hindi script, or Tamil script
docker compose --env-file .env.demo exec api python -m app.cli.seed_demo_data --language hinglish
docker compose --env-file .env.demo exec api python -m app.cli.seed_demo_data --language hi
docker compose --env-file .env.demo exec api python -m app.cli.seed_demo_data --language ta

# Manually publish the queued welcome message; this process exits.
docker compose --env-file .env.demo exec api python -m app.cli.run_demo_once
~~~

The seed command prints a conversation UUID, language, suggested command date and one-time customer URL. Keep that URL local and open it once in a private/incognito browser window. The grant is consumed when the session is exchanged. Each language link gets its own conversation; all cases share one synthetic demo customer so STOP remains customer-wide.

## Customer chat and one-shot processing

After the customer submits a message, open a terminal at the repository root and explicitly invoke one bounded batch:

~~~bash
docker compose --env-file .env.demo exec api python -m app.cli.run_demo_once
~~~

Refresh customer chat to see the deterministic reply or proposal. The command processes up to 10 turns and publishes up to 25 web-chat messages, then exits. No background process remains. Repeat the command only after another deliberate customer action.

To lower or raise the per-invocation caps within the hard bounds:

~~~bash
docker compose --env-file .env.demo exec api python -m app.cli.run_demo_once --max-turns 5 --publish-limit 10
~~~

## Operations session

Issue the short-lived demo operator token:

~~~bash
docker compose --env-file .env.demo exec api python -m app.cli.issue_demo_operator_token
~~~

Paste the printed token into **Operations → Connect session**. It is tenant-bound, expires within 15 minutes and is accepted only by the explicitly enabled local demo verifier for the configured demo tenant. It is held in browser memory only.

Start the frontend in a second terminal:

~~~bash
cd frontend
npm ci
npm run dev
~~~

Open http://localhost:3000. Use **Customer chat** for the one-time link and **Operations** for the authenticated dashboard and queue.

## Suggested judge walkthrough

1. Open the one-time customer link in a private browser window. Show the welcome message and synthetic NDR context.
2. Reply with the exact command printed in the welcome message, using its language-specific slot word. Examples (replace the example date with the actual suggested date): English REATTEMPT 2026-12-28 afternoon; Hinglish REATTEMPT 2026-12-28 dopahar; Hindi REATTEMPT 2026-12-28 दोपहर; Tamil REATTEMPT 2026-12-28 மதியம்.
3. Manually invoke run_demo_once once. Refresh chat and show the proposed reattempt slot. Explain that interpretation is not authorization.
4. Explicitly confirm the proposal. Show the customer confirmation and durable Action/Outbox record in Ops. The Action remains pending/unverified; the external TMS write is disabled, so no TMS acceptance or rescue is claimed.
5. Send STOP in a fresh seeded customer conversation, manually invoke run_demo_once, then attempt another message. The API must reject the new message and preserve customer-wide suppression.
6. In Ops, open the conversation by its UUID, inspect the append-only timeline, then demonstrate takeover and release with the authenticated demo operator token.

For repeatable runs, seed another case with the command above. Each seed creates a fresh one-time grant and conversation under the same synthetic demo customer. STOP is customer-wide and permanent for that synthetic customer; use a newly prepared demo database if you need to replay the STOP scenario from a clean state.

## Shutdown and reset

Stop containers but keep the local database:

~~~bash
docker compose --env-file .env.demo down
~~~

Delete the local synthetic database volume only when you explicitly want a clean reset:

~~~bash
docker compose --env-file .env.demo down -v
~~~

Do not commit .env.demo, frontend/.env.local, one-time grant links or issued operator tokens.

## Scope boundary

This profile is intended for a judge walkthrough on localhost only. It is a local manual demonstration of the persisted web-chat and Operations flows, not the approved production M2 worker/scheduler architecture. The demo does not complete TMS Experiment A, privacy-approved model benchmarking, production deployment, or the remaining M0–M10 release gates.
