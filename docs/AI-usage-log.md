# RelayX — AI / LLM Usage Log

**Disclosure date:** 28 December 2026
**Scope:** engineering assistance and product runtime are recorded separately.
**Owner:** RelayX project owner.

## 1. AI-assisted engineering

| Period | Tool / model family | Use | Human verification |
|---|---|---|---|
| 23–27 December 2026 | OpenAI ChatGPT | Architecture and implementation planning, source-code drafting/refinement, debugging, test design, code-review support and documentation authoring | Project owner is responsible for understanding, reviewing, running tests and approving every submitted change |

This is a disclosure of AI-assisted engineering, not a claim that generated code is independently correct. Source changes must be reviewed and validated through repository checks; the owner remains responsible for the final submission.

## 2. Product/runtime model use

| Component | Current status on main | What is and is not claimed |
|---|---|---|
| Local customer judge demo | Deterministic interpreter only | `run_demo_once` constructs `ConversationInterpreter()` without an external provider. Unsupported input fails closed to human review. |
| Gemini adapter | Adapter/configuration code is merged on main via PR #209; external inference remains disabled/gated | No live provider connectivity test or customer-text transmission is evidenced. Do not claim an active Gemini chatbot. |
| Groq adapter | Adapter/configuration code is merged on main via PR #209; external inference remains disabled/gated | Adapter code and offline tests are not proof of live model connectivity. Do not claim an active Groq chatbot. |
| Customer data sent to an external LLM by the documented local demo | None by that demo flow | The local demo runbook explicitly excludes external LLM calls and uses seeded synthetic records. |
| External LLM activation | Disabled / gated | Requires ADDR-01 privacy/DLP acceptance, OD-20 provider data-handling approval, staging configuration and owner authorization. |

No model is granted a TMS tool, direct SQL access, shipment-write authority or permission to bypass deterministic policy. An LLM interpretation, if separately approved in the future, is not an authorization or provider receipt.

## 3. Evaluation and evidence rules

- Do not report a model, provider, quality score, latency or cost as measured unless an actual versioned run and evidence record exist.
- Do not send raw customer names, phone numbers, residential addresses, AWBs or raw shipment payloads to an unapproved external provider.
- Keep deterministic baseline, synthetic tests, offline benchmark results, provider probes and pilot outcomes as distinct evidence classes.
- Follow the Hackathon & Competitions Cell's official AI/LLM-use policy. The exact event policy copy was not found in the source set reviewed for this update; add any required format or attribution prescribed by the organizers before final submission.
