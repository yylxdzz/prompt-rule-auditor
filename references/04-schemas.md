# 04 · 字段契约（总体架构 v0.2 + 0.1.1／0.1.2 增补）

> 本文件沿用总体架构 v0.2 的数据契约，不另起 Schema；0.1.1 增补项（`candidate_origin`、mixed 拆分字段、evidence 定位、report `coverage`／`manual_additions`／`mixed_rules`）与 0.1.2 根因修复项（C1 时序字段、C2 实体分账、C3 evidence 对象、C4 对账矩阵、C5 revision／snapshot）在对应段落标出。所有模块输出使用统一信封。

## 0. 模块信封

```json
{
  "status": "ok | partial | blocked",
  "data": {},
  "assumptions": [],
  "limitations": [],
  "warnings": []
}
```

`ok` = 必填字段齐全；`partial` = 有 unknown 但可继续；`blocked` = 无法继续（如没有可读文件）。下游必须消费 `assumptions`、`limitations`、`warnings`。

每个模块的输出都必须是该信封（`contract_validator.py` 不接受裸记录）：

| 模块 | `data` 承载 |
|---|---|
| Scope Gate | `AuditContext` |
| Inventory | `InventoryBundle`（含 `rule_candidates`、`load_map`、`evidence_map`、`stats`、`skipped_files` 顶层字段、`limitations`） |
| Judgment | `{"judgment_records": [JudgmentRecord, ...]}` |
| Recommendation | `{"recommendations": [Recommendation, ...]}`（可附 `judgment_records` 供交叉校验） |
| Report | `AuditReport` |

`skipped_files` 位于 `data.skipped_files`（顶层），不得放进 `data.stats`。

## 1. AuditContext

```yaml
audit_date: ...
audit_started_at: 2026-12-29T09:00:00+08:00
audit_completed_at: 2026-12-29T12:00:00+08:00
tool_version_date: 2026-12-01
backdate_reason: null          # 仅当 tool_version_date > audit_date 时必填，否则 flag
objective: ...
scope:
  files: []
  directories: []
  excluded: []
targets:
  active_model: {}
  subagent_models: []
  fallback_models: []
runtime:
  harness: ...
  harness_version: unknown
  effort: unknown
  thinking: unknown
  context_window: unknown
  tools: []
evidence_policy:
  official_model_docs: allowed
  user_provided_links: allowed
  third_party_eval_search: disallowed
authority_boundary:
  current_user_instructions: bounded
  user_specified_materials: bounded
  confirmed_decisions: bounded
  full_history_recall: disallowed
assumptions: []
```

## 2. RuleCandidate

```json
{
  "rule_id": "...",
  "location": "file:line",
  "exact_text": "...",
  "context": "...",
  "section": "...",
  "source_type": "instruction|memory|skill|tool_description|config",
  "load_channel": "resident|retrieved|tool_return|dynamic|unknown",
  "scope_hint": "universal|model_specific|harness_specific|task_specific|file_specific|mixed|unknown",
  "authority_hint": "user|policy|confirmed_decision|none|unknown",
  "provenance_hint": {
    "date": "unknown",
    "model_reference": "unknown",
    "incident_reference": "unknown",
    "decision_reference": "unknown"
  },
  "related_files": [],
  "dependencies": [],
  "signals": [],
  "context_cost": {
    "chars": 0,
    "estimated_tokens": 0,
    "load_frequency": "every_turn|on_demand|unknown"
  },
  "silent_failure_hint": "high|medium|low|unknown",
  "candidate_origin": "script|manual_review|user_supplied"
}
```

`candidate_origin`（0.1.1）：脚本产出恒为 `script`；人工补漏记 `manual_review`（用户直接提供记 `user_supplied`）。

### LoadMap

```json
{
  "file": "...",
  "load_channel": "resident|retrieved|tool_return|dynamic|unknown",
  "load_frequency": "every_turn|on_demand|unknown",
  "confidence": "high|medium|low",
  "evidence": "当前配置或加载源码"
}
```

### EvidenceMap

```json
{
  "model_evidence_sources": [],
  "repo_evidence_sources": [],
  "authority_evidence_sources": []
}
```

## 3. JudgmentRecord

