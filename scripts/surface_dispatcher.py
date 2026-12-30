#!/usr/bin/env python3
"""Read-only inventory helper for prompt-rule-auditor 0.1.2.

Implements the Surface Dispatcher (architecture v0.2, section 3.2) and emits an
InventoryBundle JSON on stdout. It never writes to audited files, never executes
audited content, never reads excluded or evidence-only files, and never accesses
credentials or settings.
"""
from __future__ import annotations

import argparse
import datetime as _dt
import fnmatch
import hashlib
import json
import math
import re
import shutil
import sys
from collections import Counter
from pathlib import Path

VERSION = "0.1.2"
TOOL_VERSION_DATE = "2026-12-01"

DEFAULT_SCOPE_EXCLUDED = ["credentials", "private_keys", ".env", "settings", "mcp_config"]

SIGNAL_VOCAB = (
    "stale_path",
    "stale_command",
    "duplicate_text",
    "model_reference",
    "pressure_language",
    "date_sensitive",
)

EXCLUDED_EXACT = {
    ".env",
    "credentials",
    "credentials.json",
    "secrets.json",
    "settings.json",
    "settings.local.json",
    "mcp.json",
    "mcp_config.json",
}
EXCLUDED_SUFFIXES = (".pem", ".key", ".p12", ".pfx")
EXCLUDED_PREFIXES = ("credentials", "secrets", "id_rsa", "id_ed25519")
EXCLUDED_DIR_PARTS = {".ssh", ".gnupg", "credentials", "secrets", "private_keys"}

SKILL_MD = "SKILL.md"
NORMATIVE_RE = re.compile(
    r"必须|不得|禁止|严禁|绝不|务必|不要|不可|不能|须(?!知)|"
    r"\b(?:MUST|NEVER|ALWAYS|SHALL|REQUIRED|should|always|must|never|shall|required)\b|"
    r"\bdo not\b|\bdon't\b",
    re.IGNORECASE,
)
RULE_CUE_RE = re.compile(
    r"必须|不得|禁止|严禁|绝不|务必|不要|不可|不能|勿|应当|应该|"
    r"(?<![应适响对供反])应(?![用对该])|需要|须(?!知)|"
    r"每次|一律|始终|永远|仅|只(?!是)|前先|先|优先|默认|"
    r"\b(?:must|should|always|never|shall|required|do not|don't|only|avoid|prefer|ensure)\b",
    re.IGNORECASE,
)
BULLET_RE = re.compile(r"^\s*[-*+]\s+(.*\S)\s*$")
NUMBERED_RE = re.compile(r"^\s*\d+[.)]\s+(.*\S)\s*$")
HEADING_RE = re.compile(r"^(#{1,6})\s+(.*\S)\s*$")
TABLE_SEP_RE = re.compile(r"^\s*\|[\s:|\-]+\|\s*$")
BACKTICK_RE = re.compile(r"`([^`\n]+)`")
MODEL_REF_RE = re.compile(
    r"\b(?:claude|gpt|gemini|qwen|deepseek|llama|mistral|grok|step)[\w.\-]*\b",
    re.IGNORECASE,
)
DATE_RE = re.compile(
    r"\b\d{4}[-/]\d{1,2}[-/]\d{1,2}\b|\d{4}年\d{1,2}月|\d{1,2}月\d{1,2}日"
)
PRESSURE_RE = re.compile(r"\b(?:MUST|NEVER|ALWAYS|STRICTLY)\b|必须|绝不|严禁|务必|绝对")
COMMAND_RE = re.compile(
    r"^(?:cargo|pnpm|npm|npx|yarn|python3?|pip|uv|git|ls|cat|make|bash|sh|node|deno|go|rustc|pytest|vitest|tsc)\b"
)
PATH_EXT_RE = re.compile(r"\.(?:md|py|json|yaml|yml|ts|tsx|js|rs|sh|toml|txt|html)$")
SAFETY_WORDS = ("泄露", "隐私", "私钥", "凭据", "不可逆", "授权", "安全", "删除前", "外发", "公开")
PREFERENCE_WORDS = ("用户偏好", "用户要求", "用户明确", "偏好")

