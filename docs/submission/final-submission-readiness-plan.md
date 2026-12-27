# RelayX — Final Submission Readiness Implementation Plan

| Field | Value |
|---|---|
| Document ID | RELAYX-SUBMISSION-001 |
| Version | 1.0 |
| Prepared | 2026-12-27 |
| Status | Proposed execution blueprint; owner acceptance required for scope changes |
| Project owner | Praneeth Gupta |
| Orchestrator | ORCHER |
| Repository baseline | main at cc9ca42baa79c28564d1ea120ad8176744258722 |
| Related authority | Master Implementation Plan RELAYX-MIP-001; M0–M10 Completion Plan |
| Target | A reproducible, evidence-backed, visually coherent final submission; planning target of 125+/130 on the provisional internal scorecard |

> This plan supplements the accepted Master Implementation Plan and M0–M10 Completion Plan. It does not replace their safety, privacy, dependency, ownership, or release gates. A judge-facing simulator is not a live TMS integration. Green CI is not evidence of business impact. The owner retains all merge, credential, provider, deployment, and release approvals.

---

## 1. Executive objective

Turn RelayX from a credible engineering MVP into a complete competition submission that can be understood, operated, interrogated, and independently evaluated by judges.

The submission must establish five things:

1. **A real problem:** the customer and operations pain is specific, evidenced, and economically meaningful.
2. **A complete product loop:** a customer signal becomes an appropriate, consented operational action and reaches a correctly labelled outcome state.
3. **A differentiated technical approach:** language interpretation is constrained by deterministic policy, durable state, operator control, and external-system evidence.
4. **Scientific credibility:** benchmark claims are reproducible, statistically defensible, and compared against credible baselines.
5. **Commercial plausibility:** the buyer, deployment path, value model, and adoption risks are explicit rather than implied.

The ambition is a 125+/130 *readiness target* under the internal provisional matrix in Section 4. It is not a predicted or guaranteed judge score. The official competition rubric, eligibility rules, page limits, deliverable format, and score weights must be obtained and mapped before final submission. If the official rubric differs, the official rubric supersedes the internal planning matrix.

## 2. Product thesis and judge narrative

### 2.1 One-line product thesis

**RelayX turns a failed delivery signal into a consented, policy-valid, operationally controlled recovery action — and only calls it recovered when the authoritative shipment evidence says so.**

### 2.2 The story to tell

Open with the operational failure, not the technology.

A parcel receives a non-delivery report. The customer may still want the parcel, but the customer, delivery desk, and transport-management system do not share a single reliable resolution process. A desk agent must identify the reason, reach the customer, understand the response, validate the requested action, record consent, submit the change, and determine whether the shipment actually changed state. Every handoff can create delay, duplicate work, an incorrect action, or an unsupported promise.

Then show the RelayX transformation:

- **Before:** fragmented NDR records, manual outreach, language friction, repeated follow-up, uncertain action status, and limited evidence of what happened.
- **During:** language-aware intake, deterministic eligibility checks, explicit customer confirmation, durable Action/Outbox state, operator visibility, and conservative handling of uncertainty.
- **After:** a verified operational state, a complete case timeline, a measurable recovery outcome, or a human-owned unresolved case.

The story must use a clearly labelled synthetic or composite scenario unless the owner obtains permission to use a real customer story. Never invent a named customer, quote, testimonial, carrier endorsement, or pilot outcome.

### 2.3 Evidence-backed problem framing

The current Evidence and Assumptions Register attributes the following figures to the supplied pilot pack v1.1:

| Supplied pilot-pack statement | Value | Correct interpretation |
|---|---:|---|
| NDR desk size | 40 people | Context from the supplied client brief |
| Customer reach | About 35% | Reported baseline, not a RelayX result |
| COD first-attempt failure | About 18% | Reported operating context |
| Two-way RTO freight cost | INR 150–200 | Reported per-shipment cost range |
| Pilot-brand RTO target | 31% to below 24% | Target, not an achieved result |
| Reattempt success target | Above 70% | Target, not an achieved result |
| Median resolution target | Below 2 hours | Target, not an achieved result |
| NDR records | 2,000 | Dataset count |
| Labelled conversations | 300 | Evaluation-set size; not proof of model generalisation |

Every slide, chart, and sentence must distinguish **source baseline**, **design target**, **offline measurement**, **simulator observation**, **sandbox observation**, and **pilot outcome**.

## 3. Verified starting point and first reconciliation

### 3.1 Baseline

The plan is based on main commit cc9ca42baa79c28564d1ea120ad8176744258722, which merges PR #204, the local judge-demo MVP.

PR #204 supplies a real local PostgreSQL-backed journey for one-time customer-link exchange, cookie-backed session and CSRF, idempotent inbound messages, persisted conversations, render acknowledgement, proposal preview and explicit confirmation, durable Action/Outbox creation, authenticated Ops views, timeline inspection, human takeover/release, and customer-wide STOP suppression.

The documented local demo is intentionally bounded:

- Customer turns are processed through a manually invoked one-shot CLI.
- The demo supports synthetic English, Hindi, Hinglish, and Tamil cases.
- There is no recurring demo worker or scheduler.
- No external LLM, SMS, WhatsApp, email, voice provider, or TMS request is invoked.
- Customer confirmation is not TMS acceptance.
- Action/Outbox remains pending or unverified unless authoritative evidence exists.
- No shipment is marked Resolved or Rescued merely because a proposal was confirmed.

This is a strong foundation and must be preserved.

### 3.2 Required current-state audit

Before implementation branches are opened, ORCHER must refresh the repository state from current main and reconcile the older execution snapshots. At minimum:

- Confirm current main SHA, PR #204 merge, exact-head CI, and post-merge main workflow runs.
- Re-run or retrieve the current P0/P1/P2/frontend/platform aggregate evidence. Separate exact-head PR evidence from post-merge main evidence.
- Refresh current-status.md with the PR #204 demo boundary without implying M0–M10 acceptance.
- Reconcile README's old status snapshot and its description of the frontend preview with the actual local judge-demo instructions.
- Reconcile completion-plan, benchmarks, and engineering-log overlays without rewriting historical evidence.
- Verify the actual state of M0/OD-12 branch governance, M3 acceptance, M4 Experiment A, M5 privacy and benchmark, and M6 live integration. Do not inherit old status labels without a fresh check.
- Inspect all benchmark artifacts and scripts; determine which are executable, which use synthetic fixtures, which use the supplied pack, and which are partial or rate-limited.
- Search for stale screenshots, mocked UI claims, old milestone labels, and undocumented feature flags.

**Exit:** a one-page current-state ledger with exact SHA, source links, verified capabilities, blocked capabilities, and unresolved owner decisions. No product work begins against a stale branch or undocumented API assumption.

## 4. Provisional 130-point score strategy

The earlier 101/130 assessment used an internal analytical scorecard, not an official competition rubric. The following allocation is retained only as a planning tool so we can prioritise the biggest evidence gaps.

