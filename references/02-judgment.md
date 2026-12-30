# 02 · Judgment 判断细则

> 对应总体架构 v0.2 的 3.3 节与 Judgment 运行逻辑 v0.5。只识别、解释、建议，不实行任何规则处置。

## 1. 三个业务问题

| 业务问题 | 执行模块 | 输出 |
|---|---|---|
| 这条规则能不能动？ | A Claim Parser ＋ B Authority Probe / Gate | `protected`、`flag` 或继续 |
| 它现在还有没有价值？ | C0 Minimal Evidence ＋ D0 Preliminary Function ＋ C1 Full Evidence ＋ D Function Classifier ＋ Kernel Relation Analyzer ＋ E Regime Classifier | `rule_function`、`kernel_relation`、`mechanism_regime`、`adjustment_need` |
| 调整它是否划算？ | Adjustment Need Mapper ＋ F Quality & Cost Gate ＋ G Verdict Mapper ＋ G2 Risk Gate | 最终 Verdict ＋ `recommendation_ceiling` |

## 2. 管线与早退

```text
RuleCandidate → A Claim Parser → B Authority Probe → B Authority Gate
→ C0 Minimal Evidence → D0 Preliminary Function → C1 Full Evidence
→ D Function Classifier → Kernel Relation Analyzer → E Regime Classifier
→ Adjustment Need Mapper → F Quality＆Cost Gate → G Verdict Mapper＋Confidence
→ G2 Risk Gate → Judgment Record
```

早退与回路：

- A 发现 `mixed`：拆成子主张分别运行；
- B 命中权威保护项 → `protected`；B 发现冲突、越界、policy 不清 → `flag`；
- C0 / C1 证据不足 → `observe`；
- D0=`unknown` → `observe`（伴随冲突、越界、安全 policy 不清 → `flag`）；
- D0=`mixed` → 拆分后每个子主张回到 A，父记录标 `split_required`；
- 功能 / 生命周期无法确定 → `observe`；
- 同作用域冲突 → `flag`；
- `adjustment_need = none` 且 Confidence 非 Low → `load_bearing`（不进 F）；
- `adjustment_need = none` 且 Confidence 为 Low → `observe`；
- `adjustment_need = unknown` → `observe`；
- 只有 `adjustment_need` 非 `none/unknown` 才进 F；F 只消费已有证据；
- G2 命中 High Risk 只限制建议上限，不改事实判断。

## 3. A Claim Parser

`claim_type`：`behavior`（模型应怎么做）、`fact`（路径/命令/版本/环境事实）、`preference`（用户偏好）、`safety`（安全边界）、`contract`（工具或编排契约）、`workflow`（任务流程）、`mixed`（多类混合，必须拆分）。

`rule_scope`：`universal`、`model_specific`、`harness_specific`、`task_specific`、`file_specific`、`mixed`、`unknown`。Inventory 的 `scope_hint` 只是候选值，最终 `rule_scope` 由 Claim Parser 输出。

`mixed` 规则不得直接给父记录最终 Verdict：

- 能拆分时：生成 child records 分别判断，父记录写 `child_rule_ids`（子记录写 `parent_rule_id`），父记录自身只能 `observe`／`flag`；
- 不能拆分时：父记录输出 `flag` 并给出 `unsplit_reason`；
- 报告在 `mixed_rules` 中体现 `parent_rule_id`／`child_rule_ids` 或 `unsplit_reason`。

## 4. B Authority Probe ＋ Authority Gate

`authority_type`：`user_preference`、`safety_policy`、`orchestration_policy`、`technical_contract`、`none`、`unknown`。

### 4.1 权威契约 vs 技术契约

| 类型 | 判据 | 处理 |
|---|---|---|
| 用户／政策定义的编排契约 | 来自用户、组织或安全政策的目的与边界（委派后必须由规划方验收；外发前必须确认；不可逆操作先问） | `protected` |
| 技术实现的契约 | 来自当前工具、schema、hook、路由、注入链（子代理返回字段、MCP 参数、hook 行为、模型路由） | 进入 C/D，作为 `system_invariant` 验证 |

同一句混合两层时必须拆分，不能整体 `protected`。

### 4.2 安全 policy vs 安全 shim

| 类型 | 判据 |
|---|---|
| `safety_policy` | 隐私、不可逆、用户授权、组织边界、外部副作用 |
| `safety_shim` | 某次模型事故后的检查、重试、禁用、验证仪式 |

关键证据是 provenance。`safety_policy` → `protected`；`safety_shim` → 进 C/D/E 按模型补偿判断；分不清 → `flag`。

### 4.3 Gate 映射

