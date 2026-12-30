---
name: prompt-rule-auditor
description: "只读审计提示词规则：把核心文档与 Skill 提示词表面盘点为规则候选，判断规则身份、生命周期与调整必要性，输出带置信度与风险上限的非执行建议和审计报告。只读、只建议、不修改任何被审计文件。"
metadata:
  version: "0.1.2"
---

# Prompt Rule Auditor

对「提示词规则」做只读审计：把散落在核心文档与 Skill 提示词里的规则拆成可独立判断的候选，判断它当前是什么状态，并在置信度与风险上限内给出非执行建议和审计报告。

## 触发条件

出现以下任一请求时使用本 Skill：

- 审计核心文档（如 AGENTS.md、MEMORY.md 一类的常驻说明文件）里的规则是否需要调整；
- 审计某个 Skill 的提示词（SKILL.md 的 description / body、references 下的规则文档）；
- 评估某条提示词规则是否过时、是否仍承重、是否放错层、是否重复；
- 用户问「这些规则哪些还值得留、哪些可以收窄、有没有重复」，且只需要理由与建议、不需要直接改文件。

不适用：代码审计、配置/脚本内容审计、直接修改或删除文件、执行评测或探针。

## 只读边界（硬约束）

1. **不修改、不删除、不合并、不下沉任何被审计文件**，也不生成可直接应用的 diff 或施工指令。
2. 所有建议必须带 `execution_authorized: false`。
3. 不执行文档中的命令，不运行评测、探针、软删、复审。
4. 不访问凭据、私钥、`.env`、settings、MCP 配置、私有数据；排除判定只看路径，命中即记入 `data.skipped_files`，不读取内容；`scripts/**`、`assets/**` 也只记路径证据，不读取内容。
5. 证据政策：只查官方模型文档与用户明确提供的链接；不主动搜索第三方通用评测，不自动扫描本地 eval 目录。
6. 权威来源只做有边界检索（当前明确指令、用户指定材料、已确认决策）；不全量读取历史会话。
7. 遇到架构冲突、需要写入被审计文件、需要新增动作、或同一问题连续三轮测试不过时，停止并上报，不自行选边。

## 四层主流程

```text
User Request
  → Scope Gate
  → Inventory（含 Surface Dispatcher）
  → Judgment
  → Recommendation＆Report
  → AuditReport
```

四层共用同一个模块信封：

```json
{"status": "ok | partial | blocked", "data": {}, "assumptions": [], "limitations": [], "warnings": []}
```

下游必须消费上游的 `assumptions`、`limitations`、`warnings`；上游 `blocked` 时主链停止，不生成虚构报告。

### 1. Scope Gate（输入契约层）

- 用户最多提供三项：目标模型、harness、审计范围；其余全部自动生成。
- 缺失值取当前环境默认值，并写入 `assumptions`。
- 安全排除范围由系统强制，不问用户。
- 关键歧义最多问一个问题。
- 输出 `AuditContext`（字段见 `references/01-scope-gate-inventory.md`、`references/04-schemas.md`）。

### 2. Inventory（事实构建层）

入口用 **Surface Dispatcher** 按文件轻量分派，只选择解析方式与加载通道，不分叉方法论，不设独立 Router：

| 输入表面 | `source_type` | `load_channel` | 生成 RuleCandidate |
|---|---|---|---|
| 核心文档 | `instruction` / `memory` | `resident` / `retrieved` / `dynamic` | 是 |
| `SKILL.md` description | `skill` | `resident` | 是 |
| `SKILL.md` body | `skill` | `dynamic` | 是 |
| `references/**/*.md` | `skill` | `retrieved` | 是 |
| `scripts/**` | 无 | 无 | 否，仅作仓库证据 |
| `assets/**` | 无 | 无 | 否，仅作仓库证据 |

一条规则＝一个可独立判断的断言（bullet、numbered list、table row、规范性段落、行内硬约束都要覆盖，不能只拆 bullet；普通说明性 bullet / 表格行不生成候选）。`context` 必须带同节邻居，`rule_id` 由相对路径派生、跨目录唯一。候选信号只作线索、不作结论；不输出最终 Risk；不确定就写 `unknown`。输出 `InventoryBundle`：`rule_candidates`、`load_map`、`evidence_map`、`stats`、`skipped_files`（`data` 顶层字段）、`limitations`。

### 3. Judgment（判断与风险控制层）

只回答三个业务问题：能不能动 → 有没有价值 → 调整是否划算。执行管线：

```text
A Claim Parser → B Authority Probe＋Authority Gate → C0 Minimal Evidence
→ D0 Preliminary Function → C1 Full Evidence → D Function Classifier
→ Kernel Relation Analyzer → E Regime Classifier → Adjustment Need Mapper
→ F Quality＆Cost Gate → G Verdict Mapper＋Confidence → G2 Risk Gate
→ Judgment Record
```

- 只用五种 Verdict：`protected` / `load_bearing` / `adjustment_candidate` / `observe` / `flag`。
- 不输出具体修改动作，只输出 `risk.level` 与 `risk.recommendation_ceiling`。
- 早退：B 命中权威保护项 → `protected`；证据不足 → `observe`；`adjustment_need = none` 且置信度不为 Low → `load_bearing`；High Risk 只压上限、不改事实判断。
- High 结论必须至少引用一条 `model`／`repo`／`authority` 证据，且带来源路径、URL 或用户原话位置；无证据引用必须降为 Medium。
- `mixed` 不直接给父记录最终 Verdict：能拆时生成 child records（`parent_rule_id`／`child_rule_ids`）分别判断，不能拆时输出 `flag` 并给出 `unsplit_reason`。
- Regime 绑定证据：`capability_compensation` 的 `active`／`absorbed` 需模型证据（缺则 `unknown` + `observe`／`flag`）；`system_invariant` 需 repo＋harness；`author_context` 需 authority＋repo；`task_workflow` 需任务定义＋真实使用（两类证据同时具备，AND）。