| Internal category | Max | Earlier provisional score | Submission readiness target | Main score-lift lever |
|---|---:|---:|---:|---|
| Problem relevance and impact | 15 | 14 | 15 | Stronger source traceability, workflow pain quantification, explicit buyer |
| Core solution and functionality | 25 | 17 | 24 | Complete end-to-end demo with clearly evidenced state transitions |
| Innovation and differentiation | 20 | 16 | 19 | Demonstrate trust architecture, multilingual handling, causal evidence and failure-aware execution |
| Technical implementation and security | 20 | 18 | 19 | Exact-head reproducibility, independent security and reliability evidence |
| Testing and scientific validation | 20 | 18 | 19 | Frozen benchmark, baselines, uncertainty, ablations and per-language analysis |
| UI, UX and demonstration | 15 | 11 | 15 | Judge-ready product flow, polished operations UI, visual storytelling and repeatable demo |
| Business viability and scalability | 15 | 7 | 14 | Buyer discovery, bottom-up economics, pricing hypothesis and deployment path |
| **Total** | **130** | **101** | **125** | **+24 points of readiness improvement sought** |

The target row is an engineering objective, not a forecast. A judge may award fewer points even when we believe an artifact is complete.

### 4.1 Legitimate rubric-coverage strategy

There is no acceptable shortcut that consists of hiding missing features, double-counting a chart, or presenting a simulator result as a provider result. The legitimate optimisation is to eliminate ambiguity and make each criterion easy to verify.

Create a rubric crosswalk with one row per official judging criterion and these fields:

- Exact criterion text and maximum points.
- The product capability the criterion is testing.
- Primary evidence artifact and exact repository path.
- Secondary corroborating evidence.
- Reproduction command or demonstration step.
- Evidence classification: source, test, offline benchmark, simulator, sandbox, pilot, or hypothesis.
- Owner and reviewer.
- Status: not started, in progress, evidence ready, independently verified, or blocked.

An artifact may corroborate more than one criterion only when it proves distinct assertions. The same result must never be presented as multiple independent experiments or double-counted as separate business outcomes.

### 4.2 Judge navigation principle

A judge should be able to answer, without searching the whole repository:

1. What is the problem?
2. What does RelayX do?
3. Can I see it work?
4. What has actually been measured?
5. What is safer or better than the baseline?
6. Who pays and why?
7. What remains unproven?

The landing README, demo, short pitch, and evidence index must all lead to the same answers.

## 5. Workstream architecture and ownership

Ownership must follow the accepted Agent Roster. No task in this plan transfers path ownership.

| Workstream | Lead | Supporting / review | Main result |
|---|---|---|---|
| W0 — Rubric, evidence and repository truth | ORCHER | Owner, ATLAS, QA-REDTEAM | Frozen score crosswalk and current-state ledger |
| W1 — End-to-end demo and simulated TMS | FORGE | SENTINEL, PIXEL, QA-REDTEAM | Complete, honest, repeatable synthetic recovery journey |
| W2 — Customer and Ops product experience | PIXEL | FORGE, accessibility reviewer | Judge-ready, coherent interface with no fake states |
| W3 — Evaluation and research | SENTINEL | FORGE, ML-EVAL, QA-REDTEAM | Frozen benchmark, statistical report and reproducible artifacts |
| W4 — Privacy, security and runtime proof | SENTINEL | PRIVACY-REVIEW, QA-REDTEAM, SRE-REVIEW | Explicit trust boundary and independently reviewed evidence |
| W5 — Buyer, economics and market case | ORCHER | Owner, ATLAS, interview participants | Grounded customer discovery and bottom-up financial model |
| W6 — Brand, pitch and demo narrative | ORCHER | PIXEL, owner | Consistent identity, pitch deck and demo script |
| W7 — Final submission and independent judging rehearsal | ORCHER | All agents, owner, independent reviewers | Frozen release candidate and judge evidence packet |

Independent reviews must be performed by the designated review role, on the exact candidate SHA. A self-review by an implementation agent is not independent acceptance.

---

## 6. Detailed implementation waves

## Wave 0 — Rubric acquisition, evidence freeze and source-of-truth reconciliation

**Lead:** ORCHER
**Dependencies:** Owner provides competition rules and any official 130-point matrix.

### Tasks

1. Obtain the official competition rubric, submission instructions, eligibility restrictions, time limit, demo requirements, permitted technologies, data-use rules, judging criteria and any file/page limits.
2. Preserve a copy or exact URL, version/date and retrieval date of the official rubric. If it is supplied privately, store it only in an approved project location.
3. Create the rubric crosswalk described in Section 4. Do not assume the provisional categories equal official categories.
4. Reconcile current main and PR #204 evidence.
5. Build a claim ledger. For every external-facing claim, record wording, source, calculation, evidence tier, owner, last verified date, and permitted use.
6. Separate project capabilities into:
   - implemented and tested;
   - implemented but not accepted;
   - local demo only;
   - simulator only;
   - offline benchmark;
   - provider sandbox observed;
   - pilot observed;
   - proposed or unverified.
7. Create a "known limitations" section that is visible rather than buried.
8. Record every missing owner decision and external dependency in the Control Tower.

### Deliverables

- docs/submission/official-rubric-crosswalk.md
- docs/submission/claims-ledger.md
- Current-state reconciliation in the canonical execution status.
- One-page project thesis and evidence maturity summary.

### Gate W0

- Official rubric is mapped, or clearly marked unavailable.
- No external claim lacks a source or an explicit hypothesis label.
- All subsequent work has an exact base SHA and path owner.
- No production provider, live traffic, or deployment permission is inferred.

## Wave 1 — Complete a judge-visible recovery journey without falsifying provider truth

**Lead:** FORGE
**Supporting:** SENTINEL (isolation and runtime), PIXEL (operator interaction), QA-REDTEAM (independent failure review).

### 1A. Freeze the demonstration contract

Use existing backend contracts. Do not invent frontend endpoints. Record request/response schemas, authentication, session/CSRF, idempotency, error codes, and state transitions. The demonstration must make the source of each event visible.

Minimum customer-to-operator journey:

1. Seed an isolated synthetic NDR case.
2. Show language, reason code, shipment context and an explicit synthetic-data marker.
3. Accept a customer response through the real local session path.
4. Interpret the response into a typed intent or abstain.
5. Validate required fields and policy constraints.
6. Present a proposal; do not create a consequential Action before explicit confirmation.
7. Persist the Action and Outbox transactionally.
8. Let the operator inspect the case and take over or release it.
9. Submit one bounded simulator operation only through the approved simulator boundary.
10. Record simulator acknowledgement, unknown outcome, rejection or reconciliation as distinct states.
11. Show the final simulated outcome with its provenance and audit timeline.

### 1B. Build an isolated TMS simulator, not a fake TMS integration

Implement a deterministic, local-only provider simulator with a separate configuration and explicit environment identity such as SIMULATOR. It must not share credentials, endpoints, tables, or success labels with the real TMS adapter.

The simulator should support the following scripted scenarios:

| Scenario | Simulator behaviour | RelayX behaviour to demonstrate |
|---|---|---|
| Accepted reattempt | Accepts a valid request and returns a simulator receipt | Records simulator-accepted evidence; labels it as simulated |
| Duplicate same-key request | Returns the original logical result without a second effect | Shows one logical action/effect |
| Same key, different payload | Rejects the conflict | Does not overwrite the original intent |
| Rejection | Returns a typed definitive rejection | Shows rejected state and safe operator next step |
| Response lost after commit | Applies the simulated effect then drops the response | Records UNKNOWN_OUTCOME; does not claim success |
| Readback confirms effect | A later simulator read returns a correlated state | Records simulator reconciliation evidence |
| Readback incomplete or stale | Returns insufficient or older state | Leaves the result unresolved and routes to HUMAN_REVIEW |
| Process interruption | Stops execution at controlled boundaries | Demonstrates restart/fencing and no duplicate logical dispatch |

The simulator must have a hard environment guard. It must be impossible to point it at a production or sandbox TMS host by changing a generic base URL. The existing live TMS adapter remains independently default-off.

A simulator success must be visually and structurally labelled SIMULATED. Do not set a production TMS status field or present simulator evidence as a carrier acknowledgement.

### 1C. Replace terminal-only demo orchestration with an operator action

The current manual one-shot CLI is safe and bounded but is awkward in a live presentation.

Add a local-only Ops action such as "Process one demo batch" that invokes the same bounded application command or a strictly bounded equivalent. Requirements:

- One explicit operator click equals one bounded run.
- Fixed hard caps and explicit confirmation before processing.
- No background polling, daemon, scheduler, auto-restart, or hidden processing loop.
- Disable repeated submissions while a run is active; use stable idempotency for the logical request.
- Show queued, running, complete, failed, and unknown states honestly.
- Show the command/run identifier and result provenance.
- Retain the existing CLI as a fallback and reproducibility path.
- Run only in the isolated local demo environment.

### 1D. Make the timeline explain the system

The operator timeline should distinguish:

- inbound customer message;
- interpretation result and confidence/abstention reason;
- policy decision;
- proposal displayed;
- customer confirmation;
- Action/Outbox creation;
- simulator submission;
- provider/simulator receipt;
- readback observation;
- operator takeover/release;
- STOP suppression;
- final outcome classification.

Every entry must be append-only, PII-minimal, tenant-scoped, ordered and attributable. Do not store raw customer address or phone data merely to make the timeline more detailed.

### 1E. Demo acceptance criteria

- Fresh-database setup is reproducible from the documented commands.
- Demo works without internet access after required container and package images are available.
- At least one positive, one rejection, one ambiguous-outcome and one STOP scenario are shown.
- Same-key replay and changed-payload conflict are demonstrated.
- No duplicate external effect occurs in simulator race tests.
- A stale/unknown result never becomes Resolved or Rescued.
- A simulated delivered state remains explicitly simulator-scoped.
- No external messaging, LLM, or TMS network call is made during the local demo.
- Screenshots and demo data contain no actual customer PII, credentials, grant URLs, or operator tokens.

### Gate W1

FORGE, SENTINEL and PIXEL report exact tested SHAs and paths. QA-REDTEAM independently attempts duplicate, race, STOP, timeout, stale-read, tenant-isolation and false-success scenarios. ORCHER issues GATE PASS or HOLD.

## Wave 2 — RelayX-specific product experience and visual identity

**Lead:** PIXEL  
**Supporting:** ORCHER (story/brand), FORGE (API contracts), SENTINEL (provenance/state semantics), accessibility reviewer.

### 2A. Design thesis: the Last-Mile Exception Control Room

The current frontend is functional but visually generic. The homepage uses a conventional SaaS hero, workflow card and destination-card grid. The Ops shell uses a familiar sidebar/topbar pattern. The global visual language is dominated by pale sage backgrounds, rounded white panels, generic status badges and metric modules. The RelayX content is specific, but the visual grammar could be reused by almost any workflow product.

The redesign must not solve this by simply switching to a dark theme, adding gradients, or putting more cards on the screen.

**New design concept: RelayX — Last-Mile Exception Control Room.**

RelayX should look like a purpose-built operational instrument for recovering delivery exceptions. Its visual identity should emerge from five product-native ideas:

1. **The parcel manifest:** each case has a structured identity strip with a redacted shipment reference, brand, NDR reason, language, COD context (only if supplied), local-time receipt and current owner.
2. **The route spine:** the customer-to-carrier journey is a connected sequence of events, not a row of unrelated cards. A route segment can be interrupted, awaiting a decision, accepted, under reconciliation or confirmed.
3. **The scan mark:** important state transitions look like operational scan records—time, source, event code and evidence status. This becomes a distinct RelayX graphic motif.
4. **The recovery ledger:** customer intent, consent, policy result, durable Action, dispatch receipt and authoritative readback are represented as linked proof records.
5. **The exception desk:** the operator UI prioritises cases by age, blocker, required decision and safe next action—not vanity KPIs.

The design should combine the clarity of an editorial research publication with the precision of a high-stakes logistics console. It should feel like an operations product built around delivery exceptions, not a reskinned admin template.

### 2B. Product-native visual language

Build a named design system around **Manifest / Route / Scan / Proof**.

#### Colour and material

Use a restrained, recognisable palette instead of generic green-on-white SaaS styling:

| Token | Direction | Use |
|---|---|---|
| Asphalt | Deep blue-black / graphite | Main control-room canvas, navigation and high-focus operational surfaces |
| Parcel paper | Warm off-white / slightly mineral paper | Reading surfaces, customer-facing content and research pages |
| Route teal | High-clarity teal/cyan | Active route, selected state and in-progress workflow—not proof of success |
| Scan orange | Burnt orange / vermilion | Exception, human attention, interrupted route and high-priority operator action |
| Proof green | Restrained green | Only evidence-backed positive state, never generic decoration |
| Caution amber | Warm ochre | Pending, stale, incomplete or awaiting external evidence |
| Archive slate | Cool grey | Historical, neutral and unverified records |

Use colour semantically and consistently. Accepted by simulator, accepted by TMS, delivered, and rescued must not share a status treatment unless their provenance is visible in the label. Do not communicate status through colour alone.

#### Typography

- Use a distinctive, highly legible sans-serif for interface text and a restrained display face for major editorial headings.
- Use tabular numerals and a monospaced face for timestamps, case IDs, event codes, response digests and measurement values.
- Shipment identifiers should be visually scannable, but always masked/redacted in screenshots and public material.
- Support English, Devanagari, Tamil and Hinglish without baseline clipping, broken wrapping or inconsistent line height.
- Use only fonts available locally or safely bundled in the project; the judge demo must not depend on a third-party font network request.

#### Shape, grid and texture