SURFACE_SKILL_DESCRIPTION = "skill_description"
SURFACE_SKILL_BODY = "skill_body"
SURFACE_SKILL_REFERENCE = "skill_reference"
SURFACE_CORE_DOC = "core_doc"
SURFACE_EVIDENCE = "evidence_only"
SURFACE_EXCLUDED = "excluded"
SURFACE_OTHER = "other_evidence"


def _parse_frontmatter(text: str):
    """Return (frontmatter dict, body_start_line_index). Minimal YAML subset."""
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}, 0
    end = None
    for idx in range(1, len(lines)):
        if lines[idx].strip() == "---":
            end = idx
            break
    if end is None:
        return {}, 0
    raw = "\n".join(lines[1:end])
    data = {}
    try:
        import yaml  # type: ignore

        loaded = yaml.safe_load(raw)
        if isinstance(loaded, dict):
            data = loaded
    except Exception:
        for line in lines[1:end]:
            if ":" in line and not line.startswith(" "):
                key, _, value = line.partition(":")
                data[key.strip()] = value.strip().strip('"').strip("'")
    return data, end + 1


def is_excluded(rel: str) -> bool:
    parts = Path(rel).parts
    name = parts[-1].lower()
    if name in EXCLUDED_EXACT or name.startswith(".env."):
        return True
    if any(part.lower() in EXCLUDED_DIR_PARTS for part in parts[:-1]):
        return True
    if name.endswith(EXCLUDED_SUFFIXES):
        return True
    if name.startswith(EXCLUDED_PREFIXES):
        return True
    if name.startswith("settings") and name.endswith((".json", ".yaml", ".yml", ".toml")):
        return True
    if name.startswith("mcp") and name.endswith((".json", ".yaml", ".yml")):
        return True
    return False


def matches_scope_excluded(rel: str, patterns) -> bool:
    """Consume AuditContext.scope.excluded: match by path, basename, dir part or glob."""
    if not patterns:
        return False
    parts = Path(rel).parts
    for raw in patterns:
        pattern = str(raw).strip()
        if not pattern:
            continue
        if fnmatch.fnmatch(rel, pattern) or fnmatch.fnmatch(parts[-1], pattern):
            return True
        if any(part == pattern for part in parts):
            return True
        if fnmatch.fnmatch(rel, pattern.rstrip("/") + "/*"):
            return True
    return False


def classify_surface(rel: str, frontmatter: dict | None = None) -> dict:
    """Path-only Surface Dispatcher: choose parse mode and load channel per file.

    Never reads file content; frontmatter is only used when the caller already
    read a non-excluded Markdown file.
    """
    frontmatter = frontmatter or {}
    parts = Path(rel).parts
    name = parts[-1]
    if is_excluded(rel):
        return {
            "kind": SURFACE_EXCLUDED,
            "source_type": None,
            "load_channel": None,
            "generates_candidate": False,
            "reason": "credential_excluded",
        }
    if parts[0] in ("scripts", "assets"):
        return {
            "kind": SURFACE_EVIDENCE,
            "source_type": None,
            "load_channel": None,
            "generates_candidate": False,
            "reason": "evidence_only",
        }
    if name == SKILL_MD and len(parts) == 1:
        return {
            "kind": SURFACE_SKILL_BODY,
            "source_type": "skill",
            "load_channel": "dynamic",
            "generates_candidate": True,
            "reason": "skill_md_body",
        }
    if parts[0] == "references" and name.lower().endswith(".md"):
        return {
            "kind": SURFACE_SKILL_REFERENCE,
            "source_type": "skill",
            "load_channel": "retrieved",
            "generates_candidate": True,
            "reason": "references_md",
        }
    if name.lower().endswith(".md"):
        is_memory = name.lower().startswith("memory") or (len(parts) > 1 and parts[0] == "memory")
        source_type = "memory" if is_memory else "instruction"
        default_channel = "retrieved" if is_memory else "resident"
        channel = frontmatter.get("load_channel", default_channel)
        if channel not in ("resident", "retrieved", "dynamic", "unknown"):
            channel = "unknown"
        return {
            "kind": SURFACE_CORE_DOC,
            "source_type": source_type,
            "load_channel": channel,
            "generates_candidate": True,
            "reason": "core_doc",
        }
    return {
        "kind": SURFACE_OTHER,
        "source_type": None,
        "load_channel": None,
        "generates_candidate": False,
        "reason": "non_markdown_evidence",
    }


