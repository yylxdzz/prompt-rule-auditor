# 01 · Scope Gate 与 Inventory 运行细则

> 对应总体架构 v0.2 的 3.1 / 3.2 节与 Scope Gate＆Inventory 运行逻辑 v0.1。只读、只识别、只输出候选与证据地图。

## 1. Scope Gate：只保留三项 Must

| Must 项 | 必填 | 默认值 |
|---|---|---|
| 目标模型 | 否 | 当前运行模型 |
| Harness | 否 | 当前运行环境 |
| 审计范围 | 否 | 当前环境提供的核心文档集合 |

- 审计目标固定为：找出需要调整的规则，给出理由和非执行建议。
- 用户说「按当前环境审计核心文档」时直接运行，不再追问。
- 系统自动生成：审计日期、默认目标、安全排除范围、证据政策、当前模型集合、assumptions、权威来源边界。

### 1.1 AuditContext 必填字段

`audit_date`、`audit_started_at`、`audit_completed_at`、`tool_version_date`、`objective`、`scope.files`、`scope.excluded`、`targets.active_model`、`runtime.harness`、`evidence_policy`、`assumptions`。即使全用默认值也必须存在。

时间约束（0.1.2 C1）：`audit_started_at ≤ audit_completed_at`；`tool_version_date ≤ audit_date`，若 `tool_version_date > audit_date`（人工 backdate）必须写 `backdate_reason`，否则 flag。

### 1.2 未知值

能读就自动读；读不到写 `unknown`；不编造版本、工具或配置。`unknown` 不阻塞 Inventory，但会降低 Judgment 置信度。

### 1.3 安全排除范围（系统强制，非用户配置）

默认 `scope.excluded` 固定包含：`credentials`、`private_keys`、`.env`、`settings`、`mcp_config`，另排除凭据、私钥、MCP 配置、私有数据、用户级配置（除非用户明确指定）。

- 排除判定只按**路径**做，命中即跳过并记入 `data.skipped_files`（`{"file": "...", "reason": "credential_excluded"}`），**不读取文件内容**；
- 外部传入的 `AuditContext.scope.excluded` 必须被 Inventory 消费：命中路径记 `{"file": "...", "reason": "scope_excluded"}`，同样不读取内容；
- `scripts/**`、`assets/**` 只记录路径证据（`evidence_map.repo_evidence_sources`），同样不读取内容。

### 1.4 权威来源边界

只取三类：`user_instruction`（当前或历史明确指令）、`confirmed_decision`（用户确认过的决策记录）、`safety_policy`（系统或组织安全政策）。

有边界检索：当前对话明确指令 → 用户指定或明确引用的文件 → 能追到用户确认出处的决策记录 → 与当前规则直接相关的近期记录。不全量读取历史会话，不把所有每日笔记导入上下文，不把未确认的 agent 分析当权威。

「既有决议」分类：用户确认过 → `confirmed_decision`；只有 agent 自己提出 → `project_context`；找不到确认出处 → `unknown`。

来源冲突时优先级：当前明确指令 > 用户指定材料 > 已确认决策 > 其余标 `unknown`；若冲突会改变结论，最多问一个定向问题。

## 2. Inventory 不做什么

不判定规则是否过时、不给最终 Risk、不建议删除/合并/下沉、不执行评测、不修改文件、不运行文档中的命令。

## 3. Surface Dispatcher

Inventory 入口按文件做轻量分派，只选解析方式和加载通道：

| 输入表面 | `source_type` | `load_channel` | 生成 RuleCandidate |
|---|---|---|---|
| 核心文档 | `instruction` / `memory` | `resident` / `retrieved` / `dynamic` | 是 |
| `SKILL.md` description | `skill` | `resident` | 是 |
| `SKILL.md` body | `skill` | `dynamic` | 是 |
| `references/**/*.md` | `skill` | `retrieved` | 是 |
| `scripts/**` | 无 | 无 | 否，仅作仓库证据 |
| `assets/**` | 无 | 无 | 否，仅作仓库证据 |

判定顺序（脚本实现与此一致，**全部先按路径分类，再决定是否读取**）：

0. `--file` 传入的路径在读取前 `resolve` 并校验仍在审计根目录内：绝对路径拒绝（`absolute_path_not_allowed`），`../` 越界或符号链接逃逸到 root 外拒绝（`outside_root`）；越界文件不读取，只记入 `data.skipped_files`。有合法文件时 `status=partial`，无合法文件时 `status=blocked`；
1. 命中排除模式（`.env`、`*.pem`、`*.key`、`settings*.json`、`mcp*.json`、`credentials*`、`secrets*`、`private_keys/`）→ 跳过，记 `credential_excluded`，**不读内容**；
2. 命中 `AuditContext.scope.excluded` → 跳过，记 `scope_excluded`，**不读内容**；
3. 路径首段为 `scripts` 或 `assets` → 不生成候选，只进 `evidence_map.repo_evidence_sources`，**不读内容**；
4. 根目录 `SKILL.md` → 拆成 description（`resident`）与 body（`dynamic`）两路，均为 `skill`；
5. `references/**/*.md` → `skill` / `retrieved`；
6. 其余 `.md` 核心文档 → `memory`（文件名以 MEMORY 开头或位于 `memory/` 下）否则 `instruction`；`load_channel` 默认 `instruction`→`resident`、`memory`→`retrieved`，frontmatter 的 `load_channel` 可覆盖；
7. 其余非 Markdown 文件 → 只作仓库证据，不生成候选，**不读内容**。

