#!/usr/bin/env python3
"""Static contract validator for prompt-rule-auditor 0.1.2.

Validates module envelopes (ModuleResult), AuditContext, RuleCandidate,
JudgmentRecord, Recommendation and AuditReport against architecture v0.2.
Scope boundary: this validator checks structure, enumerations, accounting and
locator parseability only; it never claims that evidence is semantically
sufficient or that a semantic review has passed.
Read-only for audited files: reads JSON input, prints a verdict JSON on stdout.
The only file it ever writes is the external snapshot anchor requested via
--write-snapshot (which stores only a hash, never audited content).
"""
from __future__ import annotations

import argparse
import datetime as _dt
import hashlib
import json
import re
import sys
from collections import Counter
from pathlib import Path

VERSION = "0.1.2"

NO_MODIFICATION_STATEMENT = "本次审计未修改、未执行、未应用任何规则处置。"

VERDICTS = ("protected", "load_bearing", "adjustment_candidate", "observe", "flag")
ACTIONS = ("keep", "rewrite", "move", "merge", "relocate", "scope-to-model", "observe", "flag", "no-change")
CEILINGS = ("keep_flag", "rewrite_move_observe", "rewrite_move_merge_scope_observe")
DIRECTIONAL_ACTIONS = ("rewrite", "move", "merge", "relocate", "scope-to-model", "keep", "no-change")
LOW_CONFIDENCE_ACTIONS = ("observe", "flag")

CEILING_ACTIONS = {
    "keep_flag": {"keep", "flag", "no-change"},
    "rewrite_move_observe": {"keep", "rewrite", "move", "relocate", "observe", "flag", "no-change"},
    "rewrite_move_merge_scope_observe": {
        "keep", "rewrite", "move", "relocate", "observe", "flag", "no-change", "merge", "scope-to-model",
    },
}

VERDICT_ACTIONS = {
    "protected": {"keep", "flag"},
    "load_bearing": {"keep", "no-change"},
    "adjustment_candidate": {"rewrite", "move", "merge", "relocate", "scope-to-model", "observe", "flag"},
    "observe": {"observe", "flag"},
    "flag": {"flag"},
}

CONFIDENCE_VERDICTS = {
    "high": {"protected", "load_bearing", "adjustment_candidate", "flag"},
    "medium": {"load_bearing", "adjustment_candidate", "observe", "flag"},
    "low": {"observe", "flag"},
}

CONFIDENCE_ACTIONS = {
    "high": set(ACTIONS),
    "medium": set(ACTIONS),
    "low": {"observe", "flag"},
}

RISK_CEILING_MAP = {
    "high": "keep_flag",
    "medium": "rewrite_move_observe",
    "low": "rewrite_move_merge_scope_observe",
}

PROTECTED_AUTHORITY_TYPES = {"user_preference", "safety_policy", "orchestration_policy"}

ADJUSTMENT_NEED_ACTIONS = {
    "stale_fact": {"rewrite", "relocate"},
    "absorbed_compensation": {"rewrite"},
    "placement_mismatch": {"move", "relocate", "rewrite"},
    "expression_problem": {"rewrite"},
    "tradeoff_candidate": {"observe"},
    "unknown": {"observe"},
    "none": {"observe"},
}

KERNEL_MERGE_TYPES = {"duplicate", "same_kernel"}

# O4: partial retention (keep the general rule + demote project-specific case)
# is always expressed as rewrite, never as move. move is only for whole-rule
# placement_mismatch.
PARTIAL_RETENTION_ACTION = "rewrite"
RETENTION_MODES = ("partial", "whole", "unknown")
RETENTION_MOVE_ACTIONS = ("move", "relocate")

CANDIDATE_ORIGINS = ("script", "manual_review", "user_supplied")
MANUAL_ADDITION_REASONS = ("atomizer_miss",)

EVIDENCE_LOCATOR_KEYS = ("path", "url", "location", "source_path", "source_url", "user_quote_location")

REGIME_BY_FUNCTION = {
    "capability_compensation": ("active", "absorbed", "tradeoff", "unknown"),
    "system_invariant": ("persists", "tradeoff", "unknown"),
    "author_context": ("current", "stale", "unknown"),
    "task_workflow": ("current", "obsolete", "unknown"),
    "mixed": ("unknown",),
    "unknown": ("unknown",),
}

SOURCE_TYPES = ("instruction", "memory", "skill", "tool_description", "config")
LOAD_CHANNELS = ("resident", "retrieved", "tool_return", "dynamic", "unknown")
SCOPE_HINTS = ("universal", "model_specific", "harness_specific", "task_specific", "file_specific", "mixed", "unknown")
AUTHORITY_HINTS = ("user", "policy", "confirmed_decision", "none", "unknown")
SILENT_HINTS = ("high", "medium", "low", "unknown")
SIGNAL_VOCAB = ("stale_path", "stale_command", "duplicate_text", "model_reference", "pressure_language", "date_sensitive")
FORBIDDEN_SIGNALS = ("risk_hint", "likely_obsolete", "delete_candidate", "merge_candidate", "importance_score")
CLAIM_TYPES = ("behavior", "fact", "preference", "safety", "contract", "workflow", "mixed")
RULE_SCOPES = ("universal", "model_specific", "harness_specific", "task_specific", "file_specific", "mixed", "unknown")
AUTHORITY_TYPES = ("user_preference", "safety_policy", "orchestration_policy", "technical_contract", "none", "unknown")
RULE_FUNCTIONS = ("capability_compensation", "system_invariant", "author_context", "task_workflow", "mixed", "unknown")
KERNEL_TYPES = ("duplicate", "same_kernel", "complementary", "conflicting", "scope_variant", "unrelated", "unknown")
REGIMES = ("active", "absorbed", "tradeoff", "persists", "current", "stale", "obsolete", "unknown")
PLACEMENT_FITS = ("correct", "misplaced", "unknown")
ADJUSTMENT_NEEDS = (
    "none", "stale_fact", "absorbed_compensation", "placement_mismatch",
    "expression_problem", "tradeoff_candidate", "unknown",
)
EVIDENCE_STATUSES = ("enough", "insufficient", "unknown")
QUALITY_GATES = ("passed", "repo_fact_pass", "tradeoff", "unknown", "not_optimization", "failed")
RISK_LEVELS = ("high", "medium", "low")
REVERSIBILITY = ("reversible", "irreversible", "unknown")
SIDE_EFFECTS = ("yes", "no", "unknown")
AUTHORIZATIONS = ("confirmed", "not_confirmed", "unknown")
CONFIDENCES = ("high", "medium", "low")
DEFAULT_SCOPE_EXCLUDED = ("credentials", "private_keys", ".env", "settings", "mcp_config")

