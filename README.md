# prompt-rule-auditor

只读审计提示词规则的 Skill。版本：**v0.1.2**。

它帮助使用者判断：`AGENTS.md`、`MEMORY.md`、`SKILL.md` 与 `references/` 中的规则，哪些仍然承重，哪些可能已经过时、重复、冲突或放错位置，并给出理由和非执行建议。**它不修改任何被审计文件。**

---

## 1. 为什么做这个 Skill

Agent 的核心文档会随着模型升级、工具变化和项目演进不断累积规则。时间一长，文档很容易出现三类问题：

1. **旧模型补偿残留**：规则曾经在补弱模型的能力缺口，但新模型已经不需要；
2. **规则膨胀**：每次事故都新增一条“必须／不得”，文档越来越厚，上下文成本越来越高；
3. **规则失真**：路径、命令、工具契约、用户偏好或项目事实已经变化，但文本没有更新。

人工逐条审查这些文档既慢又难以保持一致。`prompt-rule-auditor` 把审查过程拆成可复用的四层框架，用模型判断规则价值，用只读脚本提供事实和校验，最终输出可复核的审计报告。

---

## 2. 实际业务痛点

### 痛点 1：文档越长，不代表 Agent 越可靠

大量规则会持续占用上下文，导致：

- 注意力被稀释；
- 过度确认、过度验证；
- 输出节奏僵硬；
- 强模型反而被旧规则限制。

### 痛点 2：分不清“承重墙”和“旧补丁”

有些规则必须保留，例如用户偏好、安全边界、环境事实、编排契约；有些规则只是旧模型能力不足时留下的脚手架。两者混在一起，容易误删，也容易继续堆积。

### 痛点 3：人工审计依赖经验，难以复现

人工审查通常存在：

- 漏看规则；
- 证据引用不完整；
- 同一规则重复判断；
- 不同人结论不一致；
- 无法解释为什么建议调整。

### 痛点 4：审核与处置容易混在一起

很多“瘦身”流程一边审计一边直接改文件，缺少风险控制。`prompt-rule-auditor` 明确把审计与处置分开：**只给理由和建议，不执行修改。**

---

## 3. 解决方案

### 3.1 四层运行框架

```text
Scope Gate
  → Inventory
  → Judgment
  → Recommendation＆Report
```

| 层 | 解决的问题 | 输出 |
|---|---|---|
| Scope Gate | 本次审计针对哪个模型、哪套 harness、哪些文件 | `AuditContext` |
| Inventory | 文件里有哪些规则候选、如何加载、来源和依赖是什么 | `RuleCandidate`、`LoadMap`、`EvidenceMap` |
| Judgment | 规则是否受保护、是否仍有价值、是否需要调整、调整是否划算 | `JudgmentRecord` |
| Recommendation＆Report | 在置信度和风险上限内给建议，并组织成报告 | `Recommendation`、`AuditReport` |

### 3.2 只审提示词规则

审计对象是提示词表面：

- 核心文档；
- `SKILL.md` 的 description 与正文；
- `references/**/*.md`。

`scripts/`、`assets/`、模板和测试文件不是规则候选；它们只可作为路径、契约或依赖证据。

### 3.3 三种证据来源

每条判断都尽量绑定三类证据：

```text
模型证据：官方模型文档、用户提供的测评或报告
仓库证据：当前文件、配置、源码、工具契约、冲突关系
权威证据：用户原话、安全政策、已确认决策
```

涉及“模型是否已经吸收旧补偿”时，必须有模型证据；路径、命令、冲突、用户偏好和安全政策则分别由仓库或权威证据支持。

### 3.4 五种判断状态

```text
protected             权威或系统边界，默认保留
load_bearing          当前仍有明确价值
adjustment_candidate  有证据支持调整
observe               证据不足或存在 trade-off
flag                  冲突、越界或需要人工裁定
```

### 3.5 九种非执行建议

```text
keep
rewrite
move
merge
relocate
scope-to-model
observe
flag
no-change
```

所有建议都带：

```json
{
  "execution_authorized": false
}
```

---

## 4. 运行框架详解

### 4.1 Scope Gate：最小输入

使用者最多提供三项，全部可省略：

| 输入 | 默认值 |
|---|---|
| 目标模型 | 当前运行模型 |
| Harness | 当前运行环境 |
| 审计范围 | 当前环境提供的核心文档集合 |

其余信息由系统补全，并记录假设。敏感文件、凭据、settings、MCP 配置默认排除，不读取内容。

### 4.2 Inventory：确定性盘点

Inventory 通过 Surface Dispatcher 识别输入表面：

| 输入 | 处理 |
|---|---|
| 核心文档 | 生成 RuleCandidate |
| `SKILL.md` description／body | 生成 RuleCandidate |
| `references/**/*.md` | 生成 RuleCandidate |
| `scripts/**`、`assets/**` | 不生成 RuleCandidate，只记录路径证据 |

每条候选保留：

- 原文与位置；
- 同节上下文；
- 加载通道；
- provenance；
- 依赖关系；
- 上下文成本；
- 高精度候选信号。

脚本信号不是结论，只用于提醒模型重点检查。

### 4.3 Judgment：证据驱动判断

Judgment 按以下顺序运行：

```text
解析主张
  → 权威保护检查
  → 证据充分性检查
  → 规则功能分类
  → 同内核规则比较
  → 生命周期判断
  → 调整必要性判断
  → 质量与成本门禁
  → 风险上限
```

规则功能分为：

```text
capability_compensation  模型能力补偿
system_invariant         系统不变量
author_context           用户偏好、环境事实、质量 bar
task_workflow            任务流程
mixed                    混合规则，先拆分
unknown                  证据不足
```