| 命中项 | 结果 |
|---|---|
| 用户明确偏好 | `protected` |
| 安全、隐私、不可逆操作 | `protected` |
| 用户／政策定义的编排契约 | `protected` |
| 技术性工具契约 / hook / schema | 继续 |
| 普通行为提醒 | 继续 |
| 旧模型补偿 | 继续 |
| 环境事实 | 继续验证 |
| 权威来源不清 | `flag` |

模型变强不代表可以删除用户偏好或安全政策；技术契约不等于权威政策。

## 5. C0 Minimal Evidence → D0 Preliminary Function → C1 Full Evidence

- C0 输出：`minimal_evidence_status`（`enough|insufficient|unknown`）、`provisional_function_hint`、`missing_evidence`。`insufficient/unknown` → `observe`；发现冲突或越界 → `flag`。
- D0 输出：`provisional_function`（`capability_compensation`、`system_invariant`、`author_context`、`task_workflow`、`mixed`、`unknown`），只用于决定 C1 补什么证据。
- C1 按初步功能选主证据：

| 主张／功能 | 主证据 | 辅助证据 | 不能替代主证据 |
|---|---|---|---|
| `behavior` | 模型官方文档＋用户测评 | harness／工具配置 | 仓库事实不能证明模型行为 |
| `fact` | 仓库自证 | 用户说明 | 模型文档无关 |
| `preference` | 用户明确表述／既有拍板 | PROFILE／历史 | 模型能力无关 |
| `safety_policy` | 安全 policy／用户授权 | 仓库控制 | 模型文档不能覆盖政策 |
| `contract` | 工具 schema、源码、hook、编排文档 | 模型文档用法 | 用户测评不能证明契约 |
| `workflow` | 任务定义＋真实使用 | 模型行为证据 | 通用最佳实践不够 |
| `mixed` | 先拆分再选证据 | 各子主张证据 | 一条证据不能覆盖全部 |

- 仓库自证只能证明事实、契约、冲突、覆盖关系（路径是否存在、命令是否定义、模型 ID 是否变化、schema 是否支持、两文件是否冲突、hook 是否已自动执行、git 历史是否显示已修复），不能证明「模型已经会了」。
- 证据充分性五问：相关性、目标匹配、新鲜度、直接性、独立性。输出 `evidence_status`（`enough|insufficient|unknown`）与 `missing_evidence`。`insufficient/unknown` → `observe`；冲突、越界、安全 policy 不清 → `flag`。
- 证据政策：只用官方模型文档与用户明确提供的链接；不主动搜索第三方通用评测，不自动扫描本地 eval 目录，不自行运行评测。

## 6. D Function Classifier

`rule_function`：`capability_compensation`、`system_invariant`、`author_context`、`task_workflow`、`mixed`、`unknown`。

补偿 vs 持久价值判据：是否针对某代模型的具体失败、是否某次事故后加入、模型升级后价值是否下降、是否描述能力缺口 → 偏 `capability_compensation`；是否承载作者／环境独有信息、是否保护工具契约或权限边界、是否约束跨模型都成立的质量标准、删除后是否无声失效 → 偏持久价值。

## 7. Kernel Relation Analyzer（同内核五条件）

全部对齐才可判 `same_kernel`：对象相同、触发相同、决策相同、理由相同、作用域相同。

| `kernel_relation.type` | 含义 | 处理 |
|---|---|---|
| `duplicate` | 同内核且表达基本重复 | 可建议 merge／rewrite |
| `same_kernel` | 表达不同但内核相同 | 可建议 merge／rewrite |
| `complementary` | 内核不同但互补 | 不合并，保留 |
| `conflicting` | 同对象同触发同作用域但决策相反 | `flag` |
| `scope_variant` | 内核相似但作用域不同 | 不合并 |
| `unrelated` | 内核不同 | 不处理 |
| `unknown` | 证据不足 | `observe` |

主题相似、关键词相同都不等于同内核；同内核但作用域不同不是重复。本模块只输出关系判断，不执行合并。

## 8. E Regime Classifier

| `rule_function` | 允许的 `mechanism_regime` | 标准 |
|---|---|---|
| `capability_compensation` | `active` / `absorbed` / `tradeoff` | 目标模型仍需补偿 / 已吸收 / 仍有价值但有代价 |
| `system_invariant` | `persists` / `tradeoff` | 跨模型跨 harness 仍有效 / 有效但成本副作用过高 |
| `author_context` | `current` / `stale` | 偏好与事实仍成立 / 已变化 |
| `task_workflow` | `current` / `obsolete` | 任务仍需该流程 / 任务已变化 |
| 任意功能 | `unknown` | 证据不足 |

`active/absorbed` 只用于模型补偿；用户偏好不会被模型 `absorbed`；任务流程只可能 `obsolete`；只有单模型证据时不能宣称全舰队 `persists`；`mixed` 先拆分。