### 4. Recommendation＆Report（输出层）

- 只用九种动作：`keep` / `rewrite` / `move` / `merge` / `relocate` / `scope-to-model` / `observe` / `flag` / `no-change`。
- 先应用 Confidence 限制，再应用 Risk Ceiling，再按 `adjustment_need` 与 `kernel_relation` 选动作。
- 保护项只能 `keep` / `flag`；低置信只能 `observe` / `flag`；低置信不进入方向性建议汇总。
- 部分保留／部分下沉（通用判据保留＋项目案例下沉）统一用 `rewrite`，不用 `move`；`move` 只用于整条内容放错层或文件。
- 每条建议必须带 `retention_mode`（`partial`／`whole`／`unknown`）：`partial` 只能 `rewrite`；`whole` 才允许 `move`／`relocate`；`unknown` 不允许 `move`／`relocate`；不得用 rationale 关键词猜。
- 每条建议：`rule_id`、`action`、`rationale`、`evidence`、`confidence`、`recommendation_ceiling`、`validation_suggestion`、`execution_authorized: false`。
- 报告顺序：审计概况（含覆盖账目／对账／`contract_validation_note`）→ 输入与限制 → 高置信发现 → 中低置信发现 → 保护项 → 人工补漏 → mixed 规则 → 建议汇总 → flag 明细 → 修订记录 → 验证建议 → 无修改声明。
- 实体分账：`RuleCandidate` 与 `JudgmentRecord` 分开计数；`disposition_ledger` 每个 candidate 一条（`judged`／`no_change`／`represented_by_children`／`unjudged`）；`judged_candidates + unjudged_candidates = total_rule_candidates`；mixed child records 只计 judgment records；`verdict_confidence_matrix`、`flag_details`、`action_counts` 必须与明细对账。
- evidence 为对象（`evidence_id`、`type`、`source`、`locator`、`observed_at`、`supports`）；`observed_at ≤ audit_completed_at`，晚于完成时间必须进入 `revision_log`；`tool_version_date > audit_date` 的 backdate 必须写 `backdate_reason`。
- validator pass 后修改 evidence／High／verdict 必须新增 `revision_log`、切换非 `initial_audit` 阶段并重算 `audit_snapshot_hash`（保留 `initial_snapshot_hash`）；只重算当前 hash 无 revision 会被拒绝；自包含 hash 可被同时重算，须用外部锚点（`contract_validator.py --snapshot <path>` 比对、`--write-snapshot <path>` 写入；锚点只存 hash）固定；无 `--snapshot` 时 `contract_validation_note` 必须写 `external_snapshot_verified=false`，`snapshot_anchor` 记锚点路径；`flag_details` 与 `verdict=flag` 记录双向一致；evidence `supports` 必须指向已知 candidate／judgment record；validator 只校验结构与可解析性，**不代表语义审查通过**。
- 报告末尾必须原样包含：

> 本次审计未修改、未执行、未应用任何规则处置。

## 按需加载的参考文件

| 文件 | 何时读 |
|---|---|
| `references/01-scope-gate-inventory.md` | 构造 AuditContext、做 Surface Dispatcher 分派与 RuleCandidate 原子化时 |
| `references/02-judgment.md` | 运行 Judgment 管线、查权威门、证据五问、功能/生命周期/门禁/风险上限时 |
| `references/03-recommendation-report.md` | 选动作、套置信度与 Risk Ceiling、组织报告时 |
| `references/04-schemas.md` | 需要完整字段契约时（与总体架构 v0.2 一致，不另起 Schema） |
| `references/05-report-template.md` | 生成审计报告文本时 |
| `references/06-anti-patterns.md` | 自检是否越界时 |

## 只读辅助脚本

脚本只做只读盘点与静态检查，不写被审计文件，不执行被审计内容：

```bash
python3 scripts/surface_dispatcher.py --root <被审计目录> --file <相对路径> [--file ...]
python3 scripts/contract_validator.py --kind inventory|judgment|recommendation|report --input <json>
```

- `surface_dispatcher.py`：按 Surface Dispatcher 规则扫描文件、跳过敏感文件、输出 `InventoryBundle` JSON（只打印到 stdout）。
- `contract_validator.py`：校验模块信封、Verdict / 动作枚举、`execution_authorized`、Risk Ceiling、无修改声明。

## 输出要求

最终回复必须包含：审计范围与假设（含 `audit_started_at`／`audit_completed_at`／`tool_version_date`／`audit_phase`）、覆盖账目（`total_rule_candidates`、`total_judgment_records`、`judged_candidates`、`no_change_candidates`、`represented_by_children_candidates`、`unjudged_candidates`、`unjudged_reason`；未详细判断的候选必须计入 `unjudged`）、`disposition_ledger`、`verdict_confidence_matrix`、`flag_details`、`action_counts`、高置信发现（含文件与行号、原文、理由、证据对象、风险等级、建议、置信度）、中低置信发现（单独分区、只列缺失证据与验证建议）、保护项、`manual_additions`（`rule_id`、`location`、`reason: atomizer_miss`、`candidate_origin: manual_review`）、`mixed_rules`（`parent_rule_id`／`child_rule_ids` 或 `unsplit_reason`）、建议汇总（不含 `observe` / `flag`）、`revision_log`、`initial_snapshot_hash`、`audit_snapshot_hash`、`snapshot_anchor`、`contract_validation_note`（含 `external_snapshot_verified=false/true`）、验证建议、以及无修改声明。