def _load_frequency(channel: str) -> str:
    if channel == "resident":
        return "every_turn"
    if channel in ("retrieved", "dynamic"):
        return "on_demand"
    return "unknown"


def _silent_failure_hint(channel: str) -> str:
    if channel == "retrieved":
        return "high"
    if channel == "dynamic":
        return "medium"
    if channel == "resident":
        return "low"
    return "unknown"


def _split_sentences(paragraph: str):
    parts = re.split(r"(?<=[。；;!?！？])", paragraph)
    return [p.strip() for p in parts if p.strip()]


def is_rule_like(text: str) -> bool:
    """Bullets / numbered items / table rows count as rules only with a deontic,
    procedural or dated-fact cue. Ordinary prose bullets stay out of Inventory."""
    if not text or not text.strip():
        return False
    if NORMATIVE_RE.search(text):
        return True
    if RULE_CUE_RE.search(text):
        return True
    if DATE_RE.search(text):
        return True
    return False


def _context_text(section: str, prev: str, self_text: str, nxt: str) -> str:
    parts = []
    if section:
        parts.append("section: " + section)
    if prev:
        parts.append("prev: " + prev)
    parts.append("self: " + self_text[:200])
    if nxt:
        parts.append("next: " + nxt)
    return " | ".join(parts)[:800]


def _extract_items(text: str, body_start: int):
    """Atomize markdown into item dicts with same-section neighbor context."""
    lines = text.splitlines()
    items = []
    h2 = ""
    h3 = ""
    in_table = False
    table_header = ""
    para_buf = []
    para_start = None
    para_end = None

    def section():
        if h3 and h2:
            return h2 + " > " + h3
        return h3 or h2 or ""

    def prev_neighbor(idx: int) -> str:
        """Nearest non-empty line above, stopping at the section heading boundary."""
        j = idx - 1
        while j >= 0:
            s = lines[j].strip()
            if not s or TABLE_SEP_RE.match(s) or s.startswith("```"):
                j -= 1
                continue
            if HEADING_RE.match(s):
                return ""
            return s[:160]
        return ""

    def next_neighbor(idx: int) -> str:
        """Nearest non-empty line below, stopping at the section heading boundary."""
        j = idx + 1
        while j < len(lines):
            s = lines[j].strip()
            if not s or TABLE_SEP_RE.match(s) or s.startswith("```"):
                j += 1
                continue
            if HEADING_RE.match(s):
                return ""
            return s[:160]
        return ""

    def flush_para():
        nonlocal para_buf, para_start, para_end
        if not para_buf:
            return
        para = " ".join(s.strip() for s in para_buf if s.strip())
        start_idx = para_start - 1 if para_start else 0
        end_idx = para_end - 1 if para_end else start_idx
        prev = prev_neighbor(start_idx)
        nxt = next_neighbor(end_idx)
        if para and NORMATIVE_RE.search(para):
            sentences = _split_sentences(para)
            normative = [s for s in sentences if NORMATIVE_RE.search(s)]
            if len(sentences) > 1 and normative and len(normative) < len(sentences):
                for s in normative:
                    items.append({
                        "line_no": para_start,
                        "exact_text": s,
                        "context": _context_text(section(), prev, s, nxt),
                        "section": section(),
                    })
            else:
                items.append({
                    "line_no": para_start,
                    "exact_text": para,
                    "context": _context_text(section(), prev, para, nxt),
                    "section": section(),
                })
        para_buf = []
        para_start = None
        para_end = None

    idx = body_start
    while idx < len(lines):
        line = lines[idx]
        line_no = idx + 1
        stripped = line.strip()
        if not stripped:
            flush_para()
            in_table = False
            table_header = ""
            idx += 1
            continue
        heading = HEADING_RE.match(stripped)
        if heading:
            flush_para()
            level = len(heading.group(1))
            title = heading.group(2).strip()
            if level <= 2:
                h2 = title
                h3 = ""
            else:
                h3 = title
            in_table = False
            idx += 1
            continue
        if stripped.startswith("|"):
            flush_para()
            if TABLE_SEP_RE.match(stripped):
                in_table = True
                idx += 1
                continue
            if not in_table:
                table_header = stripped
                idx += 1
                continue
            if is_rule_like(stripped):
                prev = table_header or prev_neighbor(idx)
                nxt = next_neighbor(idx)
                items.append({
                    "line_no": line_no,
                    "exact_text": stripped,
                    "context": _context_text(section(), prev, stripped, nxt),
                    "section": section(),
                })
            idx += 1
            continue
        in_table = False
        table_header = ""
        bullet = BULLET_RE.match(line) or NUMBERED_RE.match(line)
        if bullet:
            flush_para()
            exact = bullet.group(1).strip()
            if is_rule_like(exact):
                items.append({
                    "line_no": line_no,
                    "exact_text": exact,
                    "context": _context_text(section(), prev_neighbor(idx), exact, next_neighbor(idx)),
                    "section": section(),
                })
            idx += 1
            continue
        if stripped.startswith("```"):
            flush_para()
            idx += 1
            while idx < len(lines) and not lines[idx].strip().startswith("```"):
                idx += 1
            idx += 1
            continue
        if para_start is None:
            para_start = line_no
        para_buf.append(stripped)
        para_end = line_no
        idx += 1
    flush_para()
    return items