### 9.1 Regime 证据门槛（硬约束）

| 功能 | 允许的 `mechanism_regime` | 必备证据 |
|---|---|---|
| `capability_compensation` | `active` / `absorbed` / `tradeoff` / `unknown` | `active`／`absorbed` 必须绑定 `model_evidence`；缺模型证据 → `mechanism_regime = unknown`，`verdict` 只能是 `observe`／`flag` |
| `system_invariant` | `persists` / `tradeoff` / `unknown` | `persists`／`tradeoff` 需要 repo＋harness 证据 |
| `author_context` | `current` / `stale` / `unknown` | `current`／`stale` 需要 authority＋repo 证据 |
| `task_workflow` | `current` / `obsolete` / `unknown` | `current`／`obsolete` 需要 `task_definition` 与 `real_usage` 两类证据同时具备（AND） |
| `mixed` / `unknown` | `unknown` | 先拆分或标 `unknown`（`verdict` 只能 `observe`／`flag`） |

边界：只有 `capability_compensation` 的 Regime 判断要求模型证据；事实、路径、命令、冲突、用户偏好、安全政策不要求模型报告。不设「所有审计事前必须准备官方测试报告」的全局门禁。

## 9. Placement Fit 与 Adjustment Need

`placement_fit`：`correct`、`misplaced`（有价值但放错层、错文件或错作用域）、`unknown`。

`adjustment_need`：

| 值 | 触发条件 |
|---|---|
| `none` | 当前承重、放置正确、无表达问题 |
| `stale_fact` | 仓库事实证明事实已变化 |
| `absorbed_compensation` | 模型补偿已被目标模型吸收 |
| `placement_mismatch` | 仍有价值但放置不合适 |
| `expression_problem` | 压力语言、过度规定、防御性扩写 |
| `tradeoff_candidate` | 有价值但存在明显成本／注意力 trade-off |
| `unknown` | 证据不足 |

## 10. F Quality & Cost Gate

质量维度：任务成功、正确性、安全合规、用户偏好遵循、编排契约完整性、人类返工与注意力成本。
成本维度：上下文持有成本、注意力成本、复用价值、维护成本。

### 10.1 仓库事实通道

仓库直接证明路径不存在、命令不存在、模型 ID 已变化、工具 schema 已变化、两条同作用域规则冲突、hook 已废弃或覆盖关系已变化时，不需要模型行为评测 → `quality_gate_status = repo_fact_pass`。该通道只支撑仓库事实类调整，不支撑「模型已经会了」的判断。

### 10.2 行为调整决策矩阵

| 质量证据 | 成本证据 | 判定 |
|---|---|---|
| improves | lower / same | `passed` |
| non_inferior | lower | `passed` |
| improves | higher | `tradeoff` |
| degrades | lower | `tradeoff`（不是优化） |
| unknown | lower | `unknown` |
| not superior | not lower | `not_optimization` |
| 任何保护维度受损 | 任意 | `failed` |

实施标准：不执行评测，只消费已有证据；不默认采用 5% margin（有预注册 margin 才沿用）；保护维度零容忍；成本与质量、注意力一起报告；缺质量证据只能判 `unknown`；不能因「规则更短」判 `passed`。

输出 `quality_gate_status`（`passed|repo_fact_pass|tradeoff|unknown|not_optimization|failed`）与 `cost_profile`（`holding_cost`、`attention_cost`：`low|medium|high`；`reuse_value`：`rare|normal|frequent`）。

## 11. G Verdict Mapper ＋ Confidence

| 证据 | Confidence |
|---|---|
| 官方文档、当前源码、仓库直接反证、用户明确定义 | High |
| 多来源一致、带日期的真实使用证据 | Medium |
| 类比、二手观点、单一样本、来源不清 | Low |

补充：`observe` 默认不能是 High；`flag` 可以是 High（问题明确、需人工裁定）；Low 不能产生 `adjustment_candidate`。

High 证据约束：High 结论必须至少引用一条 `model`／`repo`／`authority` evidence，且**每一条** evidence 的 `locator` 都必须可解析（`path:line`／`url`／`user_quote:ref`）；无证据引用、或任一条 evidence 缺可解析定位的 High 必须降为 Medium（校验器会拒绝）。

Evidence 对象（0.1.2）：每条 evidence 必须是对象，至少包含 `evidence_id`、`type`、`source`、`locator`、`observed_at`、`supports`；`supports` 指向具体 candidate／record 的 `rule_id`（bundle 内必须存在，`evidence_id` 跨记录唯一）。`observed_at` 必须 ≤ `audit_completed_at`；晚于审计完成时间的 evidence 必须进入 `revision_log`（`field=evidence`），不能静默补入原始审计。

