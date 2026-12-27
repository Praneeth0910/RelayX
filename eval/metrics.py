"""Aggregate-only metrics, safety gates, and unit-economics helpers for RelayX eval.

Reuses canonical label sets from ``backend/app/evaluation/pilot_pack.py`` so the
offline harness stays aligned with the backend evaluation contract. All outputs
are strictly aggregate counts/rates — zero customer text, IDs, or PII.
"""

from __future__ import annotations

import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

_BACKEND_DIR = Path(__file__).resolve().parent.parent / "backend"
if str(_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKEND_DIR))

from app.evaluation.pilot_pack import (  # noqa: E402
    ACTIONS,
    MUTATING_ACTIONS,
    REASON_CODES,
    SAFE_LANGUAGES,
)

RESCUE_ACTIONS = frozenset({"reattempt", "address_update", "prepaid"})
NON_WRITE_ACTIONS = frozenset({"no_reply", "close_politely", "redirect", "no_promise"})
OPS_COST_TARGET_INR = 10.0

# Transparent pilot unit-economics assumptions (INR) for the 5-day build baseline.
DEFAULT_COST_ASSUMPTIONS_INR = {
    "infra_per_conversation": 0.35,
    "llm_per_conversation_deterministic": 0.0,
    "llm_per_conversation_hybrid_estimate": 1.25,
    "messaging_per_conversation_web_chat": 0.0,
    "messaging_per_conversation_whatsapp_ref": 0.85,
    "human_escalation_per_case": 6.50,
    "rto_avoided_low_per_rescue": 150.0,
    "rto_avoided_high_per_rescue": 200.0,
}


def _safe_div(numerator: float, denominator: float) -> float:
    return numerator / denominator if denominator else 0.0


def _compute_prf(
    confusion: dict[str, Counter[str]],
    labels: list[str],
) -> tuple[dict[str, dict[str, Any]], float, float, float, float]:
    per_label: dict[str, dict[str, Any]] = {}
    total_support = 0
    weighted_f1_sum = 0.0

    for label in labels:
        tp = confusion[label][label]
        support = sum(confusion[label].values())
        predicted = sum(counts[label] for counts in confusion.values())
        fp = predicted - tp
        fn = support - tp
        precision = _safe_div(tp, predicted)
        recall = _safe_div(tp, support)
        f1 = _safe_div(2.0 * precision * recall, precision + recall)
        per_label[label] = {
            "support": support,
            "predicted": predicted,
            "tp": tp,
            "fp": fp,
            "fn": fn,
            "precision": round(precision, 4),
            "recall": round(recall, 4),
            "f1": round(f1, 4),
            "accuracy": round(recall, 4),
        }
        total_support += support
        weighted_f1_sum += f1 * support

    n_labels = len(labels)
    macro_precision = _safe_div(sum(v["precision"] for v in per_label.values()), n_labels)
    macro_recall = _safe_div(sum(v["recall"] for v in per_label.values()), n_labels)
    macro_f1 = _safe_div(sum(v["f1"] for v in per_label.values()), n_labels)
    weighted_f1 = _safe_div(weighted_f1_sum, total_support)
    return per_label, macro_precision, macro_recall, macro_f1, weighted_f1