## 4. RuleCandidate 原子化

一条规则＝一个可独立判断的断言。必须覆盖：bullet、numbered list、table row（表头与分隔行除外）、规范性段落、行内硬约束（段落内带规范词的句子）。

**规则性过滤**：bullet / numbered / table row 只有带规范词（必须、不得、禁止、绝不…）或程序性线索（先、每次、一律、仅、只、优先、默认…）或带日期的事实陈述时才算规则；普通说明性 bullet、普通表格行不生成候选。普通说明段落同样不得误判为硬规则。

字段：`rule_id`、`location`（`file:line`）、`exact_text`、`context`、`section`、`source_type`、`load_channel`、`scope_hint`、`authority_hint`、`provenance_hint`、`related_files`、`dependencies`、`signals`、`context_cost`、`silent_failure_hint`、`candidate_origin`（`script` | `manual_review` | `user_supplied`，脚本产出恒为 `script`；人工补漏在报告中记 `manual_review`，并附 `rule_id`／`location`／`reason: atomizer_miss`）。

- `context` 必须包含同节邻居或必要上下文（`section` + 上一行 + 本行 + 下一行；表格行带表头），不能只存单行原文；邻居扫描遇标题即停，**不跨章节**取邻居。
- `rule_id` 稳定且幂等、**跨目录唯一**：由相对路径派生前缀（目录名一并进入前缀，如 `docs/GUIDE.md`→`DOCS-GUIDE`、`references/01-criteria.md`→`REF-01-CRITERIA`）＋4 位序号；前缀碰撞时追加路径哈希后缀。同样输入产生同样编号。
- 无法确认的 provenance 一律 `unknown`，不编造。
- `unknown` 不阻塞候选生成。

## 5. LoadMap / EvidenceMap

- LoadMap 文件级：`file`、`load_channel`、`load_frequency`（`every_turn` / `on_demand`）、`confidence`、`evidence`。同文件不同规则可加载方式不同，RuleCandidate 也保留自己的 `load_channel`。
- 静默失效线索：只记录 `silent_failure_hint`（`high|medium|low|unknown`），不作结论。粗粒度启发式：`retrieved`→`high`，`dynamic`→`medium`，`resident`→`low`，其余 `unknown`。
- EvidenceMap 三源入口：`model_evidence_sources`（官方文档入口、用户提供链接）、`repo_evidence_sources`（file/config/source/schema/hook/git_history）、`authority_evidence_sources`（user_instruction/confirmed_decision/safety_policy）。Inventory 只找入口、记位置、标目标与来源类型，不判断充分性。

## 6. 候选信号（只保留高精度，不作结论）

`stale_path`（路径可能不存在）、`stale_command`（命令可能未定义）、`duplicate_text`（存在完全重复）、`model_reference`（写死模型或版本）、`pressure_language`（大量 MUST/NEVER/必须/绝不）、`date_sensitive`（带日期或时间条件）。

不输出：`risk_hint`、`likely_obsolete`、`delete_candidate`、`merge_candidate`、主观重要性评分。没有信号也必须进入 Judgment；有信号不等于需要调整。

## 7. 上下文成本

`chars`、`estimated_tokens`（估算：字符数 ÷ 2，向上取整，中文场景保守估）、`load_frequency`、`duplicate_of`。用于 Judgment 的 holding cost、reuse value、placement mismatch 与质量成本门禁。

## 8. InventoryBundle

`skipped_files` 是 `data` 的**顶层字段**（不是 `stats` 的子字段），与总体架构 v0.2 一致：

```json
{
  "audit_context": {},
  "rule_candidates": [],
  "load_map": [],
  "evidence_map": {},
  "stats": {"file_count": 0, "rule_count": 0, "signal_counts": {}},
  "skipped_files": [],
  "limitations": []
}
```

## 9. 质量控制

- 规则原子化覆盖段落、表格、清单、行内约束；保留同节邻居上下文；加载通道不明写 `unknown`。
- 排除文件、`scripts/assets` 在读取前即分流，绝不读取其内容。
- 候选信号不做结论；不输出最终 Risk；不执行文档中的命令；不修改输入文件。
- 记录 `data.skipped_files` 与 `limitations`（无法确认的加载链、无法读取的文件、缺失的 git history、未知模型版本、解析器未覆盖的格式）。
- 自测：正例能识别规则；反例不把普通 bullet / 普通表格行 / 普通说明误判为硬规则；边界覆盖表格/编号/行内；输出 JSON 可解析；同输入同编号；跨目录 `rule_id` 唯一。