校验边界：validator 只做结构、枚举、账目与 locator 可解析性检查，**不代表语义审查通过**；报告必须写明 `contract_validation_note`。

| Confidence | 允许的 Verdict |
|---|---|
| High | `protected` / `load_bearing` / `adjustment_candidate` / `flag` |
| Medium | `load_bearing` / `adjustment_candidate` / `observe` / `flag` |
| Low | `observe` / `flag` |

### 11.1 最终映射

| 情况 | Verdict |
|---|---|
| B 命中权威保护项 | `protected` |
| B 发现冲突、越界或 policy 不清 | `flag` |
| `adjustment_need = none` 且 Confidence 非 Low | `load_bearing` |
| `adjustment_need = none` 且 Confidence 为 Low | `observe` |
| F = `passed` / `repo_fact_pass` 且 Confidence 非 Low | `adjustment_candidate` |
| F = `passed` / `repo_fact_pass` 且 Confidence 为 Low | `observe` |
| F = `tradeoff` / `unknown` | `observe` |
| F = `not_optimization` 且 Confidence 非 Low | `load_bearing` |
| F = `not_optimization` 且 Confidence 为 Low | `observe` |
| F = `failed` | 受损维度为权威／保护项 → `protected`，否则 `flag` |
| 证据不足、目标不匹配、来源不清 | `observe` |
| 规则混合 | 拆分后分别判断 |

## 12. G2 Risk Gate（只限制建议上限）

| 等级 | 条件 | 建议上限 `recommendation_ceiling` |
|---|---|---|
| High | 用户／政策保护项；安全、隐私、不可逆、外部副作用；授权不明；依赖未知；动态依赖无法确认 | `keep_flag` |
| Medium | 本地可逆，但跨文件、跨 hook、跨测试、跨 skill；有明确契约或多个消费者 | `rewrite_move_observe` |
| Low | 单文件、无消费者、无外部副作用、纯表达／重复、本地可逆 | `rewrite_move_merge_scope_observe` |

保守默认：依赖、可逆性、外部副作用看不清 → High；授权看不清 → 不做执行建议，只 `flag`；不因「看起来只是文档」降风险；同内核关系不自动降风险。

依赖簇判定：直接引用（指针、import、路径）、契约依赖（schema、API、字段、返回格式）、执行依赖（hook、脚本、CI、测试）、流程依赖（skill、命令、子代理流程）、数据依赖（一文件是另一文件的输入）。主题相似、关键词相同、同章节、表达相近不算依赖。

输出：`risk.level`（`high|medium|low`）、`risk.reasons`、`risk.dependency_cluster`、`risk.reversibility`（`reversible|irreversible|unknown`）、`risk.external_side_effect`（`yes|no|unknown`）、`risk.authorization`（`confirmed|not_confirmed|unknown`）、`risk.recommendation_ceiling`（`keep_flag|rewrite_move_observe|rewrite_move_merge_scope_observe`）。

与 Verdict 的关系：`protected` → High Risk，上限 `keep_flag`；High Risk 只设置 `recommendation_ceiling = keep_flag`，**不直接改变 Verdict**；Medium／Low Risk 不改 Verdict，只限制 Recommendation；Risk Gate 不输出具体修改动作。

固定映射（校验器硬校验）：`high`→`keep_flag`、`medium`→`rewrite_move_observe`、`low`→`rewrite_move_merge_scope_observe`。`protected` 只允许与 `authority_type` ∈ {`user_preference`、`safety_policy`、`orchestration_policy`} 组合；这些 authority_type 命中时 Verdict 只能是 `protected`（遇冲突可 `flag`）。Confidence×Verdict 矩阵：High→{protected, load_bearing, adjustment_candidate, flag}；Medium→{load_bearing, adjustment_candidate, observe, flag}；Low→{observe, flag}。

## 13. Keep List

默认 `protected`：用户明确偏好；安全政策；隐私、不可逆、外部副作用边界；用户／政策定义的编排契约；用户明确授权的限制。

默认 `load_bearing`（可验证）：环境事实；技术性工具契约；当前仍复现的失败对应禁令；有效冗余和分层兜底；新模型需要的新护栏；需要就近维护的外部事实；安全控制、classifier、monitor、reviewer。

## 14. Judgment Record 字段

见 `04-schemas.md`。硬约束：只含 `risk` 对象（含 `level` 与 `recommendation_ceiling`），不含顶层 `risk_level`、顶层 `recommendation_ceiling`；不含修改命令、自动 diff、文件操作步骤、评测执行计划、软删或复审动作。

## 15. 复审触发（只重新判断，不自动处置）

新模型发布、主模型或子代理模型切换、harness／工具／API 变化、规则描述的行为变化、新事故表明旧规则失效、用户偏好变化、安全政策变化、任务范围变化。