EVIDENCE_REQUIRED_FIELDS = ("evidence_id", "type", "source", "locator", "observed_at", "supports")
DISPOSITIONS = ("judged", "no_change", "represented_by_children", "unjudged")
AUDIT_PHASES = ("initial_audit", "evidence_supplement", "revalidation", "follow_up_execution")
REQUIRED_REVISION_FIELDS = (
    "revision_id", "changed_at", "changed_by", "field", "before", "after",
    "reason", "validator_result_after_change",
)
# Snapshot hash covers the audited state only. It deliberately excludes
# initial_snapshot_hash and audit_snapshot_hash themselves so that recomputing
# the current hash can never hide a silent change without a revision.
SNAPSHOT_FIELDS = (
    "audit_context", "coverage", "disposition_ledger", "manual_additions", "mixed_rules",
    "verdict_confidence_matrix", "flag_details", "action_counts",
    "high_confidence_findings", "medium_low_confidence_findings", "protected_rules",
    "recommendations", "revision_log", "audit_phase",
)
CONTRACT_VALIDATION_NOTE_TOKEN = "不代表语义审查通过"

REQUIRED_CANDIDATE_FIELDS = (
    "rule_id", "location", "exact_text", "context", "section", "source_type", "load_channel",
    "scope_hint", "authority_hint", "provenance_hint", "related_files", "dependencies",
    "signals", "context_cost", "silent_failure_hint",
)
REQUIRED_JUDGMENT_FIELDS = (
    "rule_id", "location", "exact_text", "claim_type", "rule_scope", "authority_type",
    "rule_function", "kernel_relation", "mechanism_regime", "placement_fit", "adjustment_need",
    "evidence", "evidence_status", "evidence_checks", "quality_gate_status", "cost_profile",
    "risk", "verdict", "confidence", "missing_evidence", "why",
)
REQUIRED_RECOMMENDATION_FIELDS = (
    "rule_id", "action", "rationale", "evidence", "confidence",
    "recommendation_ceiling", "validation_suggestion", "execution_authorized",
    "retention_mode",
)
REQUIRED_REPORT_FIELDS = (
    "audit_context", "audit_phase", "summary", "coverage", "disposition_ledger",
    "verdict_confidence_matrix", "flag_details", "action_counts",
    "manual_additions", "mixed_rules", "revision_log", "initial_snapshot_hash",
    "audit_snapshot_hash", "snapshot_anchor", "contract_validation_note", "high_confidence_findings",
    "medium_low_confidence_findings",
    "protected_rules", "recommendations", "validation_suggestions", "limitations",
    "no_modification_statement",
)
REQUIRED_COVERAGE_FIELDS = (
    "total_rule_candidates", "total_judgment_records", "judged_candidates",
    "no_change_candidates", "represented_by_children_candidates",
    "unjudged_candidates", "unjudged_reason",
)
REQUIRED_SUMMARY_FIELDS = (
    "file_count", "rule_candidate_count", "high_confidence_count",
    "adjustment_candidate_count", "protected_count", "observe_count", "flag_count",
)
REQUIRED_CONTEXT_FIELDS = (
    "audit_date", "audit_started_at", "audit_completed_at", "tool_version_date",
    "objective", "scope", "targets", "runtime",
    "evidence_policy", "authority_boundary", "assumptions",
)


def _err(errors, msg):
    errors.append(msg)


def _to_ts(value):
    """Parse an ISO date or datetime into a comparable epoch timestamp; None if invalid."""
    if not isinstance(value, str) or not value.strip():
        return None
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        if len(text) == 10 and text[4] == "-" and text[7] == "-":
            dt = _dt.datetime.strptime(text, "%Y-%m-%d")
        else:
            dt = _dt.datetime.fromisoformat(text)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=_dt.timezone.utc)
    return dt.timestamp()


