# 05 · 审计报告模板（版本 0.1.2）

> 直接照此组织报告。方括号内容按实际填写，不得省略「无修改声明」一节；`contract_validation_note` 必须写明 contract validation 不代表语义审查通过。

```markdown
# Prompt Rule Audit 报告

## 1. 审计概况

- 审计日期：[audit_date]（开始 [audit_started_at]；完成 [audit_completed_at]；工具版本日期 [tool_version_date]）
- 审计阶段：[audit_phase]（initial_audit / evidence_supplement / revalidation / follow_up_execution）
- 目标模型：[targets.active_model]
- Harness：[runtime.harness]
- 审计范围：[scope.files / scope.directories]
- 排除范围：[scope.excluded]
- 假设：[assumptions]
- 文件数：[summary.file_count]
- 规则候选数：[summary.rule_candidate_count]
- 统计：高置信 [summary.high_confidence_count] 条；adjustment_candidate [summary.adjustment_candidate_count] 条；protected [summary.protected_count] 条；observe [summary.observe_count] 条；flag [summary.flag_count] 条
- 覆盖账目（基于 RuleCandidate）：total_rule_candidates [coverage.total_rule_candidates]；total_judgment_records [coverage.total_judgment_records]；judged_candidates [coverage.judged_candidates]；no_change_candidates [coverage.no_change_candidates]；represented_by_children_candidates [coverage.represented_by_children_candidates]；unjudged_candidates [coverage.unjudged_candidates]；unjudged_reason [coverage.unjudged_reason]
  - 校验：judged_candidates + unjudged_candidates = total_rule_candidates；unjudged_candidates = represented_by_children + unjudged；mixed child records 只计 judgment records，不计 rule candidates
- 对账：verdict_confidence_matrix 合计 [verdict_confidence_matrix 合计] = total_judgment_records；flag_count [summary.flag_count] 条明细见 flag_details；action_counts 合计 [action_counts 合计] = recommendations 数
- 契约校验边界：[contract_validation_note]（contract validation 仅校验结构与可解析性，不代表语义审查通过；无外部锚点时须写明 `external_snapshot_verified=false`，`--snapshot` 匹配时写明 `external_snapshot_verified=true`）
- 外部快照锚点：snapshot_anchor [snapshot_anchor]（使用 `--snapshot` 时填锚点文件路径，否则为空）

## 2. 输入与限制

- 已读文件：[...]
- 跳过文件（skipped_files）：[file — reason]
- 限制与缺口（limitations）：[...]
- 未知项（unknown）：[...]

## 3. 高置信发现

按 protected → adjustment_candidate → load_bearing → flag 排序。每条包含：

- 位置：[file:line]
- 原文：[exact_text]
- 判断理由：[why]
- 证据：[evidence.model / evidence.repo / evidence.authority]（每条含 evidence_id、type、source、locator、observed_at、supports）
- 风险等级：[risk.level]（建议上限：[risk.recommendation_ceiling]）
- 建议：[action]
- 置信度：[confidence]

## 4. 中低置信发现

单独分区，不进入建议汇总，只列缺失证据与验证建议：

- 位置：[file:line]
- 原文：[exact_text]
- 缺失证据：[missing_evidence]
- 验证建议：[validation_suggestion]

## 5. 保护项／不建议调整

- 位置：[file:line]
- 原文：[exact_text]
- 保护理由：[用户偏好 / 安全政策 / 编排契约 / 当前仍承重的系统不变量 / 有效冗余]
- 不建议删除或降级。

## 6. 人工补漏（manual_additions）

| rule_id | location | reason | candidate_origin |
|---|---|---|---|
| [rule_id] | [file:line] | atomizer_miss | manual_review |

- `candidate_origin` 必填且必须为 `manual_review`；`reason` 固定 `atomizer_miss`。

## 7. mixed 规则（mixed_rules）

| parent_rule_id | child_rule_ids | unsplit_reason |
|---|---|---|
| [rule_id] | [child_rule_ids 或 —] | [unsplit_reason 或 —] |

## 8. 建议汇总

只列 keep / rewrite / move / merge / relocate / scope-to-model / no-change（observe 与 flag 不入此表）：

| rule_id | 位置 | 动作 | 理由 | 置信度 | 建议上限 | retention_mode |
|---|---|---|---|---|---|---|
| [...] | [...] | [...] | [...] | [...] | [...] | [...] |

## 9. flag 明细（flag_details）

| rule_id | location | reason |
|---|---|---|
| [...] | [...] | [...] |

- `flag_details` 与 `verdict=flag` 的 judgment record 双向一致：每条明细对应一条 flag 记录，每条 flag 记录必须出现在明细中。

## 10. 修订记录（revision_log）

| revision_id | changed_at | changed_by | field | before | after | reason | validator_result_after_change |
|---|---|---|---|---|---|---|---|
| [R-001] | [...] | [...] | evidence / verdict / ... | [...] | [...] | [...] | passed |

- 初次审计（initial_audit）不得有 revision，且 `initial_snapshot_hash == audit_snapshot_hash`；validator pass 后修改 evidence／High／verdict 等必须新增 revision（`audit_phase` 切到非 initial 阶段）并重算 `audit_snapshot_hash`，同时保留 `initial_snapshot_hash`；只重算当前 hash 而无 revision 会被拒绝；
- 报告区分：初次审计（initial_audit）、补证（evidence_supplement）、复验（revalidation）、后续执行（follow_up_execution）。
- 外部锚点：`contract_validator.py --snapshot <anchor.json>` 比对当前 `audit_snapshot_hash`（hash 含 judgments）；`--write-snapshot <anchor.json>` 校验通过后写入当前 hash（锚点只存 hash，不存被审计内容）。无 `--snapshot` 时 `contract_validation_note` 必须写 `external_snapshot_verified=false`，不得宣称不可变性已外部验证；锚点不一致即拒绝。

## 11. 验证建议

- [阅读型 / 行为型 / 对照型 / 观察型 / 结构型] — [内容]（仅建议，不执行）

## 12. 无修改声明

本次审计未修改、未执行、未应用任何规则处置。
```

## 机器可读报告 JSON

```json
{
  "audit_context": {},
  "audit_phase": "initial_audit",
  "summary": {
    "file_count": 0,
    "rule_candidate_count": 0,
    "high_confidence_count": 0,
    "adjustment_candidate_count": 0,
    "protected_count": 0,
    "observe_count": 0,
    "flag_count": 0
  },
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
  "flag_details": [],
  "action_counts": {"keep": 0, "rewrite": 0, "move": 0, "merge": 0, "relocate": 0, "scope-to-model": 0, "observe": 0, "flag": 0, "no-change": 0},
  "manual_additions": [],
  "mixed_rules": [],
  "revision_log": [],
  "initial_snapshot_hash": "",
  "audit_snapshot_hash": "",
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