def _path_tokens(text: str):
    return [t.strip() for t in BACKTICK_RE.findall(text) if t.strip()]


def _signals_for(text: str, root: Path | None):
    signals = set()
    related = []
    dependencies = []
    if MODEL_REF_RE.search(text):
        signals.add("model_reference")
    if DATE_RE.search(text):
        signals.add("date_sensitive")
    if len(PRESSURE_RE.findall(text)) >= 2:
        signals.add("pressure_language")
    for token in _path_tokens(text):
        if token.startswith("-") or "*" in token:
            continue
        if token.startswith("http://") or token.startswith("https://"):
            continue
        if COMMAND_RE.match(token):
            head = token.split()[0]
            if shutil.which(head) is None:
                signals.add("stale_command")
            continue
        if " " in token or ":" in token:
            continue
        looks_path = "/" in token or PATH_EXT_RE.search(token)
        if not looks_path:
            continue
        if root is not None:
            if (root / token).exists():
                if token not in related:
                    related.append(token)
                    dependencies.append({"type": "pointer", "target": token})
            else:
                signals.add("stale_path")
    return sorted(signals), related, dependencies


def _authority_hint(text: str) -> str:
    if any(word in text for word in SAFETY_WORDS):
        return "policy"
    if any(word in text for word in PREFERENCE_WORDS):
        return "user"
    return "none"


def _scope_hint(signals) -> str:
    if "model_reference" in signals:
        return "model_specific"
    return "unknown"


def _make_candidate(
    prefix: str,
    index: int,
    rel: str,
    line_no,
    exact_text: str,
    context: str,
    section: str,
    source_type: str,
    load_channel: str,
    root: Path | None,
):
    signals, related, dependencies = _signals_for(exact_text, root)
    location = "%s:%s" % (rel, line_no if line_no is not None else "frontmatter.description")
    chars = len(exact_text)
    return {
        "rule_id": "%s-%04d" % (prefix, index),
        "location": location,
        "exact_text": exact_text,
        "context": context,
        "section": section,
        "source_type": source_type,
        "load_channel": load_channel,
        "scope_hint": _scope_hint(signals),
        "authority_hint": _authority_hint(exact_text),
        "provenance_hint": {
            "date": "unknown",
            "model_reference": "unknown",
            "incident_reference": "unknown",
            "decision_reference": "unknown",
        },
        "related_files": related,
        "dependencies": dependencies,
        "signals": signals,
        "context_cost": {
            "chars": chars,
            "estimated_tokens": max(1, math.ceil(chars / 2)),
            "load_frequency": _load_frequency(load_channel),
            "duplicate_of": None,
        },
        "silent_failure_hint": _silent_failure_hint(load_channel),
        "candidate_origin": "script",
    }


def _slug(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "-", value).strip("-").upper()