```json
{
  "rule_id": "...",
  "location": "...",
  "exact_text": "...",
  "claim_type": "...",
  "rule_scope": "...",
  "authority_type": "...",
  "rule_function": "...",
  "kernel_relation": {
    "type": "...",
    "related_rule_ids": [],
    "reason": "..."
  },
  "mechanism_regime": "...",
  "placement_fit": "...",
  "adjustment_need": "...",
  "evidence": {
    "model": [{"evidence_id": "E-M-1", "type": "official_doc|user_eval", "source": "...", "locator": "https://...", "observed_at": "2026-12-29T10:00:00+08:00", "supports": "rule_id"}],
    "repo": [{"evidence_id": "E-R-1", "type": "repo|config|schema|hook|harness|task_definition|real_usage", "source": "...", "locator": "file:line", "observed_at": "2026-12-29T10:00:00+08:00", "supports": "rule_id"}],
    "authority": [{"evidence_id": "E-A-1", "type": "user_instruction|confirmed_decision|safety_policy", "source": "...", "locator": "user_quote:...", "observed_at": "2026-12-29T10:00:00+08:00", "supports": "rule_id"}]
  },
  "evidence_status": "...",
  "evidence_checks": {
    "relevance": "unknown",
    "target_match": "unknown",
    "freshness": "unknown",
    "directness": "unknown",
    "independence": "unknown"
  },
  "quality_gate_status": "passed|repo_fact_pass|tradeoff|unknown|not_optimization|failed",
  "cost_profile": {},
  "risk": {
    "level": "high|medium|low",
    "reasons": [],
    "dependency_cluster": [],
    "reversibility": "...",
    "external_side_effect": "...",
    "authorization": "...",
    "recommendation_ceiling": "..."
  },
  "verdict": "protected|load_bearing|adjustment_candidate|observe|flag",
  "confidence": "high|medium|low",
  "missing_evidence": [],
  "why": "...",
  "parent_rule_id": null,
  "child_rule_ids": [],
  "unsplit_reason": null
}
```

0.1.2 增补约束（C1/C3）：
- evidence 必须是对象，至少包含 `evidence_id`、`type`、`source`、`locator`、`observed_at`、`supports`；`supports` 指向具体 candidate／record 的 `rule_id`（bundle 内必须存在，`evidence_id` 跨记录唯一）；
- High 结论至少一条 `model/repo/authority` evidence 且**每一条** evidence 的 `locator` 都必须可解析（`path:line`／`url`／`user_quote:ref`），否则降为 Medium；
- `observed_at` 必须 ≤ `audit_completed_at`；晚于审计完成时间的 evidence 必须进入 `revision_log`（`field=evidence`），不能静默补入原始审计；
- report 级交叉校验：evidence `supports` 必须指向已知的 inventory candidate（`disposition_ledger`／`manual_additions` 中的 `rule_id`）或 judgment record（含 child record），未知 `rule_id` 拒绝；
- validator 只做结构与可解析性检查，**不代表语义审查通过**。

0.1.1 增补约束：
- `claim_type=mixed` 的父记录不得给最终 Verdict：能拆时写 `child_rule_ids`（子记录写 `parent_rule_id`），不能拆时 `verdict=flag` + `unsplit_reason`；
- `task_workflow` 的 `current`／`obsolete` 需要 `task_definition` 与 `real_usage` 两类证据同时具备（AND）；
- Regime 证据门槛见 `02-judgment.md` §9.1。

## 4. Recommendation

```json
{
  "rule_id": "...",
  "action": "keep|rewrite|move|merge|relocate|scope-to-model|observe|flag|no-change",
  "rationale": "...",
  "evidence": [],
  "confidence": "high|medium|low",
  "recommendation_ceiling": "...",
  "validation_suggestion": "...",
  "execution_authorized": false,
  "retention_mode": "partial|whole|unknown"
}
```

`retention_mode`（0.1.1 必填）：`partial` → 只能 `rewrite`；`whole` → 允许 `move`／`relocate`；`unknown` → 不允许 `move`／`relocate`。不用 `rationale` 关键词推断。

## 5. AuditReport