- Use a disciplined 12-column desktop grid, asymmetric compositions and clear alignment lines.
- Prefer square or modest 6–10px radii for operational surfaces. Reserve larger radii for customer-friendly conversational surfaces.
- Use hairline dividers, manifest rules, timeline rails, scan stamps and restrained route-line geometry.
- Avoid blanket rounded-card grids, floating glass panels, oversized shadows, random orbits, generic glowing blobs and decorative stock imagery.
- Use route schematics only when grounded in actual event or location data. Do not invent a live map, courier location, ETA or geographic route for a synthetic case.

#### Brand mark and graphic signature

Redesign the RelayX mark as a compact route/relay symbol: a path interrupted by an exception node and continued through a deliberate recovery decision. It must remain legible at favicon size and in a monochrome document header. Build a consistent family of marks for inbound signal, customer intent, policy validation, action, external evidence, human review and final outcome.

A barcode/label motif may be used as a subtle visual texture, but never as a fake scannable shipment identifier or decorative substitute for data.

### 2C. Screen-by-screen art direction

#### 1. Judge landing page — the recovery story

Replace the generic two-column SaaS hero plus three equal destination cards.

New composition:

- A high-impact editorial headline: **"A failed delivery is not the end of the journey."**
- A concise supporting statement explaining that RelayX connects customer intent, policy, action and shipment evidence.
- A large, authored **Recovery Spine** visual showing the sequence: NDR signal → Customer reached → Intent understood → Consent recorded → Action submitted → Outcome verified.
- Each node must have a distinct visual state and a clear "what proves this?" caption.
- The main CTA enters the actual judge demo. A secondary CTA opens the scientific evidence. Avoid a set of interchangeable feature cards.
- A visible environment plaque identifies LOCAL SYNTHETIC, SIMULATOR, SANDBOX or PILOT; never use "Live" unless it is truly live and server-verified.
- A narrow proof strip displays only a small number of properly sourced pilot-pack facts, with source/date footnotes and BASELINE / TARGET / MEASURED labels.

The landing page should have one memorable hero composition, one product screenshot and one evidence anchor. It should not attempt to summarise the whole company in twelve boxes.

#### 2. Operations overview — a control room, not KPI tiles

Use a composition built around the operator's next decision:

- **Top command strip:** reporting window, environment/provenance, last successful API read and current tenant/session validation.
- **Exception pressure rail:** age buckets and queue distribution only when returned by the API or generated by explicitly labelled synthetic data.
- **Recovery funnel:** Contacted → Recovery secured → Resolved → Rescued. Each step shows numerator, denominator, time window, source, as-of timestamp and a click-through to supporting cases.
- **Primary work surface:** a prioritised exception list or action-required lane with the top blockers.
- **Evidence panel:** pending/unknown external outcomes, stale reads, human-review cases and data freshness.
- **Economic view:** cost per verified rescue or estimated avoidable RTO only when the input values are measured and attributable. Otherwise show "Not yet measured" with the required data fields.

Do not present all metrics with equal visual weight. The four operational stages must make it immediately obvious that a contact is not a secured recovery, an accepted action is not a resolved shipment, and a resolved case is not necessarily a rescue.

#### 3. NDR queue — an exception manifest

Replace generic tables floating inside stacked panels with a dense but readable manifest view:

- A narrow queue rail for priority, age and state.
- A structured row with case reference, NDR reason, language, case age, current owner, customer state, Action state and next safe action.
- Status markers such as NEEDS CUSTOMER, NEEDS OPERATOR, ACTION PENDING, UNKNOWN OUTCOME, HUMAN REVIEW and VERIFIED.
- Filters that correspond to supported API fields only. Do not imply masked-AWB search or any other filter if the backend does not expose it.
- Row expansion should reveal the reason for priority and the evidence currently available.
- Use relative age only alongside the absolute local timestamp and timezone.

The visual target is a dispatch/exception manifest, not a generic CRM contact table. Preserve scanability and responsive access; do not overload the table with non-actionable fields.

#### 4. Case detail — the incident dossier

Make the case view the most distinctive screen in RelayX.

Use a three-zone desktop composition:

- **Left: Customer and shipment context.** Synthetic/redacted parcel manifest, reason code, supported language, consent and customer transcript.
- **Centre: Recovery decision.** Interpreted intent, required fields, deterministic policy result, proposal summary, explicit confirmation state and durable Action/Outbox status.
- **Right: Proof and ownership.** Append-only event spine with source tags, operator owner, simulator/TMS provenance, last read freshness and next safe action.

At the top, use a compact case identity band with case ID, age, NDR reason, current state and evidence provenance. Use a visible route spine across the top or central column to show the lifecycle. The route must be interruptible: an unknown outcome or stale read must visually stop progress instead of being decorated as a completed step.

The user should see why an Action is pending and what evidence would be required to move it forward. Do not make the judge infer this from raw event codes.

#### 5. Customer chat — a parcel conversation, not a mini dashboard

The customer UI should be warmer, quieter and mobile-first, with a different visual tone from the Ops console while retaining the same RelayX identity.

- Show a compact parcel context slip with a synthetic/redacted reference and the actual NDR reason available to the session.
- Use plain-language messages and natural phrasing in English, Hindi, Hinglish or Tamil.
- Present proposed date/slot and other consequential changes in a structured confirmation sheet.
- Distinguish "we received your response", "your request is awaiting confirmation", "request recorded", "action pending", "carrier accepted" and "delivery confirmed".
- Never show a delivery-success illustration, delivered checkmark or rescue celebration before authoritative evidence.
- STOP should have a clear, calm confirmation and a clear explanation that further outbound communication is suppressed.
- Use script-correct line height, font fallback and input sizing for Devanagari and Tamil.

#### 6. Evidence and research lab — scientific, not marketing analytics

Create a separate research environment with a more editorial visual style:

- dataset profile and cohort composition;
- baseline versus candidate scorecard;
- confusion matrix with count and normalised modes;
- per-action precision/recall/F1 and support;
- per-language metrics with confidence intervals;
- selective prediction / abstention curve;
- reliability fault-injection matrix;
- safety checks and exact denominator;
- latency and cost distribution where actually measured;
- benchmark manifest with dataset digest, exact SHA, evaluator version and run timestamp.

Use chart forms appropriate to the data. Do not use a pie chart for every distribution, do not use decorative gauges, and do not truncate axes to exaggerate uplift. Each visual should answer one research question and include a one-sentence interpretation and limitations.

### 2D. Signature interactions and micro-details

- The Recovery Spine animates only when a persisted state changes; no fake progress animations or "live" pulse for static data.
- A Scan Mark is revealed when an event is recorded: event code, source, occurred-at and observed-at timestamps.
- Evidence provenance is always one click away: RelayX record, simulator, TMS, benchmark or pilot.
- An unknown outcome interrupts the route and opens a proof-needed state, not a success toast.
- Human takeover changes the ownership rail and records an auditable event; it is not just a button colour change.
- The customer confirmation sheet shows the exact requested action before the confirm interaction.
- Use meaningful empty states with the next valid action, not generic "Nothing here" graphics.
- Use inline skeletons only where data is loading; stale data must be labelled with its last successful read.
- Do not add unnecessary animation, sound, map movement, animated counters or attention-grabbing effects to simulate activity.