生命周期按功能分别判断，例如：

- 模型补偿：`active / absorbed / tradeoff / unknown`
- 系统不变量：`persists / tradeoff / unknown`
- 作者上下文：`current / stale / unknown`
- 任务流程：`current / obsolete / unknown`

### 4.4 Recommendation＆Report：建议与呈现

Recommendation 先应用 Confidence 限制，再应用 Risk Ceiling，最后选择动作。

Report 按以下顺序组织：

1. 审计概况与覆盖账目；
2. 高置信发现；
3. 中低置信发现；
4. 保护项；
5. 人工补漏；
6. mixed 拆分；
7. 建议汇总；
8. flag 明细；
9. 修订记录；
10. 验证建议；
11. 无修改声明。

报告必须明确：

> 本次审计未修改、未执行、未应用任何规则处置。

---

## 5. 适合什么场景

- 模型升级后，想检查旧规则是否仍然必要；
- 核心文档越来越长，想识别重复、冲突和放错层的规则；
- 想区分用户偏好、安全边界与旧模型补偿；
- 想审计某个 Skill 的提示词规则；
- 想要理由、证据和建议，但不想自动修改文件。

## 6. 不适合什么场景

- 直接自动删除或改写规则；
- 审核脚本实现质量；
- 审核业务数据是否正确；
- 运行端点探针或模型评测；
- 替代人工对高风险规则的最终裁定。

---

## 7. 安装

本目录即 Skill 目录，未自动安装。手动安装时把整个 `prompt-rule-auditor-v0.1.2/` 目录复制到目标环境的 skills 目录下，保留 `SKILL.md` 在目录根部：

```bash
cp -r prompt-rule-auditor-v0.1.2 <workspace>/skills/prompt-rule-auditor
```

运行脚本只需 Python 标准库；`surface_dispatcher.py` 读取 YAML frontmatter 时，如环境有 PyYAML 则使用，否则退化为最小解析。

---

## 8. 触发方式

可以直接对 Agent 说：

- “审计一下当前核心文档里的规则。”
- “检查 `MEMORY.md` 是否有过时、重复或冲突规则。”
- “按 Step5 审计这份 Skill 的提示词。”
- “只审 `SKILL.md` 和 `references/`，不要审脚本。”
- “给出理由和建议，不要修改文件。”

---

## 9. 输出示例

一条典型建议：

```json
{
  "rule_id": "MEMORY-0042",
  "action": "rewrite",
  "retention_mode": "partial",
  "rationale": "通用判据仍有价值，但项目案例应下沉到项目文档。",
  "confidence": "medium",
  "recommendation_ceiling": "rewrite_move_observe",
  "validation_suggestion": "在真实任务中观察改写后是否减少上下文占用且不改变行为。",
  "execution_authorized": false
}
```

---

## 10. 目录结构

```text
prompt-rule-auditor-v0.1.2/
├── SKILL.md
├── README.md
├── references/
│   ├── 01-scope-gate-inventory.md
│   ├── 02-judgment.md
│   ├── 03-recommendation-report.md
│   ├── 04-schemas.md
│   ├── 05-report-template.md
│   └── 06-anti-patterns.md
└── scripts/
    ├── surface_dispatcher.py
    └── contract_validator.py
```

---

## 11. 脚本用法

```bash
python3 scripts/surface_dispatcher.py --root <被审计目录> [--file <相对路径> ...] [--audit-context <json>]

python3 scripts/contract_validator.py --kind inventory|judgment|recommendation|report --input <json|-> [--judgments <json>] [--snapshot <anchor.json>] [--write-snapshot <anchor.json>]
```

### surface_dispatcher.py

- 只读文件；
- 只向 stdout 输出 JSON；
- 先按路径分类，再读取内容；
- 排除敏感文件；
- `scripts/**`、`assets/**` 不生成 RuleCandidate；
- 越界路径跳过并记录。

### contract_validator.py

- 校验 ModuleResult 信封；
- 校验枚举、Confidence×Verdict、Risk×Ceiling、动作矩阵；
- 校验 `execution_authorized=false`；
- 校验报告计数、flag 明细、evidence 定位、revision 与 snapshot；
- `--snapshot` 用于外部快照锚点校验；
- `--write-snapshot` 只在校验通过后写入 hash 锚点，不写被审计内容。

退出码：

| 退出码 | 含义 |
|---|---|
| 0 | 通过或正常输出 |
| 1 | 契约校验失败 |
| 2 | 输入格式或文件错误 |

---

## 12. 已知限制

- Inventory 的 provenance 不读 git history，统一为 `unknown`；
- `estimated_tokens` 为字符数 ÷ 2 的粗估；
- 规则原子化是确定性启发式，可能漏掉无线索的口语化规则；
- 候选信号依赖当前环境，只作线索；
- Judgment 的语义判断由模型执行，脚本只做结构校验；
- 不执行评测、探针、软删或复审；
- 不搜索第三方通用评测；
- 不扫描本地 eval 目录；
- 无外部 snapshot anchor 时，只能声明结构校验通过，不能宣称不可变性已外部验证。

---

## 13. 版本说明

- **v0.1.2**：补齐时序契约、RuleCandidate／JudgmentRecord 分账、evidence 对象、disposition ledger、verdict×confidence 对账、revision log 与外部 snapshot anchor。
- **v0.1.1**：增加覆盖账目、人工补漏追溯、High evidence 定位、retention_mode、mixed 父子记录和 Regime×证据门槛。
- **v0.1.0**：首个版本，实现四层主流程、Surface Dispatcher、五种 Verdict、九种动作和非执行边界。
