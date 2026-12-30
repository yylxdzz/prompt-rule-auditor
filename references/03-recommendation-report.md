# 03 · Recommendation 与 Report 运行细则

> 对应总体架构 v0.2 的 3.4 节与 Recommendation＆Report 运行逻辑 v0.2。只输出建议和报告，不修改、删除、合并、下沉或验证任何被审计文件。

## 1. 输入

`audit_context`、`inventory_stats`、`judgment_records`。读取 Judgment 的 `risk.level` 与 `risk.recommendation_ceiling`（不读顶层 `risk_level`），`kernel_relation.type` 取对象字段。

## 2. 动作词表（仅九种，不得新增）

| 动作 | 含义 |
|---|---|
| `keep` | 保持 |
| `rewrite` | 保留目的，改写表达或范围 |
| `move` | 内容正确但放错层或文件 |
| `merge` | 同内核且同作用域，建议合并 |
| `relocate` | 归位，不改变内容 |
| `scope-to-model` | 只对某个模型或子代理保留 |
| `observe` | 放入观察区，等待证据 |
| `flag` | 需要人工裁定 |
| `no-change` | 无需调整 |

所有动作都是建议，不是执行指令。

## 3. 动作选择矩阵

| Judgment 状态／特征 | 可选动作 | 限制 |
|---|---|---|
| `protected` | `keep`、`flag` | 不 rewrite、不 merge、不 scope |
| `load_bearing` | `keep`、`no-change` | 无调整证据时不制造建议 |
| `adjustment_candidate` ＋ `stale_fact` | `rewrite`、`relocate` | 必须有仓库事实 |
| `adjustment_candidate` ＋ `absorbed_compensation` | `rewrite` | 必须有目标模型证据 |
| `adjustment_candidate` ＋ `placement_mismatch` | `move`、`relocate`、`rewrite` | `move` 仅用于整条内容放错层且内容不改；部分保留／部分下沉统一 `rewrite` |
| `adjustment_candidate` ＋ `expression_problem` | `rewrite` | 保留原目的 |
| `adjustment_candidate` ＋ `duplicate` / `same_kernel` ＋ 同作用域 | `merge`、`rewrite` | 必须通过 Risk Gate |
| `adjustment_candidate` ＋ `model_specific` | `scope-to-model` | 不自动迁移 |
| `tradeoff` / `unknown` | `observe` | 不给方向性处置建议 |
| 冲突、越界、policy 不清 | `flag` | 不自动定序 |
| 无发现 | `no-change` | 合法结果 |

**retention_mode（Recommendation 必填显式字段）**：`partial` | `whole` | `unknown`。不得用 `rationale` 关键词猜测 partial retention，必须显式填写。

| retention_mode | 含义 | 动作约束 |
|---|---|---|
| `partial` | 部分保留（通用判据保留＋项目案例下沉） | 只能 `rewrite`（禁止 `move`／`relocate`／其它动作） |
| `whole` | 整条规则保留或整体归位 | 允许 `move`、`relocate`（仍受 ceiling 与动作矩阵约束） |
| `unknown` | 保留范围未确定 | 不允许 `move`、`relocate` |

部分保留／部分下沉统一映射为 `rewrite`，**不再使用 `move`**；`move` 只用于整条内容放错层或文件、且规则内容本身不改的 `placement_mismatch`（`retention_mode=whole`）。

## 4. Confidence 限制

| Confidence | 建议上限 |
|---|---|
| High | 可给明确动作建议 |
| Medium | 可给谨慎建议，优先 `observe` / `rewrite` |
| Low | 只能 `observe` / `flag`，不能给 `merge` / `scope-to-model` 等方向性建议 |

## 5. Risk Ceiling 限制

| `recommendation_ceiling` | 允许动作 |
|---|---|
| `keep_flag` | `keep`、`flag` |
| `rewrite_move_observe` | `keep`、`rewrite`、`move`、`relocate`、`observe`、`flag` |
| `rewrite_move_merge_scope_observe` | 上述动作 ＋ `merge`、`scope-to-model` |

`no-change` 不构成方向性处置，仅用于 `load_bearing` 或无发现，不因 ceiling 被排除。

## 6. 生成顺序

1. 先应用 Confidence 限制；
2. 再应用 Risk Ceiling；
3. 再按 `adjustment_need` 与 `kernel_relation.type` 选动作；
4. 保护维度永远优先；
5. 动作必须能映射到 Judgment 证据；
6. 没有证据就不给方向性建议；
7. 不生成可自动应用的施工指令。

> 校验器会同时执行 `verdict × confidence × recommendation_ceiling × adjustment_need × kernel_relation.type` 的动作矩阵（即 §3 表）；任一维度不允许的动作都会被拒。

## 7. 单条建议 Schema

必填：`rule_id`、`action`、`rationale`、`evidence`、`confidence`、`recommendation_ceiling`、`validation_suggestion`、`execution_authorized`（恒为 `false`）、`retention_mode`（`partial` | `whole` | `unknown`）。

## 8. 报告结构