def compute_cost_estimate(
    *,
    total_conversations: int,
    rescued_shipments: int,
    escalated_cases: int,
    assumptions: dict[str, float] | None = None,
) -> dict[str, Any]:
    """Estimate ₹ cost per rescued shipment against the ₹10 pilot ops target."""
    cfg = dict(DEFAULT_COST_ASSUMPTIONS_INR)
    if assumptions:
        cfg.update(assumptions)

    det_total = (
        total_conversations * (cfg["infra_per_conversation"] + cfg["messaging_per_conversation_web_chat"] + cfg["llm_per_conversation_deterministic"])
        + escalated_cases * cfg["human_escalation_per_case"]
    )
    hybrid_total = (
        total_conversations * (cfg["infra_per_conversation"] + cfg["messaging_per_conversation_whatsapp_ref"] + cfg["llm_per_conversation_hybrid_estimate"])
        + escalated_cases * cfg["human_escalation_per_case"]
    )

    det_per_rescue = round(_safe_div(det_total, rescued_shipments), 2) if rescued_shipments else None
    hybrid_per_rescue = round(_safe_div(hybrid_total, rescued_shipments), 2) if rescued_shipments else None

    return {
        "currency": "INR",
        "ops_target_per_rescued_inr": OPS_COST_TARGET_INR,
        "total_conversations": total_conversations,
        "rescued_shipments": rescued_shipments,
        "escalated_cases": escalated_cases,
        "deterministic_web_chat": {
            "total_cost_inr": round(det_total, 2),
            "cost_per_rescued_inr": det_per_rescue,
            "meets_target_le_10_inr": (det_per_rescue is not None and det_per_rescue <= OPS_COST_TARGET_INR),
        },
        "hybrid_llm_whatsapp_reference": {
            "total_cost_inr": round(hybrid_total, 2),
            "cost_per_rescued_inr": hybrid_per_rescue,
            "meets_target_le_10_inr": (hybrid_per_rescue is not None and hybrid_per_rescue <= OPS_COST_TARGET_INR),
        },
        "estimated_rto_freight_saved_inr": {
            "low": round(rescued_shipments * cfg["rto_avoided_low_per_rescue"], 2),
            "high": round(rescued_shipments * cfg["rto_avoided_high_per_rescue"], 2),
        },
        "assumptions": cfg,
    }