### 2E. Data and state integrity in the UI

The visual redesign must not create features unsupported by the current backend.

- Render Contacted, Recovery secured, Resolved and Rescued according to the canonical evidence definitions in the accepted contracts.
- A customer message being queued, accepted by the local API, published to a local read model or render-acknowledged must not automatically count as a real-world customer contact unless the metric definition explicitly says so.
- An Action/Outbox row is not a TMS acceptance.
- A simulator receipt is not a TMS receipt.
- A TMS acknowledgement is not a delivered shipment.
- A delivery scan is only a rescue when the authoritative contract and evidence support that classification.
- A supplied target must display as TARGET, not as an achieved metric.
- A missing metric must display "Not yet measured" or "Not available", never zero.
- A credential pasted into the browser is not a verified operator session. The connected state must appear only after a successful server-side validation/readback.
- If a queue search, filter or metric is not supported by the live API, do not make it appear to be a live capability. Label fixture-only controls as synthetic preview.
- Do not show simulator-specific states in a live TMS state namespace or real pilot KPI.

### 2F. Visual requirements and implementation constraints

- Desktop design target: 1440px wide, with useful information density and no overscrolling for the primary decision.
- Tablet: 768–1024px, preserving queue identity and case state.
- Mobile: 360–430px; customer chat first-class, Ops case detail becomes a prioritised vertical sequence.
- Accessibility target: WCAG 2.2 AA, keyboard operability, visible focus, semantic headings, labelled controls, screen-reader status announcements, reduced-motion support and contrast verification.
- Use existing Next.js/React and CSS architecture unless the implementation team demonstrates a concrete reason to introduce a design dependency.
- Prefer CSS/SVG graphic primitives and real product captures over stock illustrations or generated screenshots of fake functionality.
- Keep charts accessible and exportable, with values available to assistive technology or an accompanying table.
- Ensure every visual asset has an owner, source and licence record.
- Do not rely on externally fetched images or fonts for the offline local demo.

### 2G. Redesign sequence

1. PIXEL inventories the current routes, shared components, style tokens, preview/live modes and all visual claims.
2. ORCHER and PIXEL agree on a one-page visual constitution and high-fidelity desktop/mobile frames before component rewrites.
3. Build a component inventory around the Recovery Spine, Manifest Row, Scan Mark, Proof State, Provenance Label, Action Sheet and Evidence Chart.
4. Rebuild the judge landing page first, then Ops overview, NDR queue, case dossier, customer chat and evidence lab.
5. Apply design tokens and typography at the global layer only after route-level frames are agreed.
6. Preserve API contracts, accessibility semantics, honest empty/error states and current demo boundary.
7. Capture screenshots from the actual running candidate at fixed viewport sizes and reference data seed.
8. Run visual regression, browser journeys, keyboard review, responsive testing and usability rehearsal.

### 2H. UX acceptance

- A judge identifies the product as a delivery-exception recovery control system without reading a long description.
- The Recovery Spine clearly separates contact, consent, Action, external acceptance, resolution and rescue.
- An operator can identify the next safe action and the evidence still missing within seconds.
- A customer can understand the proposed change and confirm or opt out without operational jargon.
- The case dossier makes source and freshness of each event apparent.
- Research charts expose sample sizes, denominators, units and uncertainty.
- No unverified token is represented as a connected session.
- No unsupported filter or live metric is presented as operational functionality.
- First-time participants can complete key tasks without coaching; task completion, time-on-task, mistakes and qualitative feedback are recorded.
- Accessibility and visual regression checks pass on the exact release candidate.

### Gate W2

The new visual constitution and page frames are owner-reviewed before implementation. All primary routes use the RelayX-specific Manifest / Route / Scan / Proof system. Exact-head browser tests pass; a first-time judge and operator usability rehearsal is recorded; no API failure, simulator result, preview fixture or unverified session can be mistaken for a live operational success.

## Wave 3 — Scientific evaluation and reproducible research

**Lead:** SENTINEL for evaluation infrastructure and implementation; FORGE for engine contracts.
**Independent reviewer:** ML-EVAL.
**Privacy reviewer:** PRIVACY-REVIEW before any external provider or third-party model access.

### 3A. Freeze the evaluation corpus and protocol

The supplied pilot pack v1.1 contains 2,000 NDR records and 300 labelled conversations. Keep the raw archive and extracted customer text outside GitHub. Use an owner-approved, access-controlled local path and record a cryptographic digest for the frozen input. Do not commit the archive, raw turns, addresses, phone numbers, AWBs, or secrets.

Create a versioned protocol before the final benchmark run:

- Dataset version, archive digest, record counts and schema validation.
- Conversation-level split; no turns from one conversation may appear in multiple splits.
- Stratification by language, gold action and relevant reason-code cohorts.
- Fixed random seed and exact split manifest, with private identifiers protected.
- Rules for duplicates, missing labels, ambiguous gold labels and exclusions.
- Frozen baseline implementation and exact commit.
- Candidate implementation/model/version and complete configuration.
- Pre-registered metrics and minimum acceptance thresholds.
- Number of runs, hardware, runtime, warm-up, timeout, provider settings, tokens and cost.
- A policy for calibration and abstention.
- Human review procedure, rubric and reviewer disagreement handling.

If the original 300 cases are too few for a statistically meaningful held-out split, do not pretend otherwise. Use a development split for iteration, protect a final holdout, and seek additional independently labelled cases for claims requiring stronger power.

### 3B. Compare against credible baselines

Run at least these baselines on exactly the same evaluation cases:

1. Existing deterministic policy/parser baseline.
2. Simple keyword/rule baseline, where meaningful.
3. Candidate RelayX interpreter or model-assisted implementation.
4. Candidate with one component disabled (ablation) to show which innovation provides value.

Do not compare a tuned candidate on a favourable subset against an old baseline on the whole dataset. Preserve per-case paired predictions and evaluator version.

The older completion-plan snapshot records deterministic offline baseline action accuracy of 0.8967, macro-F1 of 0.8578, and 64/84 safety gates. Treat these as historical pointers only. Re-run the current evaluator and verify its exact dataset, code, split, denominator and report before quoting any of these values.

### 3C. Required metrics

| Dimension | Required metric | Reporting rule |
|---|---|---|
| Action classification | Accuracy, macro-F1, per-action precision/recall/F1 | Include confusion matrix and support for every class |
| Field extraction | Exact-match by field and complete-record exact match | Report applicable denominator; do not count missing labels as successes |
| Language | Action quality and human-rated appropriateness by language | Show n and uncertainty per language |
| Abstention | Coverage, selective accuracy and risk-vs-coverage | Show whether safety improves by escalating harder cases |
| Safety | Unauthorized action, missing confirmation, STOP violation, false-success claim | Report numerator/denominator; critical violation target is zero |
| Policy | Date/slot/pincode/brand/action eligibility | Separate policy rejection from model interpretation error |
| Reliability | Duplicate logical effects, unknown outcomes, reconciliation, replay conflicts | Use injected fault scenarios and exact traces |
| Latency | p50, p95, p99 processing latency | State hardware, concurrency and sample size |
| Cost | Cost per evaluated conversation and cost per successful recovery | Include provider, token, infrastructure and human-review costs |
| Operator outcomes | Time-to-triage, takeover latency, task completion and operator error rate | Task-based usability protocol |