```json
{
  "audit_context": {},
  "summary": {},
  "audit_phase": "initial_audit|evidence_supplement|revalidation|follow_up_execution",
  "coverage": {
    "total_rule_candidates": 0,
    "total_judgment_records": 0,
    "judged_candidates": 0,
    "no_change_candidates": 0,
    "represented_by_children_candidates": 0,
    "unjudged_candidates": 0,
    "unjudged_reason": []
  },
  "disposition_ledger": [
    {"rule_id": "...", "disposition": "judged|no_change|represented_by_children|unjudged"}
  ],
  "verdict_confidence_matrix": {
    "protected": {"high": 0, "medium": 0, "low": 0},
    "load_bearing": {"high": 0, "medium": 0, "low": 0},
    "adjustment_candidate": {"high": 0, "medium": 0, "low": 0},
    "observe": {"high": 0, "medium": 0, "low": 0},
    "flag": {"high": 0, "medium": 0, "low": 0}
  },
  "flag_details": [{"rule_id": "...", "location": "file:line", "reason": "..."}],
  "action_counts": {"keep": 0, "rewrite": 0, "move": 0, "merge": 0, "relocate": 0, "scope-to-model": 0, "observe": 0, "flag": 0, "no-change": 0},
  "manual_additions": [
    {"rule_id": "...", "location": "file:line", "reason": "atomizer_miss", "candidate_origin": "manual_review"}
  ],
  "mixed_rules": [
    {"parent_rule_id": "...", "child_rule_ids": ["..."]},
    {"parent_rule_id": "...", "unsplit_reason": "..."}
  ],
  "revision_log": [
    {"revision_id": "R-001", "changed_at": "2026-12-29T14:00:00+08:00", "changed_by": "reviewer",
     "field": "evidence", "before": "...", "after": "...", "reason": "补证",
     "validator_result_after_change": "passed"}
  ],
  "initial_snapshot_hash": "sha256(canonical JSON of first-pass audited state)",
  "audit_snapshot_hash": "sha256(canonical JSON of current audited state)",
  "snapshot_anchor": "",
  "contract_validation_note": "contract validation 仅校验结构与可解析性，不代表语义审查通过；external_snapshot_verified=false",
  "high_confidence_findings": [],
  "medium_low_confidence_findings": [],
  "protected_rules": [],
  "recommendations": [],
  "validation_suggestions": [],
  "limitations": [],
  "no_modification_statement": "本次审计未修改、未执行、未应用任何规则处置。"
}
```

`summary` 字段：`file_count`、`rule_candidate_count`、`high_confidence_count`、`adjustment_candidate_count`、`protected_count`、`observe_count`、`flag_count`。

`coverage`（0.1.2 实体分账）：
- `total_rule_candidates` 计 RuleCandidate；`total_judgment_records` 计 JudgmentRecord（含 mixed parent 与 child records）；mixed child records 只计 judgment records，不计 rule candidates；
- `disposition_ledger` 每个 candidate 一条，`disposition` ∈ `judged` / `no_change` / `represented_by_children` / `unjudged`；
- `judged_candidates = ledger(judged) + ledger(no_change)`；`unjudged_candidates = ledger(represented_by_children) + ledger(unjudged)`；`judged_candidates + unjudged_candidates = total_rule_candidates`；`no_change_candidates = ledger(no_change) ≤ judged_candidates`；`represented_by_children_candidates = ledger(represented_by_children)`；`unjudged_candidates > 0` 时 `unjudged_reason` 必填；
- `judged_candidates` 不再等于 `len(judgment_records)`（提供 `--judgments` 时 `total_judgment_records == len(judgments)`）。

C4 对账：`verdict_confidence_matrix` 每个 verdict×confidence 计数与 `summary`（protected/observe/flag/adjustment_candidate 计数、high_confidence_count）及 judgment records 一致；`flag_count > 0` 时 `flag_details` 必填且条数等于 `flag_count`；每条 `flag_details.rule_id` 必须对应一条 `verdict=flag` 的 judgment record，且每条 flag judgment 必须出现在 `flag_details`（数量与 rule_id 集合双向一致，不得重复）；`action_counts` 9 个动作计数与 recommendations 一致。