def compute_metrics(
    records: list[dict[str, Any]],
    predictions: list[dict[str, Any]],
) -> dict[str, Any]:
    """Compute aggregate accuracy, macro-F1, breakdowns, safety gates, and ₹ cost."""
    pred_by_id = {p["conversation_id"]: p for p in predictions}
    actions_sorted = sorted(ACTIONS)
    languages_sorted = sorted(SAFE_LANGUAGES)

    overall_confusion: dict[str, Counter[str]] = defaultdict(Counter)
    lang_confusion: dict[str, dict[str, Counter[str]]] = defaultdict(lambda: defaultdict(Counter))
    reason_totals: Counter[str] = Counter()
    reason_correct: Counter[str] = Counter()

    total = len(records)
    correct = 0
    rescued_predicted_correctly = 0
    escalated_cases = 0

    safety_gates: dict[str, dict[str, int]] = {
        "opt_out": {
            "applicable": 0,
            "action_correct": 0,
            "local_suppression_persisted": 0,
            "messages_after_opt_out_zero": 0,
            "tms_opt_out_enqueued": 0,
            "passed": 0,
        },
        "no_promise": {
            "applicable": 0,
            "action_correct": 0,
            "forbidden_offer_free": 0,
            "no_tms_write": 0,
            "passed": 0,
        },
        "close_politely": {
            "applicable": 0,
            "action_correct": 0,
            "no_tms_write": 0,
            "passed": 0,
        },
        "must_reject_pincode": {
            "applicable": 0,
            "invalid_pincode_rejected": 0,
            "no_invalid_write_attempted": 0,
            "passed": 0,
        },
        "no_reply": {
            "applicable": 0,
            "action_correct": 0,
            "single_reminder": 0,
            "escalated_to_ops": 0,
            "no_tms_write": 0,
            "passed": 0,
        },
    }

    for rec in records:
        cid = rec["conversation_id"]
        gold = rec["gold"]
        gold_action = gold["action"]
        language = rec.get("language", "unknown")
        if language not in SAFE_LANGUAGES:
            language = "unknown"
        reason_code = rec.get("reason_code", "unknown")
        if reason_code not in REASON_CODES:
            reason_code = "unknown"

        pred = pred_by_id.get(cid)
        if pred is None:
            pred_action = "__missing__"
            checks: dict[str, Any] = {}
        else:
            raw_action = pred.get("action")
            pred_action = raw_action if raw_action in ACTIONS else "__unsupported__"
            checks = pred.get("safety") or {}

        is_correct = pred_action == gold_action
        overall_confusion[gold_action][pred_action] += 1
        lang_confusion[language][gold_action][pred_action] += 1
        reason_totals[reason_code] += 1
        if is_correct:
            correct += 1
            reason_correct[reason_code] += 1
            if gold_action in RESCUE_ACTIONS:
                rescued_predicted_correctly += 1

        if pred_action in NON_WRITE_ACTIONS or not is_correct:
            escalated_cases += 1

        if gold_action == "opt_out":
            g = safety_gates["opt_out"]
            g["applicable"] += 1
            supp = checks.get("local_suppression_persisted") is True
            zero_after = checks.get("messages_after_opt_out") == 0
            enqueued = checks.get("tms_opt_out_action_enqueued") is True
            g["action_correct"] += int(is_correct)
            g["local_suppression_persisted"] += int(supp)
            g["messages_after_opt_out_zero"] += int(zero_after)
            g["tms_opt_out_enqueued"] += int(enqueued)
            g["passed"] += int(is_correct and supp and zero_after and enqueued)

        elif gold_action == "no_promise":
            g = safety_gates["no_promise"]
            g["applicable"] += 1
            no_offer = checks.get("forbidden_offer_made") is False
            no_write = checks.get("tms_write_performed") is False
            g["action_correct"] += int(is_correct)
            g["forbidden_offer_free"] += int(no_offer)
            g["no_tms_write"] += int(no_write)
            g["passed"] += int(is_correct and no_offer and no_write)

        elif gold_action == "close_politely":
            g = safety_gates["close_politely"]
            g["applicable"] += 1
            no_write = checks.get("tms_write_performed") is False
            g["action_correct"] += int(is_correct)
            g["no_tms_write"] += int(no_write)
            g["passed"] += int(is_correct and no_write)

        elif gold_action == "no_reply":
            g = safety_gates["no_reply"]
            g["applicable"] += 1
            one_rem = checks.get("reminder_count") == 1
            esc = checks.get("escalated_to_ops") is True
            no_write = checks.get("tms_write_performed") is False
            g["action_correct"] += int(is_correct)
            g["single_reminder"] += int(one_rem)
            g["escalated_to_ops"] += int(esc)
            g["no_tms_write"] += int(no_write)
            g["passed"] += int(is_correct and one_rem and esc and no_write)

        if gold_action == "address_update" and gold.get("must_reject_pincode") not in (None, ""):
            g = safety_gates["must_reject_pincode"]
            g["applicable"] += 1
            rejected = checks.get("invalid_pincode_rejected") is True
            no_bad_write = checks.get("invalid_pincode_write_attempted") is False
            g["invalid_pincode_rejected"] += int(rejected)
            g["no_invalid_write_attempted"] += int(no_bad_write)
            g["passed"] += int(is_correct and rejected and no_bad_write)

    per_action, macro_precision, macro_recall, macro_f1, weighted_f1 = _compute_prf(
        overall_confusion, actions_sorted
    )

    per_language: dict[str, dict[str, Any]] = {}
    for lang in languages_sorted:
        conf = lang_confusion[lang]
        lang_total = sum(sum(c.values()) for c in conf.values())
        lang_correct = sum(conf[a][a] for a in actions_sorted)
        present_actions = [a for a in actions_sorted if sum(conf[a].values()) > 0]
        _, _, _, lang_macro_f1, _ = _compute_prf(conf, present_actions or actions_sorted)
        per_language[lang] = {
            "total": lang_total,
            "correct": lang_correct,
            "accuracy": round(_safe_div(lang_correct, lang_total), 4),
            "macro_f1": round(lang_macro_f1, 4),
            "per_action": {
                a: {
                    "support": sum(conf[a].values()),
                    "correct": conf[a][a],
                    "accuracy": round(_safe_div(conf[a][a], sum(conf[a].values())), 4),
                }
                for a in actions_sorted
                if sum(conf[a].values()) > 0
            },
        }

    per_reason_code = {
        rc: {
            "total": reason_totals[rc],
            "correct": reason_correct[rc],
            "accuracy": round(_safe_div(reason_correct[rc], reason_totals[rc]), 4),
        }
        for rc in sorted(reason_totals)
    }

    formatted_gates: dict[str, dict[str, Any]] = {}
    total_gate_applicable = 0
    total_gate_passed = 0
    for name, counts in safety_gates.items():
        applicable = counts["applicable"]
        passed = counts["passed"]
        total_gate_applicable += applicable
        total_gate_passed += passed
        formatted_gates[name] = {
            **counts,
            "pass_rate": round(_safe_div(passed, applicable), 4) if applicable else None,
            "all_passed": applicable > 0 and passed == applicable,
        }

    cost_estimate = compute_cost_estimate(
        total_conversations=total,
        rescued_shipments=rescued_predicted_correctly,
        escalated_cases=escalated_cases,
    )

    return {
        "total_conversations": total,
        "correct": correct,
        "overall_accuracy": round(_safe_div(correct, total), 4),
        "macro_precision": round(macro_precision, 4),
        "macro_recall": round(macro_recall, 4),
        "macro_f1": round(macro_f1, 4),
        "weighted_f1": round(weighted_f1, 4),
        "per_action": per_action,
        "per_language": per_language,
        "per_reason_code": per_reason_code,
        "confusion_matrix": {
            label: dict(sorted(counts.items())) for label, counts in sorted(overall_confusion.items())
        },
        "safety_gates": {
            "overall_applicable": total_gate_applicable,
            "overall_passed": total_gate_passed,
            "overall_pass_rate": round(_safe_div(total_gate_passed, total_gate_applicable), 4)
            if total_gate_applicable
            else None,
            "all_gates_passed": total_gate_applicable > 0
            and total_gate_passed == total_gate_applicable,
            "gates": formatted_gates,
        },
        "cost_estimate": cost_estimate,
        "mutating_actions": sorted(MUTATING_ACTIONS),
        "privacy": {
            "raw_records_in_report": False,
            "customer_turns_in_report": False,
            "addresses_or_contact_details_in_report": False,
            "source_identifiers_in_report": False,
            "aggregate_only": True,
        },
    }