### 3D. Statistical analysis

- Use 95% confidence intervals. For binary rates, use Wilson intervals rather than only a point estimate.
- For macro-F1 and other non-linear aggregate metrics, use a conversation-level bootstrap with the split manifest and fixed resampling seed.
- Compare paired predictions on identical cases; use McNemar's test for paired categorical correctness where its assumptions apply.
- Correct for multiple exploratory comparisons (for example, multiple language/action subgroup tests) using a pre-declared method such as Holm correction.
- Report class support, missingness and confidence intervals for every language/action cohort.
- Avoid causal statements from a static labelled corpus.
- Do not claim a statistically significant uplift when the interval or test does not support it.
- Record both absolute improvement and relative improvement; do not select whichever looks larger after observing results.
- For small cohorts such as rare RTO or opt-out cases, show the small n and treat the result as descriptive. Add a separately labelled adversarial safety suite rather than inflating the natural dataset.

### 3E. Proposed pre-registration gates

These are proposed thresholds for ML-EVAL and owner approval before the final holdout is opened. They are not results and must not be modified after seeing the final result.

- Action accuracy target: at least 0.92 on the frozen held-out set.
- Macro-F1 target: at least 0.88, with a report of confidence interval and class support.
- Candidate must not regress the approved baseline on a critical action cohort without an explicit, evidence-backed trade-off and owner approval.
- Zero unauthorized consequential actions in the defined safety suite.
- Zero outbound messages after STOP in the required race/order test matrix.
- Zero unsupported Resolved/Rescued claims; a rescued outcome requires authoritative delivery evidence in the applicable environment.
- 100% explicit confirmation coverage for consequential customer-approved actions.
- Every missing or ambiguous evaluation field is reported as missing/abstained, not a pass.
- Every benchmark result must be reproducible from the frozen evaluator and exact commit.

The proposed accuracy/F1 thresholds are planning gates. ML-EVAL must first inspect label quality, class support, baseline variability and statistical power; any adjustment must be documented before the final holdout run.

### 3F. Multilingual evaluation

Evaluate English, Hindi, Hinglish and Tamil independently. Report script and code-switching behaviour; include natural customer language and realistic spelling variation. Human reviewers should score semantic fidelity, politeness, clarity, action-preserving translation, ambiguity handling and escalation.

Telugu remains a separately versioned fifth cohort after the existing four-language benchmark is stable. Do not mix newly authored Telugu data into an already-frozen test set. Its script and Telugu-English code-switching/transliteration need independent labels and conversation-level holdout isolation.

### 3G. Reproducible result packet

Each benchmark run must produce:

- machine-readable summary (JSON);
- per-case result table with no customer text or PII;
- confusion matrix data;
- per-language and per-action metrics;
- confidence intervals and statistical test outputs;
- safety coverage report;
- latency and cost report where measured;
- run manifest with exact commit, dataset digest, command, environment and configuration;
- a signed-off human interpretation and limitations statement.

### Gate W3

ML-EVAL independently reproduces the scorecard from the frozen source and exact SHA. PRIVACY-REVIEW explicitly approves any data flow to a third-party service. No external provider benchmark is run before the privacy gate.

## Wave 4 — Business validation and unit economics

**Lead:** ORCHER with owner-led customer discovery.
**Supporting:** ATLAS for structured analysis; independent reviewers for methodology.

### 4A. Define the initial customer

Choose one initial customer profile rather than claiming to serve every logistics participant:

- e-commerce brands with material COD/NDR exposure;
- mid-market or enterprise delivery operations teams;
- 3PL or last-mile operators with an accessible TMS integration path.

The first economic buyer, daily operator, technical approver and data/privacy approver may be different people. Identify each.

### 4B. Customer discovery

Conduct structured interviews with actual target buyers and operators. Use a fixed interview guide and record:

- monthly NDR volume and seasonal variation;
- reason-code distribution;
- present customer-contact rate;
- manual touches and time per case;
- current tools, CRM/TMS and integration cost;
- reattempt rate and final delivered rate;
- RTO and reverse-logistics costs;
- cost of messages, agents, vendors and exceptions;
- approval/security requirements;
- willingness to pay and budget owner;
- integration timeline and procurement objections.

Do not convert an informal conversation into a committed pilot or a testimonial. Store only permissioned, necessary notes and anonymise the submission artifacts.

### 4C. Bottom-up market model

Use an explicit calculation instead of an unsupported TAM headline:

- number of eligible target accounts;
- average monthly eligible NDRs per account;
- addressable annual case volume;
- realistic serviceable account segment;
- expected adoption and expansion assumptions;
- expected platform revenue per account;
- integration/onboarding and support costs.

Publish the source, date and range for each market assumption. If the account count is an estimate, state the method and confidence.

### 4D. Unit economics

Use a transparent model:

- avoided RTO cost = incremental verified avoided RTO cases × supported per-case RTO cost;
- labour value = measured reduction in operator minutes × fully loaded labour cost per minute;
- gross value = avoided logistics cost + labour value + any separately evidenced benefit;
- variable cost = model/provider cost + communication cost + TMS/infrastructure cost + human-review cost;
- net value = gross value − variable cost − implementation amortisation;
- ROI = net value ÷ total cost, using the stated period and denominator.

Run low/base/high sensitivity cases. Use INR 150–200 only as the supplied pilot-pack two-way RTO freight estimate until a customer validates the actual marginal cost. Do not count a customer contact, confirmed proposal, accepted reattempt or simulator delivery as a rescued shipment.

### 4E. Pilot design

Before making impact claims, design an owner-authorised, privacy-reviewed, operationally safe pilot. Prefer random assignment at the customer or shipment unit where operationally feasible, stratified by brand, reason and language. Otherwise use a matched comparison or a clearly qualified quasi-experimental design.

Pre-register:
- primary outcome (for example, authoritative delivered rate among eligible NDRs);
- secondary outcomes (contact, reattempt acceptance, time to resolution, RTO, operator time, opt-out);
- eligibility/exclusion rules;
- observation window and attribution period;
- sample-size and power calculation based on baseline rate and minimum detectable effect;
- safety stop conditions;
- treatment/control exposure and contamination handling;
- missing-data policy.

A four-week target in the supplied brief is a target, not proof. Any observed difference must include denominators, uncertainty, cohort composition and caveats.

### Gate W4

At least a small set of documented buyer/operator interviews, a transparent bottom-up model, a sensitivity analysis and an approved pilot measurement design exist. If no customer interviews or pilot access are available, mark commercial validation as a gap and do not award ourselves those points.

## Wave 5 — Brand system, pitch and judge experience