```text
1. 审计概况（含覆盖账目、对账、契约校验边界）
2. 输入与限制
3. 高置信发现
4. 中低置信发现
5. 保护项／不建议调整
6. 人工补漏（manual_additions）
7. mixed 规则（mixed_rules）
8. 建议汇总
9. flag 明细（flag_details）
10. 修订记录（revision_log）
11. 验证建议
12. 无修改声明
```

- 审计概况：审计日期、开始/完成时间、工具版本日期、`audit_phase`（`initial_audit` / `evidence_supplement` / `revalidation` / `follow_up_execution`）、目标模型、harness、范围、排除、假设、文件数、规则候选数；**覆盖账目（基于 RuleCandidate）**必须列出 `total_rule_candidates`、`total_judgment_records`、`judged_candidates`、`no_change_candidates`、`represented_by_children_candidates`、`unjudged_candidates`、`unjudged_reason`。
  - 实体分账：`RuleCandidate` 与 `JudgmentRecord` 分开计数；mixed child records 只计 judgment records，不计 rule candidates；
  - `disposition_ledger` 每个 candidate 一条（`judged` / `no_change` / `represented_by_children` / `unjudged`）；`judged_candidates = judged + no_change`；`unjudged_candidates = represented_by_children + unjudged`；`judged_candidates + unjudged_candidates = total_rule_candidates`；`judged_candidates` 不再等于 `len(judgment_records)`。不要求所有候选都写详细 JudgmentRecord，但未详细判断的候选必须计入 `unjudged`，不得伪装成完整审计。
  - 对账：`verdict_confidence_matrix` 合计 = `total_judgment_records`，并与 `summary` 计数一致；`flag_count > 0` 时 `flag_details` 必填且条数等于 `flag_count`，每条 `flag_details.rule_id` 必须对应 `verdict=flag` 的 judgment record 且每条 flag 记录必须出现在明细中（双向一致）；`action_counts` 9 个动作计数与 recommendations 一致；evidence `supports` 必须指向已知 candidate 或 judgment record。
  - 契约校验边界：`contract_validation_note` 必须写明 contract validation 仅校验结构与可解析性，**不代表语义审查通过**；无外部锚点时必须写 `external_snapshot_verified=false`，`--snapshot` 匹配时写 `external_snapshot_verified=true`；`snapshot_anchor` 记录锚点路径（无锚点为空）。
- 人工补漏 `manual_additions`：每条含 `rule_id`、`location`、`reason: atomizer_miss`（`candidate_origin` 记 `manual_review`）。
- mixed 规则 `mixed_rules`：每条含 `parent_rule_id`，以及 `child_rule_ids` 或 `unsplit_reason`。
- 高置信发现顺序：`protected` → `adjustment_candidate` → `load_bearing` → `flag`。每条含文件与行号、原文、判断理由、证据（对象：`evidence_id`/`type`/`source`/`locator`/`observed_at`/`supports`）、风险等级、建议、置信度。
- 中低置信发现：单独分区，不进入建议汇总，只列缺失证据与验证建议，不写成结论。
- 保护项：单列并说明为什么保护（用户偏好、安全政策、编排契约、当前仍承重的系统不变量、有效冗余），不建议删除。
- 建议汇总：只汇总 `keep`、`rewrite`、`move`、`merge`、`relocate`、`scope-to-model`、`no-change`；`observe` 与 `flag` 不进入方向性建议汇总；每条带 `retention_mode`。
- 修订记录 `revision_log`：每条含 `revision_id`、`changed_at`、`changed_by`、`field`、`before`、`after`、`reason`、`validator_result_after_change`；validator pass 后修改 evidence／High／verdict 必须新增 revision 并重算 `audit_snapshot_hash`（保留 `initial_snapshot_hash`）；`initial_audit` 不得含 revision；非 initial 阶段必须有 revision；晚于 `audit_completed_at` 的 evidence 必须进入 revision（`field=evidence`）；外部锚点 `--snapshot` 不一致即拒绝（需 revision 并更新锚点，或锚点被修改）。
- 验证建议类型：阅读型、行为型、对照型、观察型、结构型（只建议，不执行）。
- 无修改声明（原样出现在报告末尾）：

> 本次审计未修改、未执行、未应用任何规则处置。

## 9. 噪声控制

排序：高置信 → 高影响 → 保护项 → 中置信 → 低置信。低置信集中放附录，相同模式可分组，不重复原文与证据，不把候选信号全量列出。每个面板只回答一个问题，一条建议只对应一个动作，不输出冗长施工步骤。

## 10. 质量检查

- 动作不超过 Risk Ceiling；低置信没有方向性建议；保护项没有删除或降级建议；
- 每条建议都有 Judgment 证据；不生成自动应用指令；`execution_authorized` 始终为 `false`；
- 范围与假设完整；覆盖账目可加总且 `unjudged` 有原因；`disposition_ledger` 与 coverage 对账；`verdict_confidence_matrix`／`flag_details`／`action_counts` 与明细对账；高置信在前；保护项单列；低置信不冒充结论；`manual_additions` 可追溯；`mixed_rules` 有子记录或阻塞原因；`revision_log` 与 `audit_snapshot_hash` 完整；无修改声明存在。