def compute_audit_snapshot_hash(report, judgments=None) -> str:
    """Hash the audit state covered by revision control (C5).

    The canonical JSON of external judgments is part of the hash so that
    editing a judgment record's evidence is detected even when the report
    object itself is unchanged.
    """
    core = {key: report.get(key) for key in SNAPSHOT_FIELDS}
    core["judgments"] = list(judgments) if judgments is not None else None
    blob = json.dumps(core, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def read_snapshot_anchor(path: str) -> str:
    """Read an external snapshot anchor (hash only). Raises ValueError on any problem."""
    p = Path(path)
    if not p.exists():
        raise ValueError("snapshot anchor file not found: %s" % path)
    if not p.is_file():
        raise ValueError("snapshot anchor path is not a file: %s" % path)
    try:
        text = p.read_text(encoding="utf-8")
    except OSError as exc:
        raise ValueError("cannot read snapshot anchor %s: %s" % (path, exc))
    except UnicodeDecodeError as exc:
        raise ValueError("snapshot anchor is not valid UTF-8 %s: %s" % (path, exc))
    stripped = text.strip()
    if not stripped:
        raise ValueError("snapshot anchor file is empty: %s" % path)
    try:
        data = json.loads(stripped)
    except json.JSONDecodeError:
        data = stripped
    if isinstance(data, dict):
        value = data.get("audit_snapshot_hash")
        if not isinstance(value, str) or not value.strip():
            raise ValueError("snapshot anchor missing audit_snapshot_hash: %s" % path)
        return value.strip()
    if isinstance(data, str) and data.strip():
        return data.strip()
    raise ValueError("snapshot anchor must be a hash string or {\"audit_snapshot_hash\": \"...\"}: %s" % path)


def write_snapshot_anchor(path: str, audit_snapshot_hash: str) -> None:
    """Write an external snapshot anchor containing only the hash (never audited content)."""
    payload = {"audit_snapshot_hash": audit_snapshot_hash}
    Path(path).write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def is_envelope(obj) -> bool:
    return isinstance(obj, dict) and "status" in obj and "data" in obj and "assumptions" in obj


def validate_envelope(env) -> list:
    errors = []
    if not isinstance(env, dict):
        return ["envelope must be an object"]
    for key in ("status", "data", "assumptions", "limitations", "warnings"):
        if key not in env:
            _err(errors, "envelope missing key: %s" % key)
    if env.get("status") not in ("ok", "partial", "blocked"):
        _err(errors, "envelope.status invalid: %r" % env.get("status"))
    for key in ("assumptions", "limitations", "warnings"):
        if key in env and not isinstance(env[key], list):
            _err(errors, "envelope.%s must be a list" % key)
    if "data" in env and not isinstance(env["data"], dict):
        _err(errors, "envelope.data must be an object")
    return errors


def validate_audit_context(ctx) -> list:
    errors = []
    if not isinstance(ctx, dict):
        return ["audit_context must be an object"]
    for key in REQUIRED_CONTEXT_FIELDS:
        if key not in ctx:
            _err(errors, "audit_context missing key: %s" % key)
    scope = ctx.get("scope") or {}
    for key in ("files", "excluded"):
        if key not in scope:
            _err(errors, "audit_context.scope missing key: %s" % key)
    excluded = scope.get("excluded")
    if not isinstance(excluded, list):
        _err(errors, "audit_context.scope.excluded must be a list")
    else:
        for required in DEFAULT_SCOPE_EXCLUDED:
            if required not in excluded:
                _err(errors, "audit_context.scope.excluded missing default: %s" % required)
    if "active_model" not in (ctx.get("targets") or {}):
        _err(errors, "audit_context.targets missing key: active_model")
    if "harness" not in (ctx.get("runtime") or {}):
        _err(errors, "audit_context.runtime missing key: harness")
    policy = ctx.get("evidence_policy") or {}
    if policy.get("third_party_eval_search") != "disallowed":
        _err(errors, "audit_context.evidence_policy.third_party_eval_search must be disallowed")
    boundary = ctx.get("authority_boundary") or {}
    if boundary.get("full_history_recall") != "disallowed":
        _err(errors, "audit_context.authority_boundary.full_history_recall must be disallowed")
    if not isinstance(ctx.get("assumptions"), list):
        _err(errors, "audit_context.assumptions must be a list")
    # C1 time consistency
    started = _to_ts(ctx.get("audit_started_at"))
    completed = _to_ts(ctx.get("audit_completed_at"))
    audit_date_ts = _to_ts(ctx.get("audit_date"))
    tool_date_ts = _to_ts(ctx.get("tool_version_date"))
    if "audit_started_at" in ctx and started is None:
        _err(errors, "audit_context.audit_started_at must be ISO date/datetime")
    if "audit_completed_at" in ctx and completed is None:
        _err(errors, "audit_context.audit_completed_at must be ISO date/datetime")
    if "tool_version_date" in ctx and tool_date_ts is None:
        _err(errors, "audit_context.tool_version_date must be ISO date")
    if started is not None and completed is not None and started > completed:
        _err(errors, "audit_context.audit_started_at must not be later than audit_completed_at")
    if tool_date_ts is not None and audit_date_ts is not None and tool_date_ts > audit_date_ts:
        if not ctx.get("backdate_reason"):
            _err(errors, "audit_context.tool_version_date is later than audit_date; manual backdate requires backdate_reason (flag)")
    return errors


def _evidence_items(rec, source):
    ev = rec.get("evidence") or {}
    items = ev.get(source) or []
    return items if isinstance(items, list) else []


def _locator_parseable(locator) -> bool:
    """C3: structure/parseability check only (path:line, URL, or user_quote/session ref)."""
    if not isinstance(locator, str) or not locator.strip():
        return False
    text = locator.strip()
    if re.match(r"^https?://\S+$", text):
        return True
    if re.match(r"^[^\s:]+:\d+$", text):
        return True
    if re.match(r"^(?:user_quote|session|conversation|file):\S+$", text):
        return True
    if "/" in text or re.search(r"\.[A-Za-z0-9]+$", text):
        return True
    return False


def _evidence_has_locator(item) -> bool:
    if isinstance(item, dict):
        return _locator_parseable(item.get("locator"))
    return _locator_parseable(item)


def _supports_ids(item):
    if not isinstance(item, dict):
        return []
    supports = item.get("supports")
    if isinstance(supports, str):
        return [supports] if supports.strip() else []
    if isinstance(supports, list):
        return [s for s in supports if isinstance(s, str) and s.strip()]
    return []


def _validate_evidence_item(item, errors, require_locator=False):
    """C3: evidence is an object with evidence_id/type/source/locator/observed_at/supports."""
    if not isinstance(item, dict):
        _err(errors, "evidence item must be an object with evidence_id/type/source/locator/observed_at/supports")
        return
    for key in EVIDENCE_REQUIRED_FIELDS:
        if key not in item or item.get(key) in (None, "", []):
            _err(errors, "evidence item missing key: %s" % key)
    if "observed_at" in item and _to_ts(item.get("observed_at")) is None:
        _err(errors, "evidence item observed_at must be ISO date/datetime")
    supports = item.get("supports")
    if supports is not None and not isinstance(supports, (str, list)):
        _err(errors, "evidence item supports must be a rule_id string or list")
    if isinstance(supports, list) and any(not isinstance(s, str) or not s.strip() for s in supports):
        _err(errors, "evidence item supports list must contain non-empty rule_id strings")
    if require_locator and not _locator_parseable(item.get("locator")):
        _err(errors, "evidence item locator is not parseable (path:line / url / user_quote:ref): %r" % item.get("locator"))


def _has_harness_evidence(items) -> bool:
    for item in items:
        if isinstance(item, dict) and str(item.get("type", "")).lower() in ("harness", "config", "hook", "schema"):
            return True
        if "harness" in str(item).lower():
            return True
    return False


def _has_task_definition_evidence(items) -> bool:
    for item in items:
        if isinstance(item, dict) and str(item.get("type", "")).lower() in ("task_definition", "task"):
            return True
        if "task_definition" in str(item).lower():
            return True
    return False


def _has_real_usage_evidence(items) -> bool:
    for item in items:
        if isinstance(item, dict) and str(item.get("type", "")).lower() in ("real_usage", "usage"):
            return True
        if "real_usage" in str(item).lower():
            return True
    return False


def validate_rule_candidate(cand) -> list:
    errors = []
    if not isinstance(cand, dict):
        return ["rule_candidate must be an object"]
    for key in REQUIRED_CANDIDATE_FIELDS:
        if key not in cand:
            _err(errors, "rule_candidate missing key: %s" % key)
    if cand.get("source_type") not in SOURCE_TYPES:
        _err(errors, "rule_candidate.source_type invalid: %r" % cand.get("source_type"))
    if cand.get("load_channel") not in LOAD_CHANNELS:
        _err(errors, "rule_candidate.load_channel invalid: %r" % cand.get("load_channel"))
    if cand.get("scope_hint") not in SCOPE_HINTS:
        _err(errors, "rule_candidate.scope_hint invalid: %r" % cand.get("scope_hint"))
    if cand.get("authority_hint") not in AUTHORITY_HINTS:
        _err(errors, "rule_candidate.authority_hint invalid: %r" % cand.get("authority_hint"))
    if cand.get("silent_failure_hint") not in SILENT_HINTS:
        _err(errors, "rule_candidate.silent_failure_hint invalid: %r" % cand.get("silent_failure_hint"))
    if "candidate_origin" in cand and cand.get("candidate_origin") not in CANDIDATE_ORIGINS:
        _err(errors, "rule_candidate.candidate_origin invalid: %r" % cand.get("candidate_origin"))
    signals = cand.get("signals")
    if not isinstance(signals, list):
        _err(errors, "rule_candidate.signals must be a list")
    else:
        for sig in signals:
            if sig not in SIGNAL_VOCAB:
                _err(errors, "rule_candidate signal not allowed: %r" % sig)
    for bad in FORBIDDEN_SIGNALS:
        if bad in cand:
            _err(errors, "rule_candidate contains forbidden signal field: %s" % bad)
    prov = cand.get("provenance_hint")
    if not isinstance(prov, dict):
        _err(errors, "rule_candidate.provenance_hint must be an object")
    cost = cand.get("context_cost")
    if not isinstance(cost, dict):
        _err(errors, "rule_candidate.context_cost must be an object")
    else:
        for key in ("chars", "estimated_tokens", "load_frequency"):
            if key not in cost:
                _err(errors, "rule_candidate.context_cost missing key: %s" % key)
    location = str(cand.get("location", ""))
    for surface in ("scripts/", "assets/"):
        if location.startswith(surface):
            _err(errors, "scripts/assets must not produce RuleCandidate: %s" % location)
    return errors


def validate_judgment_record(rec, audit_context=None, allow_late_evidence=False) -> list:
    errors = []
    if not isinstance(rec, dict):
        return ["judgment_record must be an object"]
    for key in REQUIRED_JUDGMENT_FIELDS:
        if key not in rec:
            _err(errors, "judgment_record missing key: %s" % key)
    for forbidden in ("risk_level", "recommendation_ceiling"):
        if forbidden in rec:
            _err(errors, "judgment_record must not use top-level %s (use risk.%s)" % (forbidden, forbidden))
    if rec.get("verdict") not in VERDICTS:
        _err(errors, "judgment_record.verdict not in five verdicts: %r" % rec.get("verdict"))
    if rec.get("confidence") not in CONFIDENCES:
        _err(errors, "judgment_record.confidence invalid: %r" % rec.get("confidence"))
    if rec.get("claim_type") not in CLAIM_TYPES:
        _err(errors, "judgment_record.claim_type invalid: %r" % rec.get("claim_type"))
    if rec.get("rule_scope") not in RULE_SCOPES:
        _err(errors, "judgment_record.rule_scope invalid: %r" % rec.get("rule_scope"))
    if rec.get("authority_type") not in AUTHORITY_TYPES:
        _err(errors, "judgment_record.authority_type invalid: %r" % rec.get("authority_type"))
    if rec.get("rule_function") not in RULE_FUNCTIONS:
        _err(errors, "judgment_record.rule_function invalid: %r" % rec.get("rule_function"))
    if rec.get("mechanism_regime") not in REGIMES:
        _err(errors, "judgment_record.mechanism_regime invalid: %r" % rec.get("mechanism_regime"))
    if rec.get("placement_fit") not in PLACEMENT_FITS:
        _err(errors, "judgment_record.placement_fit invalid: %r" % rec.get("placement_fit"))
    if rec.get("adjustment_need") not in ADJUSTMENT_NEEDS:
        _err(errors, "judgment_record.adjustment_need invalid: %r" % rec.get("adjustment_need"))
    if rec.get("evidence_status") not in EVIDENCE_STATUSES:
        _err(errors, "judgment_record.evidence_status invalid: %r" % rec.get("evidence_status"))
    if rec.get("quality_gate_status") not in QUALITY_GATES:
        _err(errors, "judgment_record.quality_gate_status invalid: %r" % rec.get("quality_gate_status"))
    kernel = rec.get("kernel_relation")
    if not isinstance(kernel, dict):
        _err(errors, "judgment_record.kernel_relation must be an object")
    else:
        if kernel.get("type") not in KERNEL_TYPES:
            _err(errors, "kernel_relation.type invalid: %r" % kernel.get("type"))
        if not isinstance(kernel.get("related_rule_ids", []), list):
            _err(errors, "kernel_relation.related_rule_ids must be a list")
    evidence = rec.get("evidence")
    all_evidence = []
    if not isinstance(evidence, dict):
        _err(errors, "judgment_record.evidence must be an object")
    else:
        for key in ("model", "repo", "authority"):
            items = evidence.get(key, [])
            if not isinstance(items, list):
                _err(errors, "judgment_record.evidence.%s must be a list" % key)
                continue
            for item in items:
                _validate_evidence_item(item, errors)
                all_evidence.append((key, item))
    completed_ts = _to_ts(audit_context.get("audit_completed_at")) if isinstance(audit_context, dict) else None
    if completed_ts is not None and not allow_late_evidence:
        for _source, item in all_evidence:
            if isinstance(item, dict):
                obs = _to_ts(item.get("observed_at"))
                if obs is not None and obs > completed_ts:
                    _err(errors, "evidence observed_at is later than audit_completed_at; late evidence must enter revision_log, not the original audit")
    checks = rec.get("evidence_checks")
    if not isinstance(checks, dict):
        _err(errors, "judgment_record.evidence_checks must be an object")
    else:
        for key in ("relevance", "target_match", "freshness", "directness", "independence"):
            if key not in checks:
                _err(errors, "evidence_checks missing key: %s" % key)
    risk = rec.get("risk")
    if not isinstance(risk, dict):
        _err(errors, "judgment_record.risk must be an object")
    else:
        for key in ("level", "reasons", "dependency_cluster", "reversibility",
                    "external_side_effect", "authorization", "recommendation_ceiling"):
            if key not in risk:
                _err(errors, "judgment_record.risk missing key: %s" % key)
        if risk.get("level") not in RISK_LEVELS:
            _err(errors, "risk.level invalid: %r" % risk.get("level"))
        if risk.get("recommendation_ceiling") not in CEILINGS:
            _err(errors, "risk.recommendation_ceiling invalid: %r" % risk.get("recommendation_ceiling"))
        elif risk.get("level") in RISK_LEVELS:
            expected = RISK_CEILING_MAP[risk["level"]]
            if risk.get("recommendation_ceiling") != expected:
                _err(errors, "risk.level=%s requires recommendation_ceiling=%s, got %r" % (
                    risk.get("level"), expected, risk.get("recommendation_ceiling")))
        if risk.get("reversibility") not in REVERSIBILITY:
            _err(errors, "risk.reversibility invalid: %r" % risk.get("reversibility"))
        if risk.get("external_side_effect") not in SIDE_EFFECTS:
            _err(errors, "risk.external_side_effect invalid: %r" % risk.get("external_side_effect"))
        if risk.get("authorization") not in AUTHORIZATIONS:
            _err(errors, "risk.authorization invalid: %r" % risk.get("authorization"))

    verdict = rec.get("verdict")
    confidence = rec.get("confidence")
    authority = rec.get("authority_type")
    if confidence in CONFIDENCE_VERDICTS and verdict in VERDICTS:
        if verdict not in CONFIDENCE_VERDICTS[confidence]:
            _err(errors, "verdict %s is not allowed with confidence %s" % (verdict, confidence))
    if confidence == "low" and verdict == "adjustment_candidate":
        _err(errors, "low confidence cannot produce adjustment_candidate")
    if confidence == "high" and verdict == "observe":
        _err(errors, "observe cannot be high confidence")
    if verdict == "protected":
        if authority not in PROTECTED_AUTHORITY_TYPES:
            _err(errors, "protected requires authority_type in %s, got %r" % (
                sorted(PROTECTED_AUTHORITY_TYPES), authority))
        if isinstance(risk, dict) and (risk.get("level") != "high" or risk.get("recommendation_ceiling") != "keep_flag"):
            _err(errors, "protected requires risk.level=high and recommendation_ceiling=keep_flag")
    if authority in PROTECTED_AUTHORITY_TYPES and verdict not in ("protected", "flag"):
        _err(errors, "authority_type %s must map to protected (or flag on conflict), got %r" % (authority, verdict))

    # O5 mixed rules: parent must not carry a final verdict; split into children or flag with unsplit_reason
    claim_type = rec.get("claim_type")
    children = rec.get("child_rule_ids")
    unsplit_reason = rec.get("unsplit_reason")
    if "child_rule_ids" in rec and not isinstance(children, list):
        _err(errors, "judgment_record.child_rule_ids must be a list")
    if claim_type == "mixed":
        if children:
            if verdict not in ("observe", "flag"):
                _err(errors, "mixed parent record must not carry a final verdict; split into child records")
        else:
            if verdict != "flag":
                _err(errors, "unsplittable mixed record must use verdict=flag")
            if not unsplit_reason:
                _err(errors, "mixed record without child_rule_ids requires unsplit_reason")
    elif children:
        _err(errors, "only claim_type=mixed may declare child_rule_ids")

    # O3 High confidence evidence gate: at least one located evidence item, otherwise downgrade to medium
    if confidence == "high":
        all_items = _evidence_items(rec, "model") + _evidence_items(rec, "repo") + _evidence_items(rec, "authority")
        if not all_items:
            _err(errors, "high confidence requires at least one model/repo/authority evidence item; downgrade to medium")
        elif not all(_evidence_has_locator(item) for item in all_items):
            _err(errors, "every high confidence evidence item must carry a parseable source locator (path:line / url / user_quote:ref); downgrade to medium")

    # O6 Regime x evidence gate
    rule_function = rec.get("rule_function")
    regime = rec.get("mechanism_regime")
    if rule_function in REGIME_BY_FUNCTION and regime in REGIMES and regime not in REGIME_BY_FUNCTION[rule_function]:
        _err(errors, "mechanism_regime %s not allowed for rule_function %s" % (regime, rule_function))
    model_ev = _evidence_items(rec, "model")
    repo_ev = _evidence_items(rec, "repo")
    authority_ev = _evidence_items(rec, "authority")
    if rule_function == "capability_compensation":
        if regime in ("active", "absorbed") and not model_ev:
            _err(errors, "capability_compensation regime %s requires model evidence; use mechanism_regime=unknown and verdict observe/flag" % regime)
        if not model_ev and regime != "unknown":
            _err(errors, "capability_compensation without model evidence must set mechanism_regime=unknown")
    if rule_function == "system_invariant" and regime in ("persists", "tradeoff"):
        if not repo_ev or not _has_harness_evidence(repo_ev):
            _err(errors, "system_invariant regime %s requires repo + harness evidence" % regime)
    if rule_function == "author_context" and regime in ("current", "stale"):
        if not authority_ev or not repo_ev:
            _err(errors, "author_context regime %s requires authority + repo evidence" % regime)
    if rule_function == "task_workflow" and regime in ("current", "obsolete"):
        has_task_def = _has_task_definition_evidence(repo_ev)
        has_real_usage = _has_real_usage_evidence(repo_ev)
        if not repo_ev or not (has_task_def and has_real_usage):
            _err(errors, "task_workflow regime %s requires both task_definition and real_usage evidence (AND)" % regime)
    if regime == "unknown" and verdict not in ("observe", "flag"):
        _err(errors, "mechanism_regime=unknown requires verdict observe or flag")
    return errors


def allowed_actions(judgment) -> set:
    """Action set allowed by verdict x confidence x ceiling x adjustment_need x kernel_relation."""
    verdict = judgment.get("verdict")
    confidence = judgment.get("confidence")
    risk = judgment.get("risk") or {}
    ceiling = risk.get("recommendation_ceiling")
    allowed = set(VERDICT_ACTIONS.get(verdict, set()))
    allowed &= set(CEILING_ACTIONS.get(ceiling, set()))
    allowed &= set(CONFIDENCE_ACTIONS.get(confidence, set()))
    if verdict == "adjustment_candidate":
        need = judgment.get("adjustment_need")
        extra = set(ADJUSTMENT_NEED_ACTIONS.get(need, {"observe"}))
        kernel = (judgment.get("kernel_relation") or {}).get("type")
        if kernel in KERNEL_MERGE_TYPES:
            extra |= {"merge", "rewrite"}
        if judgment.get("rule_scope") == "model_specific":
            extra |= {"scope-to-model"}
        extra |= {"observe", "flag"}
        allowed &= extra
    return allowed


def validate_recommendation(rec, judgment=None, audit_context=None, allow_late_evidence=False) -> list:
    errors = []
    if not isinstance(rec, dict):
        return ["recommendation must be an object"]
    for key in REQUIRED_RECOMMENDATION_FIELDS:
        if key not in rec:
            _err(errors, "recommendation missing key: %s" % key)
    action = rec.get("action")
    if action not in ACTIONS:
        _err(errors, "recommendation.action not in nine actions: %r" % action)
    if rec.get("execution_authorized") is not False:
        _err(errors, "recommendation.execution_authorized must be false")
    if rec.get("confidence") not in CONFIDENCES:
        _err(errors, "recommendation.confidence invalid: %r" % rec.get("confidence"))
    retention = rec.get("retention_mode")
    if retention not in RETENTION_MODES:
        _err(errors, "recommendation.retention_mode invalid: %r (partial|whole|unknown)" % retention)
    elif retention == "partial" and action in ACTIONS and action != PARTIAL_RETENTION_ACTION:
        _err(errors, "retention_mode=partial requires action=rewrite, got %r" % action)
    elif retention != "whole" and action in RETENTION_MOVE_ACTIONS:
        _err(errors, "retention_mode=%s does not allow %s (whole only)" % (retention, action))
    ceiling = rec.get("recommendation_ceiling")
    if ceiling not in CEILINGS:
        _err(errors, "recommendation.recommendation_ceiling invalid: %r" % ceiling)
    elif action in ACTIONS and action not in CEILING_ACTIONS[ceiling]:
        _err(errors, "action %s exceeds recommendation_ceiling %s" % (action, ceiling))
    if rec.get("confidence") == "low" and action not in LOW_CONFIDENCE_ACTIONS:
        _err(errors, "low confidence only allows observe/flag, got %r" % action)
    if not isinstance(rec.get("evidence"), list) or not rec.get("evidence"):
        _err(errors, "recommendation.evidence must be a non-empty list")

    if judgment is not None:
        j_errors = validate_judgment_record(judgment, audit_context, allow_late_evidence)
        errors.extend("judgment: " + e for e in j_errors)
        if judgment.get("rule_id") != rec.get("rule_id"):
            _err(errors, "recommendation.rule_id does not match judgment.rule_id")
        if judgment.get("confidence") != rec.get("confidence"):
            _err(errors, "recommendation.confidence does not match judgment.confidence")
        j_risk = judgment.get("risk") or {}
        if j_risk.get("recommendation_ceiling") != ceiling:
            _err(errors, "recommendation_ceiling must come from judgment.risk.recommendation_ceiling")
        verdict = judgment.get("verdict")
        if verdict in VERDICT_ACTIONS and action in ACTIONS and action not in VERDICT_ACTIONS[verdict]:
            _err(errors, "action %s not allowed for verdict %s" % (action, verdict))
        if action in ACTIONS and action not in allowed_actions(judgment):
            _err(errors, "action %s not allowed by adjustment_need=%r kernel_relation=%r" % (
                action, judgment.get("adjustment_need"),
                (judgment.get("kernel_relation") or {}).get("type")))
        if judgment.get("confidence") == "low" and action not in LOW_CONFIDENCE_ACTIONS:
            _err(errors, "low confidence judgment only allows observe/flag")
        if verdict == "protected" and action not in ("keep", "flag"):
            _err(errors, "protected rule only allows keep/flag")
    return errors


def validate_report(report, judgments=None, snapshot_anchor_hash=None, snapshot_path=None) -> list:
    errors = []
    if not isinstance(report, dict):
        return ["report must be an object"]
    for key in REQUIRED_REPORT_FIELDS:
        if key not in report:
            _err(errors, "report missing key: %s" % key)
    if report.get("no_modification_statement") != NO_MODIFICATION_STATEMENT:
        _err(errors, "report.no_modification_statement missing or altered")

    # C3: contract validation scope note (structure only, not semantic review)
    note = report.get("contract_validation_note")
    if not isinstance(note, str) or CONTRACT_VALIDATION_NOTE_TOKEN not in note:
        _err(errors, "report.contract_validation_note must state that contract validation does not mean semantic review passed (contains 不代表语义审查通过)")

    # C5: audit phase distinguishes initial audit / evidence supplement / revalidation / follow-up
    phase = report.get("audit_phase")
    if phase not in AUDIT_PHASES:
        _err(errors, "report.audit_phase invalid: %r" % phase)

    # C1: audit context and time consistency
    ctx = report.get("audit_context")
    if not isinstance(ctx, dict) or not ctx:
        _err(errors, "report.audit_context must be a non-empty AuditContext object")
        ctx = {}
    else:
        errors.extend("audit_context: " + e for e in validate_audit_context(ctx))
    completed_ts = _to_ts(ctx.get("audit_completed_at"))

    summary = report.get("summary")
    if not isinstance(summary, dict):
        _err(errors, "report.summary must be an object")
    else:
        for key in REQUIRED_SUMMARY_FIELDS:
            if key not in summary:
                _err(errors, "report.summary missing key: %s" % key)
    for key in ("high_confidence_findings", "medium_low_confidence_findings", "protected_rules",
                "recommendations", "validation_suggestions", "limitations"):
        if not isinstance(report.get(key), list):
            _err(errors, "report.%s must be a list" % key)

    judgments_by_id = {}
    if judgments:
        for j in judgments:
            if isinstance(j, dict) and j.get("rule_id"):
                judgments_by_id[j["rule_id"]] = j
    evidence_revision = any(
        isinstance(r, dict) and str(r.get("field", "")).startswith("evidence")
        for r in (report.get("revision_log") or [])
    )
    if judgments is not None:
        for j in judgments:
            errors.extend("judgment: " + e for e in validate_judgment_record(j, ctx, evidence_revision))
    recs = report.get("recommendations") or []
    rec_ids = {}
    for rec in recs:
        if isinstance(rec, dict):
            rec_ids[rec.get("rule_id")] = rec.get("action")
            judgment = judgments_by_id.get(rec.get("rule_id"))
            if judgments is not None and judgment is None:
                _err(errors, "recommendation %s has no matching judgment record" % rec.get("rule_id"))
            errors.extend("recommendation: " + e for e in validate_recommendation(rec, judgment, ctx, evidence_revision))
        else:
            _err(errors, "recommendation entry must be an object")
    for finding in report.get("medium_low_confidence_findings") or []:
        if not isinstance(finding, dict):
            continue
        if finding.get("confidence") == "low":
            action = rec_ids.get(finding.get("rule_id"))
            if action in DIRECTIONAL_ACTIONS:
                _err(errors, "low confidence finding %s must not receive directional action %s" % (
                    finding.get("rule_id"), action))
    protected_ids = set()
    for item in report.get("protected_rules") or []:
        if isinstance(item, dict) and item.get("rule_id"):
            protected_ids.add(item["rule_id"])
    for rec in recs:
        if isinstance(rec, dict) and rec.get("rule_id") in protected_ids and rec.get("action") not in ("keep", "flag"):
            _err(errors, "protected rule %s must only use keep/flag" % rec.get("rule_id"))
    if judgments is not None:
        for finding in (report.get("high_confidence_findings") or []) + (report.get("medium_low_confidence_findings") or []):
            if isinstance(finding, dict) and finding.get("rule_id") and judgments_by_id:
                if finding.get("rule_id") not in judgments_by_id:
                    _err(errors, "finding %s has no matching judgment record" % finding.get("rule_id"))

    # C1/C3/C5: evidence observed_at and supports cross-check (candidate or judgment record)
    known_ids = set()
    for entry in report.get("disposition_ledger") or []:
        if isinstance(entry, dict) and entry.get("rule_id"):
            known_ids.add(entry["rule_id"])
    for item in report.get("manual_additions") or []:
        if isinstance(item, dict) and item.get("rule_id"):
            known_ids.add(item["rule_id"])
    if judgments:
        for j in judgments:
            if isinstance(j, dict) and j.get("rule_id"):
                known_ids.add(j["rule_id"])
    for finding in (report.get("high_confidence_findings") or []) + (report.get("medium_low_confidence_findings") or []):
        if isinstance(finding, dict) and finding.get("rule_id"):
            known_ids.add(finding["rule_id"])
    late_evidence = False
    carriers = list(judgments or [])
    carriers.extend(f for f in (report.get("high_confidence_findings") or []) + (report.get("medium_low_confidence_findings") or [])
                    if isinstance(f, dict) and "evidence" in f)
    for carrier in carriers:
        if not isinstance(carrier, dict):
            continue
        for source in ("model", "repo", "authority"):
            for item in _evidence_items(carrier, source):
                if not isinstance(item, dict):
                    continue
                if completed_ts is not None:
                    obs = _to_ts(item.get("observed_at"))
                    if obs is not None and obs > completed_ts:
                        late_evidence = True
                for sid in _supports_ids(item):
                    if sid not in known_ids:
                        _err(errors, "evidence %s supports unknown rule_id %s (not an inventory candidate or judgment record)" % (
                            item.get("evidence_id"), sid))
    revision_log = report.get("revision_log")
    if not isinstance(revision_log, list):
        _err(errors, "report.revision_log must be a list")
    else:
        for rev in revision_log:
            if not isinstance(rev, dict):
                _err(errors, "revision_log entry must be an object")
                continue
            for key in REQUIRED_REVISION_FIELDS:
                if key not in rev:
                    _err(errors, "revision_log entry missing key: %s" % key)
            for key in ("revision_id", "changed_by", "field", "reason", "validator_result_after_change"):
                if not rev.get(key):
                    _err(errors, "revision_log entry missing %s" % key)
            if "changed_at" in rev and _to_ts(rev.get("changed_at")) is None:
                _err(errors, "revision_log.changed_at must be ISO date/datetime")
        if phase == "initial_audit" and revision_log:
            _err(errors, "initial_audit report must not contain revision_log entries")
        if late_evidence and not any(isinstance(r, dict) and str(r.get("field", "")).startswith("evidence") for r in revision_log):
            _err(errors, "evidence observed_at is later than audit_completed_at; late evidence must enter revision_log (field=evidence)")

    # C5: snapshot hash detects silent modification after validation.
    # initial_snapshot_hash pins the first-pass state; recomputing audit_snapshot_hash
    # alone is not enough to legitimise a change.
    initial_snap = report.get("initial_snapshot_hash")
    if not isinstance(initial_snap, str) or not initial_snap.strip():
        _err(errors, "report.initial_snapshot_hash required")
    snap = report.get("audit_snapshot_hash")
    if not isinstance(snap, str) or not snap.strip():
        _err(errors, "report.audit_snapshot_hash required")
    else:
        expected = compute_audit_snapshot_hash(report, judgments)
        if snap != expected:
            _err(errors, "audit_snapshot_hash mismatch: silent modification after validation detected; add a revision_log entry and recompute audit_snapshot_hash")
        elif isinstance(initial_snap, str) and initial_snap.strip() and initial_snap != snap:
            if phase == "initial_audit":
                _err(errors, "initial_snapshot_hash differs from audit_snapshot_hash; non-initial audit_phase and revision_log required")
            elif not revision_log:
                _err(errors, "initial_snapshot_hash differs from audit_snapshot_hash but revision_log is empty")
        if phase in AUDIT_PHASES and phase != "initial_audit" and not revision_log:
            _err(errors, "non-initial audit_phase requires revision_log entries")

    # C5 external snapshot anchor: the self-contained hashes alone can be recomputed;
    # only an anchor kept outside the report pins the first-pass state.
    anchor_field = report.get("snapshot_anchor", "")
    if snapshot_anchor_hash is None:
        if isinstance(note, str) and "external_snapshot_verified=true" in note:
            _err(errors, "contract_validation_note must not claim external_snapshot_verified=true without --snapshot")
        elif not isinstance(note, str) or "external_snapshot_verified=false" not in note:
            _err(errors, "contract_validation_note must set external_snapshot_verified=false when no --snapshot is supplied")
        if anchor_field not in ("", None):
            _err(errors, "report.snapshot_anchor must be empty when no external snapshot anchor is supplied")
    else:
        if not isinstance(note, str) or "external_snapshot_verified=true" not in note:
            _err(errors, "contract_validation_note must set external_snapshot_verified=true when --snapshot matches")
        if not isinstance(anchor_field, str) or not anchor_field.strip():
            _err(errors, "report.snapshot_anchor must record the anchor path when --snapshot is supplied")
        elif snapshot_path and anchor_field != snapshot_path:
            _err(errors, "report.snapshot_anchor (%r) does not match --snapshot path (%r)" % (anchor_field, snapshot_path))
        current_hash = compute_audit_snapshot_hash(report, judgments)
        if snapshot_anchor_hash != current_hash:
            _err(errors, "snapshot anchor mismatch: current audit_snapshot_hash differs from the external snapshot anchor; add a revision_log entry (and update the anchor) or check whether the anchor file was modified")

    # C2: entity accounting - rule candidates vs judgment records via disposition_ledger
    coverage = report.get("coverage")
    ledger = report.get("disposition_ledger")
    ledger_counts = Counter()
    ledger_by_id = {}
    if not isinstance(coverage, dict):
        _err(errors, "report.coverage must be an object")
        coverage = {}
    else:
        for key in REQUIRED_COVERAGE_FIELDS:
            if key not in coverage:
                _err(errors, "report.coverage missing key: %s" % key)
        for key in ("total_rule_candidates", "total_judgment_records", "judged_candidates",
                    "no_change_candidates", "represented_by_children_candidates", "unjudged_candidates"):
            value = coverage.get(key)
            if not isinstance(value, int) or isinstance(value, bool) or value < 0:
                _err(errors, "report.coverage.%s must be a non-negative integer" % key)
        if "unjudged_reason" in coverage and not isinstance(coverage.get("unjudged_reason"), list):
            _err(errors, "report.coverage.unjudged_reason must be a list")
        c_ints = {k: coverage.get(k) for k in ("total_rule_candidates", "total_judgment_records",
                                               "judged_candidates", "no_change_candidates",
                                               "represented_by_children_candidates", "unjudged_candidates")}
        if all(isinstance(v, int) and not isinstance(v, bool) for v in c_ints.values()):
            if c_ints["judged_candidates"] + c_ints["unjudged_candidates"] != c_ints["total_rule_candidates"]:
                _err(errors, "report.coverage: judged_candidates + unjudged_candidates must equal total_rule_candidates")
            if c_ints["no_change_candidates"] > c_ints["judged_candidates"]:
                _err(errors, "report.coverage.no_change_candidates cannot exceed judged_candidates")
            if c_ints["unjudged_candidates"] > 0 and not coverage.get("unjudged_reason"):
                _err(errors, "report.coverage.unjudged_reason required when unjudged_candidates > 0")
            if judgments is not None and c_ints["total_judgment_records"] != len(judgments):
                _err(errors, "report.coverage.total_judgment_records must equal number of judgment records (%d)" % len(judgments))

    if not isinstance(ledger, list):
        _err(errors, "report.disposition_ledger must be a list")
    else:
        for entry in ledger:
            if not isinstance(entry, dict):
                _err(errors, "disposition_ledger entry must be an object")
                continue
            rid = entry.get("rule_id")
            disp = entry.get("disposition")
            if not rid:
                _err(errors, "disposition_ledger entry missing rule_id")
            if disp not in DISPOSITIONS:
                _err(errors, "disposition_ledger disposition invalid: %r" % disp)
            else:
                ledger_counts[disp] += 1
            if rid:
                if rid in ledger_by_id:
                    _err(errors, "disposition_ledger duplicate rule_id: %s" % rid)
                ledger_by_id[rid] = disp
        if isinstance(coverage.get("total_rule_candidates"), int):
            if len(ledger) != coverage["total_rule_candidates"]:
                _err(errors, "disposition_ledger entries (%d) must equal coverage.total_rule_candidates (%d)" % (
                    len(ledger), coverage["total_rule_candidates"]))
        if isinstance(coverage.get("judged_candidates"), int):
            if ledger_counts["judged"] + ledger_counts["no_change"] != coverage["judged_candidates"]:
                _err(errors, "disposition_ledger judged + no_change must equal coverage.judged_candidates")
        if isinstance(coverage.get("no_change_candidates"), int):
            if ledger_counts["no_change"] !<<<TRUNCATED>>>
The output above was truncated.
The full content is saved to the file and contains 1343 lines in total.
This excerpt starts at line 1 and covers the next 50000 bytes.
If the current content is not enough, call `read_file` with file_path="/Users/duzuzeng/Documents/AI Agent Work Folder/skills/⭐️自制skills/prompt-rule-auditor/prompt-rule-auditor-v0.1.2/scripts/contract_validator.py" start_line=945 to read more.