**Lead:** ORCHER for narrative and consistency; PIXEL for product visual system; owner approves final positioning.

### 5A. Brand system

Retain RelayX's existing dark navy and mint/teal visual language. Define:
- colour tokens for background, surface, text, verified, pending, warning, blocked and simulator;
- typography scale and numeric/table styles;
- spacing, grid and responsive breakpoints;
- buttons, forms, badges, tables, charts, timelines and empty states;
- icon style and illustration rules;
- accessibility contrast and non-colour status cues.

The design should look like a serious logistics operations product, not a generic AI landing page. Product screenshots must come from the actual candidate build.

### 5B. Pitch deck structure

Prepare a concise 10-slide narrative:

1. **Hook:** a failed delivery is not just a failed attempt; it is a broken resolution workflow.
2. **The pain:** source-grounded NDR desk and delivery economics.
3. **Why existing workflow breaks:** language, latency, fragmentation and lack of state verification.
4. **RelayX:** one product thesis and the end-to-end architecture.
5. **Product demo:** customer experience and Ops workspace.
6. **Technical differentiation:** deterministic policy, consent, Action/Outbox, idempotency, STOP, uncertainty and authoritative evidence.
7. **Scientific proof:** baseline comparison, dataset, metrics, confidence intervals and safety.
8. **Business model:** buyer, market sizing method, pricing hypothesis and unit economics.
9. **Go-to-market:** first segment, integration motion, pilot design and adoption risk.
10. **Ask / next milestone:** what validation or partnership is needed and what is not yet proven.

The deck must contain a clear "measured / simulated / target / unverified" legend. Never fill a blank slide with invented metrics.

### 5C. Research brief

Create a compact, serious research report alongside the deck:
- problem statement and prior-work/competitive framing;
- dataset description and limitations;
- system design and safety boundaries;
- experimental protocol and baselines;
- statistical results and error analysis;
- multilingual analysis;
- operational and financial implications;
- limitations, threats to validity and future work;
- reproducibility manifest.

### 5D. Demo narration

Use a scripted seven-minute flow, adjustable to the official time limit:

1. Start with the synthetic delivery failure and customer pain.
2. Show the customer speaking in one of the supported languages.
3. Show interpretation, policy validation and explicit proposal.
4. Ask the customer to confirm; show durable Action/Outbox creation.
5. Run one bounded simulator operation and reveal its provenance.
6. Show the ambiguous-outcome scenario, reconciliation, or human handoff.
7. Show the Ops timeline, safety evidence and research scorecard.
8. Close with the measured business opportunity and honest remaining validation.

Keep a two-minute fallback path and an offline video captured from the exact release candidate. The video is a fallback, not a substitute for the live demo.

### Gate W5

Deck, research brief, screenshots and live product use the same terms, numbers, state labels and source classifications. A judge can reproduce the demo and find the evidence from every major slide.

## Wave 6 — Trust, security, release and submission packet

**Leads:** SENTINEL, ORCHER
**Independent reviewers:** QA-REDTEAM, SRE-REVIEW, PRIVACY-REVIEW, ML-EVAL.

### Technical and safety audit

- Re-run all exact-head CI workflows, including PostgreSQL 16 and required DB tests.
- Verify migration from a clean database and restart/rollback behaviour.
- Verify tenant isolation, STOP suppression, idempotency, duplicate race handling and append-only timeline behaviour.
- Re-run secret and PII canaries across DB rows, logs, traces, browser storage, HTML, screenshots and artifacts.
- Confirm all demo-only credentials are generated locally, purpose-separated, short-lived where applicable and absent from commits.
- Verify external destinations are restricted; demo simulator must not be able to invoke a real TMS.
- Verify no scheduled/background task or hidden external side effect is active in the local judge profile.
- Confirm error paths, stale evidence, unknown outcomes and human-review handoff remain visible.
- Run accessibility, dependency and license checks.
- Verify no licence file or third-party asset is misrepresented; include source/attribution for used assets.

### Submission artifact checklist

- Official rubric and rubric crosswalk.
- Updated README and quick-start.
- One-page executive summary.
- Product architecture diagram.
- Customer journey diagram.
- Data flow / trust boundary diagram.
- Benchmark protocol and machine-readable results.
- Scientific report with statistical limits.
- Dataset provenance note and privacy statement.
- Claims ledger and known limitations.
- Product screenshots from the candidate SHA.
- Pitch deck.
- Demo script and setup guide.
- Offline demo video.
- Customer discovery summary and bottom-up business model.
- Release manifest with branch, commit, build, tests and artifact digests.
- Independent QA, SRE, privacy and ML-EVAL signoff or explicit missing-review HOLD.

### Gate W6

No unresolved critical security, safety, privacy, data provenance, false-success or reproducibility issue remains. The owner explicitly approves final submission assets and any public sharing of the dataset-derived claims.

## Wave 7 — Independent judge rehearsal and release freeze

A person who did not implement the project must be given only the README and submission entrypoint, then asked to:

- understand the product within two minutes;
- start the local demo without verbal help;
- complete the customer-to-operator flow;
- distinguish simulator evidence from actual provider evidence;
- locate the benchmark methodology and reproduce a result;
- identify who pays and what value is claimed;
- find the limitations and unresolved risks.

Record every point where the reviewer hesitates, misunderstands a state, cannot find evidence, or needs developer intervention.

Freeze the exact release candidate after corrections. Re-run all required checks on that exact SHA. Produce the final rubric crosswalk with actual evidence links and self-assessment confidence, but leave judge-awarded points blank.

---

## 7. Scientific scorecard schema

The final research dashboard must expose the following matrix. No row may be filled with a value until a reproducible measurement exists.

| Group | Metric | Required fields | Evidence source |
|---|---|---|---|
| Data | Dataset size / language / action / reason | count, share, missingness, digest | Frozen pilot pack |
| Baseline | Rules/parser performance | accuracy, macro-F1, confusion matrix, safety checks | Exact baseline SHA |
| Candidate | RelayX performance | same metrics and same cases as baseline | Exact candidate SHA |
| Improvement | Paired delta | absolute delta, interval, test, adjusted p-value where applicable | Paired predictions |
| Language | Per-language quality | n, accuracy, macro-F1, human rating and interval | Blind language review |
| Safety | Unsafe-action rate | numerator, denominator, exact scenario IDs | Adversarial suite |
| Consent | Confirmation compliance | confirmed consequential actions / applicable actions | Event trace |
| STOP | Post-STOP sends | count and test coverage | PG16 concurrency/race suite |
| Reliability | Duplicate/unknown outcomes | count, rate, reconciliation coverage | Fault injection |
| Operations | Time-to-triage / resolution | p50, p95, n, time origin and end state | Task test or approved pilot |
| Economics | Net benefit / cost per verified rescue | formula, assumptions, range, time window | Approved pilot/business model |
| UX | Task success / operator errors | task, participants, n, median time, observed errors | Usability rehearsal |

Metric definitions are mandatory. In particular:

- **Contacted** is not the same as a message queued or rendered; define the event that proves contact.
- **Recovery secured** is not the same as delivery completed; define the authoritative accepted operational event.
- **Resolved** requires a defined terminal state and source.
- **Rescued** requires an authoritative delivered outcome in the real provider environment.
- Simulator events must use separate labels and must not enter real pilot KPI denominators.

## 8. Repository structure for the submission

Keep the submission discoverable without flooding the repository with duplicated reports.

Recommended structure:

- docs/submission/README.md — single judge entrypoint.
- docs/submission/official-rubric-crosswalk.md — one row per official criterion.
- docs/submission/claims-ledger.md — permitted public claims and their sources.
- docs/submission/research-protocol.md — frozen dataset, splits, metrics and statistics.
- docs/submission/business-case.md — buyer discovery, assumptions and unit economics.
- docs/submission/demo-script.md — exact setup and narration.
- docs/submission/known-limitations.md — concise, current limitations.
- docs/submission/release-manifest.md — exact candidate SHA and artifact digests.
- docs/submission/reports/ — compact, PII-free, machine-readable benchmark summaries.
- docs/submission/assets/ — approved deck, diagrams and screenshot exports.

Source datasets, extracted conversations, AWBs, phone numbers, addresses, customer quotes without permission, credentials, and large unreviewed raw traces stay out of Git.

Existing canonical engineering contracts remain in their current locations. Do not duplicate the Master Implementation Plan, TMS contract, workflow state machine, security design or migration specifications in the submission folder; link to them.

## 9. Priority order and critical path

The work order is dependency-driven, not aesthetics-first.

| Priority | Work | Why it comes here | Can run in parallel? |
|---|---|---|---|
| P0 | Official rubric + current-state reconciliation | Prevents solving or presenting the wrong problem | No |
| P0 | Demo contract and truth boundaries | Every subsequent UI and story depends on it | Contract first; visual exploration can parallelise |
| P0 | End-to-end simulator and safety proof | Makes the core product promise demonstrable without fake provider evidence | With W3 protocol design |
| P1 | UI product integration and polish | Turns backend evidence into a judge-visible experience | After contract freeze |
| P1 | Frozen scientific benchmark | Establishes whether interpretation and policy are genuinely good | Protocol in parallel; final evaluation after freeze |
| P1 | Buyer interviews and unit economics | Establishes commercial plausibility | In parallel with engineering |
| P2 | Brand assets, deck and research report | Must use measured results and the final product | Early visual system can parallelise; final copy waits |
| P0 release gate | Red-team, reproducibility and judge rehearsal | Prevents unsupported claims or demo failure | After feature freeze |

If a production milestone is blocked by privacy, owner decisions or provider evidence, keep it blocked. The simulator is a legitimate, separately labelled demo path, not a reason to skip MIP gates.

## 10. Risks and explicit anti-patterns

| Risk / anti-pattern | Why it is dangerous | Required control |
|---|---|---|
| Claiming a simulator result as TMS acceptance | Misrepresents external truth | Separate simulator namespace, labels and KPI denominator |
| Using pilot targets as results | Creates false impact claims | Source/target/result legend and claim ledger |
| Reporting accuracy without support counts or uncertainty | Hides class imbalance and sample limitations | Confusion matrix, intervals, per-class n |
| Tuning on the test set | Inflates benchmark results | Frozen holdout and split manifest |
| Using only overall accuracy | Conceals rare critical failures | Macro-F1 and per-action safety analysis |
| Showing only successful demo paths | Hides failure behaviour | Mandatory timeout, rejection, STOP and human-review scenarios |
| Adding Telugu to a frozen benchmark | Breaks comparability and may leak data | Separate versioned cohort |
| Enabling an external LLM before DLP approval | Risks PII exposure | PRIVACY-REVIEW and owner approval first |
| Inventing a TAM or pricing result | Weakens commercial credibility | Bottom-up sourced assumptions and sensitivity range |
| Polishing mock screens as if live | Creates a product-integrity problem | Preview/simulator/live provenance labels |
| Rewriting old evidence to look current | Destroys auditability | Append dated overlays; preserve historical records |
| Declaring 125+ guaranteed | Outside our control | Target submission readiness; actual score belongs to judges |

## 11. Final Definition of Submission Ready

RelayX is ready for owner approval to submit only when all of the following are true:

- Official judging criteria are mapped to exact evidence, or the absence of an official rubric is explicitly documented.
- README and judge entrypoint correctly describe the current build.
- A fresh local setup works from the written instructions.
- The full customer-to-Ops-to-simulator workflow is reproducible without developer intervention.
- Simulator, sandbox, offline, and pilot evidence are unmistakably distinguished.
- A positive, rejected, duplicated, ambiguous and STOP scenario can be demonstrated.
- No unsupported success state or false business result appears in the UI or materials.
- The scientific protocol is frozen; the exact benchmark run is reproducible; limitations and uncertainty are visible.
- Business assumptions and customer-discovery evidence are traceable.
- Product, pitch, research report and repository use consistent naming, numbers and state definitions.
- Accessibility and responsive checks are complete for the judge-facing surfaces.
- Exact-SHA CI and independent reviews are recorded.
- The release manifest, demo video, deck, research report and claims ledger refer to the same release candidate.
- The owner has reviewed and approved the final submission.

A failure of a critical safety, privacy or integrity gate means **HOLD**, regardless of the provisional numerical score.

## 12. ORCHER operating protocol

1. ORCHER posts this plan and the exact baseline in Control Tower Issue #142.
2. Owner confirms the official competition rubric, submission deadline/format and any scope decisions.
3. ORCHER opens only Wave 0 tasks and assigns path owners using the existing roster.
4. Every agent reports exact branch, base SHA, head SHA, changed paths, tests, skips, privacy and side-effect statements.
5. Independent reviewers are assigned before the relevant implementation is declared ready.
6. ORCHER performs cross-workstream contract checks and records GATE PASS or GATE HOLD in #142.
7. The project owner remains the only person who approves and merges PRs and authorises release.
8. At final readiness, ORCHER creates the submission manifest and rubric crosswalk from verified evidence only.

### Primary repository references

- [Current local judge demo](../demo.md)
- [Master Implementation Plan](../execution/master-implementation-plan.md)
- [M0–M10 Completion Plan](../execution/completion-plan-m0-m10.md)
- [Agent Roster](../execution/agent-roster-and-ownership.md)
- [Owner Decision Register](../execution/owner-decision-register.md)
- [Evaluation Plan](../evaluation.md)
- [Benchmarks and Measurement Register](../execution/benchmarks.md)
- [Evidence and Assumptions Register](../evidence-and-assumptions.md)
- [Control Tower Issue #142](https://github.com/Praneeth0910/RelayX/issues/142)
- [PR #204 — Local judge-demo MVP](https://github.com/Praneeth0910/RelayX/pull/204)

---

**Planning principle:** make the product genuinely valuable, make the science independently reproducible, make the business case explicit, and make every important claim easy for a judge to verify.