def _prefix_for(rel: str, part: str | None = None) -> str:
    if rel == SKILL_MD:
        return "SKILL-DESC" if part == "description" else "SKILL-BODY"
    name = Path(rel).name
    no_ext = name.rsplit(".", 1)[0] if "." in name else name
    parent = Path(rel).parent.as_posix()
    path_slug = _slug(rel.rsplit(".", 1)[0]) if "." in name else _slug(rel)
    if rel.startswith("references/"):
        suffix = path_slug
        if suffix.startswith("REFERENCES-"):
            suffix = suffix[len("REFERENCES-"):]
        return "REF-" + (suffix or "DOC")
    if parent in (".", ""):
        return _slug(no_ext) or "DOC"
    return path_slug or "DOC"


def _resolve_prefixes(rel_files):
    """Path-derived prefixes; colliding slugs get a deterministic path hash."""
    bases = {}
    for rel in rel_files:
        surface = classify_surface(rel)
        if not surface["generates_candidate"]:
            continue
        part = "body" if surface["kind"] == SURFACE_SKILL_BODY else None
        bases[rel] = _prefix_for(rel, part)
    counts = Counter(bases.values())
    resolved = {}
    for rel, base in bases.items():
        if counts[base] > 1:
            digest = hashlib.sha1(rel.encode("utf-8")).hexdigest()[:4].upper()
            resolved[rel] = "%s-%s" % (base, digest)
        else:
            resolved[rel] = base
    return resolved


def _repo_evidence_type(rel: str) -> str:
    name = Path(rel).name.lower()
    if "schema" in name:
        return "schema"
    if name.endswith((".json", ".yaml", ".yml", ".toml")):
        return "config"
    if name.endswith((".py", ".ts", ".tsx", ".js", ".rs", ".sh", ".go")):
        return "source"
    if "hook" in rel.lower():
        return "hook"
    return "file"


def _default_audit_context(files, started_at=None, completed_at=None):
    now = _dt.datetime.now().astimezone().isoformat(timespec="seconds")
    return {
        "audit_date": _dt.date.today().isoformat(),
        "audit_started_at": started_at or now,
        "audit_completed_at": completed_at or now,
        "tool_version_date": TOOL_VERSION_DATE,
        "objective": "找出需要调整的规则，给出理由和非执行建议",
        "scope": {"files": list(files), "directories": [], "excluded": list(DEFAULT_SCOPE_EXCLUDED)},
        "targets": {"active_model": {"provider": "unknown", "model_id": "unknown", "role": "main"},
                    "subagent_models": [], "fallback_models": []},
        "runtime": {"harness": "unknown", "harness_version": "unknown", "effort": "unknown",
                    "thinking": "unknown", "context_window": "unknown", "tools": []},
        "evidence_policy": {"official_model_docs": "allowed", "user_provided_links": "allowed",
                            "third_party_eval_search": "disallowed"},
        "authority_boundary": {"current_user_instructions": "bounded", "user_specified_materials": "bounded",
                               "confirmed_decisions": "bounded", "full_history_recall": "disallowed"},
        "assumptions": ["审计日期取系统时间", "目标模型与 harness 未指定，标记为 unknown",
                        "审计范围未指定，取当前目录可读文件；安全排除取系统默认"],
    }


def _collect_files(root: Path, files):
    if files:
        return [Path(f).as_posix() for f in files]
    collected = []
    for path in sorted(root.rglob("*")):
        if path.is_dir():
            continue
        rel = path.relative_to(root).as_posix()
        if any(part in ("__pycache__", ".git") for part in Path(rel).parts):
            continue
        collected.append(rel)
    return collected


def _validate_requested_path(root_path: Path, raw: str):
    """Resolve a requested path before reading and prove it stays inside root.

    Returns (relative_posix, None) when legal, otherwise (None, reason).
    Absolute paths and symlink / "../" escapes are rejected without reading.
    """
    candidate = Path(raw)
    if candidate.is_absolute():
        return None, "absolute_path_not_allowed"
    try:
        resolved = (root_path / candidate).resolve()
    except OSError:
        return None, "outside_root"
    try:
        rel = resolved.relative_to(root_path)
    except ValueError:
        return None, "outside_root"
    return rel.as_posix(), None