C5 不可变性：`initial_snapshot_hash` 固定初次审计快照（初始审计时等于 `audit_snapshot_hash`）；`audit_snapshot_hash` 覆盖 `audit_context`、`coverage`、`disposition_ledger`、`manual_additions`、`mixed_rules`、`verdict_confidence_matrix`、`flag_details`、`action_counts`、findings、`protected_rules`、`recommendations`、`revision_log`、`audit_phase`，**不包含 `initial_snapshot_hash` 与 `audit_snapshot_hash` 自身**；`compute_audit_snapshot_hash(report, judgments=None)` 把外部 `--judgments` 的 canonical JSON 一并纳入 hash（修改 judgment evidence 即使 report 不变也会被发现）；`audit_snapshot_hash` 必须等于当前状态重算值（否则 `audit_snapshot_hash mismatch`）；若 `initial_snapshot_hash != audit_snapshot_hash`，必须存在 `revision_log` 且 `audit_phase != initial_audit`（只重算当前 hash 不能绕过）；`initial_audit` 不得有 revision；非 `initial_audit` 阶段必须有 revision；外部锚点机制（自包含 hash 可被同时重算，必须用外部锚点固定）：`contract_validator.py --snapshot <path>` 读取锚点（只含 hash）并与当前 `audit_snapshot_hash` 比较，不一致即拒绝并提示需 revision 或锚点被修改；`--write-snapshot <path>` 校验通过后写入当前 hash（只存 hash，不存被审计内容）；无 `--snapshot` 时 `contract_validation_note` 必须写 `external_snapshot_verified=false`，锚点匹配时必须写 `external_snapshot_verified=true`；`snapshot_anchor` 字段记录锚点路径（无锚点为空）；`revision_log` 每条必须有 `revision_id`、`changed_at`、`changed_by`、`field`、`before`、`after`、`reason`、`validator_result_after_change`；晚于 `audit_completed_at` 的 evidence 必须有 `field=evidence` 的 revision。

`manual_additions` 每条必须有 `rule_id`、`location`、`reason`（`atomizer_miss`）以及 `candidate_origin`（必填，且必须为 `manual_review`）；`mixed_rules` 每条必须有 `parent_rule_id` 及 `child_rule_ids` 或 `unsplit_reason`。

## 6. 模块间信息映射

| 上游字段 | 下游消费者 | 用途 |
|---|---|---|
| `audit_context.targets` | Judgment、Report | 目标模型与作用域 |
| `scope.files` | Inventory | 文件读取范围 |
| `scope.excluded` | Inventory、Report | 安全排除与说明 |
| `evidence_policy` | Judgment | 网络证据边界 |
| `authority_boundary` | Authority Probe | 权威来源检索范围 |
| `rule_candidate.exact_text/context` | Claim Parser | 解析主张 |
| `scope_hint` | Claim Parser | 初步 `rule_scope` |
| `authority_hint` | Authority Probe | 定位权威来源 |
| `provenance_hint` | C0、D、E | 来源追溯 |
| `load_channel` | Placement Fit、Risk Gate | 判断是否放错层 |
| `related_files/dependencies` | Risk Gate | 依赖簇判断 |
| `context_cost` | Quality＆Cost Gate | holding cost |
| `silent_failure_hint` | Placement Fit、Risk Gate | 静默失效风险线索 |
| `signals` | Judgment | 候选线索，不作结论 |
| `claim_type` | Evidence Gate | 选择主证据 |
| `rule_function` | Regime Classifier | 生命周期判断 |
| `kernel_relation.type` | Recommendation | merge 候选 |
| `mechanism_regime` | Recommendation | absorbed 等调整依据 |
| `adjustment_need` | Recommendation | 动作选择 |
| `evidence_checks` | Report、Recommendation | 解释证据充分性与缺口 |
| `confidence` | Verdict、Recommendation、Report | 建议强度 |
| `risk.recommendation_ceiling` | Recommendation | 动作上限 |
| `verdict` | Report | 分区与排序 |
| `missing_evidence` | Report | 验证建议 |

## 7. 接口一致性硬约束

1. Recommendation 读取 `risk.level` 与 `risk.recommendation_ceiling`，不使用顶层 `risk_level`。
2. `kernel_relation` 是对象，读取 `kernel_relation.type`。
3. Recommendation 的 `recommendation_ceiling` 只能来自 `Judgment.risk.recommendation_ceiling`。
4. Inventory 的 `scope_hint` 是候选值，最终 `rule_scope` 由 Claim Parser 输出。
5. Inventory 的 `signals` 不直接进入 Recommendation，只用于 Judgment 排序和提醒。