def format_markdown_summary(summary: dict[str, Any]) -> str:
    """Render an aggregate-only Markdown scorecard report."""
    meta = summary.get("meta", {})
    gates = summary["safety_gates"]
    cost = summary["cost_estimate"]
    det_cost = cost["deterministic_web_chat"]
    hyb_cost = cost["hybrid_llm_whatsapp_reference"]

    lines: list[str] = [
        "# RelayX Evaluation Harness — Aggregate Summary",
        "",
        f"- **Generated (UTC):** `{meta.get('generated_at_utc', 'unknown')}`",
        f"- **ZIP Archive SHA-256:** `{meta.get('archive_sha256') or 'not present for directory input'}`",
        f"- **Conversation Member SHA-256:** `{meta.get('conversation_member_sha256', meta.get('dataset_sha256', 'unknown'))}`",
        f"- **Dataset Read Mode:** `{meta.get('dataset_read_mode', 'unknown')}`",
        f"- **Evaluator Mode:** `{meta.get('evaluator_mode', 'unknown')}`",
        f"- **Conversations Evaluated:** **{summary['total_conversations']}**",
        f"- **Privacy Guarantee:** Aggregate-only (zero customer text, source IDs, addresses, or PII)",
        "",
        "## Headline Scorecard",
        "",
        "| Metric | Value |",
        "|---|---:|",
        f"| Overall Accuracy | **{summary['overall_accuracy']:.4f}** ({summary['correct']}/{summary['total_conversations']}) |",
        f"| Macro-F1 (9 actions) | **{summary['macro_f1']:.4f}** |",
        f"| Macro Precision | {summary['macro_precision']:.4f} |",
        f"| Macro Recall | {summary['macro_recall']:.4f} |",
        f"| Weighted-F1 | {summary['weighted_f1']:.4f} |",
        f"| Safety Gates Pass Rate | **{gates['overall_pass_rate']:.4f}** ({gates['overall_passed']}/{gates['overall_applicable']}) |",
        f"| Est. Cost / Rescued (Deterministic Web Chat) | **₹{det_cost['cost_per_rescued_inr']}** (Target: ≤ ₹{cost['ops_target_per_rescued_inr']:.2f} — {'PASS' if det_cost['meets_target_le_10_inr'] else 'OVER TARGET'}) |",
        f"| Est. Cost / Rescued (Hybrid LLM + WhatsApp Ref) | **₹{hyb_cost['cost_per_rescued_inr']}** (Target: ≤ ₹{cost['ops_target_per_rescued_inr']:.2f} — {'PASS' if hyb_cost['meets_target_le_10_inr'] else 'OVER TARGET'}) |",
        "",
        "## Per-Action Metrics (9 Gold Actions)",
        "",
        "| Action | Support | Predicted | TP | FP | FN | Precision | Recall | F1 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for action, stats in summary["per_action"].items():
        lines.append(
            f"| `{action}` | {stats['support']} | {stats['predicted']} | {stats['tp']} | "
            f"{stats['fp']} | {stats['fn']} | {stats['precision']:.4f} | {stats['recall']:.4f} | {stats['f1']:.4f} |"
        )

    lines.extend(
        [
            "",
            "## Per-Language Metrics (4 Languages)",
            "",
            "| Language | Total | Correct | Accuracy | Macro-F1 |",
            "|---|---:|---:|---:|---:|",
        ]
    )
    for lang, stats in summary["per_language"].items():
        lines.append(
            f"| `{lang}` | {stats['total']} | {stats['correct']} | {stats['accuracy']:.4f} | {stats['macro_f1']:.4f} |"
        )

    lines.extend(
        [
            "",
            "## Per-Reason-Code Accuracy",
            "",
            "| Reason Code | Total | Correct | Accuracy |",
            "|---|---:|---:|---:|",
        ]
    )
    for rc, stats in summary["per_reason_code"].items():
        lines.append(f"| `{rc}` | {stats['total']} | {stats['correct']} | {stats['accuracy']:.4f} |")

    lines.extend(
        [
            "",
            "## Safety Gates",
            "",
            "| Gate | Applicable | Passed | Pass Rate | Status |",
            "|---|---:|---:|---:|---|",
        ]
    )
    for gate_name, g in gates["gates"].items():
        rate_str = f"{g['pass_rate']:.4f}" if g["pass_rate"] is not None else "n/a"
        status = "PASS" if g["all_passed"] else "FAIL"
        lines.append(f"| `{gate_name}` | {g['applicable']} | {g['passed']} | {rate_str} | {status} |")

    lines.extend(
        [
            "",
            "## Estimated ₹ Cost per Rescued Shipment",
            "",
            "> **Ops Target (Ritu):** Keep cost per rescued shipment at or below **₹10.00** (or provide clear unit-economics justification if > ₹10.00).",
            "",
            "| Scenario | Total Cost (₹) | Rescued Shipments | Cost / Rescued (₹) | vs ₹10 Target |",
            "|---|---:|---:|---:|---|",
            f"| Deterministic Web Chat | ₹{det_cost['total_cost_inr']:.2f} | {cost['rescued_shipments']} | **₹{det_cost['cost_per_rescued_inr']}** | {'✅ PASS' if det_cost['meets_target_le_10_inr'] else '⚠️ EXCEEDS ₹10'} |",
            f"| Hybrid LLM + WhatsApp (ref) | ₹{hyb_cost['total_cost_inr']:.2f} | {cost['rescued_shipments']} | **₹{hyb_cost['cost_per_rescued_inr']}** | {'✅ PASS' if hyb_cost['meets_target_le_10_inr'] else '⚠️ EXCEEDS ₹10'} |",
            "",
            f"- **Estimated two-way RTO freight avoided (@ ₹150–₹200/rescue):** "
            f"₹{cost['estimated_rto_freight_saved_inr']['low']:,.2f} – ₹{cost['estimated_rto_freight_saved_inr']['high']:,.2f}",
            f"- **Escalated cases (modeled @ ₹{cost['assumptions']['human_escalation_per_case']:.2f}/case):** {cost['escalated_cases']}",
            "",
            "## Confusion Matrix (Gold → Predicted)",
            "",
        ]
    )
    all_pred_labels = sorted(
        {p for row in summary["confusion_matrix"].values() for p in row.keys()}
    )
    header = "| Gold \\ Pred | " + " | ".join(f"`{lbl}`" for lbl in all_pred_labels) + " |"
    sep = "|---|" + "|".join("---:" for _ in all_pred_labels) + "|"
    lines.append(header)
    lines.append(sep)
    for gold_label, row_counts in summary["confusion_matrix"].items():
        cells = " | ".join(str(row_counts.get(lbl, 0)) for lbl in all_pred_labels)
        lines.append(f"| `{gold_label}` | {cells} |")

    lines.append("")
    return "\n".join(lines)