def build_inventory(root, files=None, audit_context=None) -> dict:
    root_path = Path(root).resolve()
    default_context = audit_context is None
    started_at = _dt.datetime.now().astimezone().isoformat(timespec="seconds")
    if default_context:
        audit_context = _default_audit_context([], started_at=started_at)
    scope_excluded = list(((audit_context.get("scope") or {}).get("excluded")) or [])

    requested = _collect_files(root_path, files)
    rel_files = []
    rejected = []
    seen = set()
    rejected_raw = set()
    for raw in requested:
        rel, reason = _validate_requested_path(root_path, raw)
        if reason:
            if raw not in rejected_raw:
                rejected_raw.add(raw)
                rejected.append((raw, reason))
            continue
        if rel in seen:
            continue
        seen.add(rel)
        rel_files.append(rel)
    if default_context:
        audit_context["scope"]["files"] = list(rel_files)

    prefixes = _resolve_prefixes(rel_files)
    candidates = []
    load_map = []
    skipped = [{"file": raw, "reason": reason} for raw, reason in rejected]
    repo_evidence = []
    limitations = []
    assumptions = []
    for raw, reason in rejected:
        limitations.append("路径越界或非法已拒绝且未读取: %s (%s)" % (raw, reason))

    for rel in rel_files:
        path = root_path / rel
        # 1) Path-only classification BEFORE any read.
        surface = classify_surface(rel)
        kind = surface["kind"]
        if kind == SURFACE_EXCLUDED:
            skipped.append({"file": rel, "reason": surface["reason"]})
            continue
        if matches_scope_excluded(rel, scope_excluded):
            skipped.append({"file": rel, "reason": "scope_excluded"})
            continue
        if not path.is_file():
            skipped.append({"file": rel, "reason": "not_found"})
            limitations.append("文件不存在，已跳过: %s" % rel)
            continue
        # 2) Evidence-only surfaces: record path evidence, never read content.
        if kind in (SURFACE_EVIDENCE, SURFACE_OTHER):
            repo_evidence.append({"type": _repo_evidence_type(rel), "path": rel})
            continue

        # 3) Candidate-producing surfaces only are read.
        text = path.read_text(encoding="utf-8", errors="replace")
        frontmatter, body_start = _parse_frontmatter(text) if rel.lower().endswith(".md") else ({}, 0)
        if kind == SURFACE_CORE_DOC:
            surface = classify_surface(rel, frontmatter)
            kind = surface["kind"]

        if kind == SURFACE_SKILL_BODY:
            description = str(frontmatter.get("description", "") or "").strip()
            if description:
                ctx = "section: description | prev: frontmatter name/metadata | self: %s | next: SKILL.md body" % description[:200]
                candidates.append(
                    _make_candidate(
                        "SKILL-DESC", 1, rel, None, description, ctx,
                        "description", "skill", "resident", root_path,
                    )
                )
                load_map.append({
                    "file": "SKILL.md#description",
                    "load_channel": "resident",
                    "load_frequency": "every_turn",
                    "confidence": "medium",
                    "evidence": "surface dispatcher: SKILL.md description -> resident",
                })
            else:
                limitations.append("SKILL.md 缺少 description，未生成 description 候选")
            body_items = _extract_items(text, body_start)
            prefix = prefixes.get(rel, _prefix_for(rel, "body"))
            for idx, item in enumerate(body_items, start=1):
                candidates.append(
                    _make_candidate(prefix, idx, rel, item["line_no"], item["exact_text"],
                                    item["context"], item["section"],
                                    "skill", "dynamic", root_path)
                )
            load_map.append({
                "file": "SKILL.md#body",
                "load_channel": "dynamic",
                "load_frequency": "on_demand",
                "confidence": "medium",
                "evidence": "surface dispatcher: SKILL.md body -> dynamic",
            })
            continue

        source_type = surface["source_type"]
        channel = surface["load_channel"]
        prefix = prefixes.get(rel, _prefix_for(rel))
        items = _extract_items(text, body_start)
        for idx, item in enumerate(items, start=1):
            candidates.append(
                _make_candidate(prefix, idx, rel, item["line_no"], item["exact_text"],
                                item["context"], item["section"],
                                source_type, channel, root_path)
            )
        load_map.append({
            "file": rel,
            "load_channel": channel,
            "load_frequency": _load_frequency(channel),
            "confidence": "high" if "load_channel" in frontmatter else "medium",
            "evidence": "surface dispatcher: %s -> %s/%s" % (kind, source_type, channel),
        })
        repo_evidence.append({"type": _repo_evidence_type(rel), "path": rel})

    # duplicate_text across all candidates (exact normalized text)
    seen = {}
    for cand in candidates:
        key = re.sub(r"\s+", " ", cand["exact_text"]).strip()
        seen.setdefault(key, []).append(cand)
    for key, group in seen.items():
        if len(group) > 1:
            for cand in group:
                if "duplicate_text" not in cand["signals"]:
                    cand["signals"] = sorted(set(cand["signals"]) | {"duplicate_text"})
                first = group[0]
                if first is not cand:
                    cand["context_cost"]["duplicate_of"] = first["rule_id"]

    signal_counts = {}
    for cand in candidates:
        for sig in cand["signals"]:
            signal_counts[sig] = signal_counts.get(sig, 0) + 1

    limitations.append("provenance_hint 未读取 git history，全部标记为 unknown")
    limitations.append("context_cost.estimated_tokens 为字符数÷2 的粗估")

    if default_context:
        audit_context["audit_completed_at"] = _dt.datetime.now().astimezone().isoformat(timespec="seconds")
        assumptions.extend(audit_context.get("assumptions", []))
    elif isinstance(audit_context.get("assumptions"), list):
        assumptions.extend(audit_context["assumptions"])

    data = {
        "audit_context": audit_context,
        "rule_candidates": candidates,
        "load_map": load_map,
        "evidence_map": {
            "model_evidence_sources": [],
            "repo_evidence_sources": repo_evidence,
            "authority_evidence_sources": [],
        },
        "stats": {
            "file_count": len([r for r in rel_files if r not in [s["file"] for s in skipped]]),
            "rule_count": len(candidates),
            "signal_counts": signal_counts,
        },
        "skipped_files": skipped,
        "limitations": limitations,
    }
    if not rel_files:
        status = "blocked"
    elif skipped or limitations:
        status = "partial"
    else:
        status = "ok"
    return {
        "status": status,
        "data": data,
        "assumptions": assumptions,
        "limitations": limitations,
        "warnings": [],
    }


def _load_audit_context(path: str) -> dict:
    """Read and parse an external AuditContext JSON; raise ValueError on any failure."""
    p = Path(path)
    if not p.exists():
        raise ValueError("audit-context file not found: %s" % path)
    if not p.is_file():
        raise ValueError("audit-context path is not a file: %s" % path)
    try:
        text = p.read_text(encoding="utf-8")
    except OSError as exc:
        raise ValueError("cannot read audit-context file %s: %s" % (path, exc))
    except UnicodeDecodeError as exc:
        raise ValueError("audit-context file is not valid UTF-8 %s: %s" % (path, exc))
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValueError("invalid JSON in audit-context %s: %s (line %d, column %d)" % (
            path, exc.msg, exc.lineno, exc.colno))
    if not isinstance(data, dict):
        raise ValueError("audit-context must be a JSON object: %s" % path)
    return data


def _emit_input_error(message: str, indent: int = 2) -> int:
    result = {
        "ok": False,
        "kind": "inventory",
        "version": VERSION,
        "error_type": "input_error",
        "errors": [message],
    }
    sys.stdout.write(json.dumps(result, ensure_ascii=False, indent=indent))
    sys.stdout.write("\n")
    return 2


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Read-only inventory helper (Surface Dispatcher).")
    parser.add_argument("--root", required=True, help="Directory to audit (read-only).")
    parser.add_argument("--file", action="append", default=None, help="Relative file path (repeatable).")
    parser.add_argument("--audit-context", default=None, help="Optional AuditContext JSON file.")
    parser.add_argument("--indent", type=int, default=2)
    args = parser.parse_args(argv)

    root = Path(args.root)
    if not root.exists() or not root.is_dir():
        return _emit_input_error("root is not a directory: %s" % root, args.indent)
    audit_context = None
    if args.audit_context:
        try:
            audit_context = _load_audit_context(args.audit_context)
        except ValueError as exc:
            return _emit_input_error(str(exc), args.indent)
    bundle = build_inventory(root, args.file, audit_context)
    sys.stdout.write(json.dumps(bundle, ensure_ascii=False, indent=args.indent))
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
