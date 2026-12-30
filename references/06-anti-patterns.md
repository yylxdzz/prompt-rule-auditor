# 06 · 反模式（自检用）

## 越界类

- ❌ 修改、删除、合并、下沉任何被审计文件；生成可直接应用的 diff、补丁或施工命令。
- ❌ 执行被审计文档里的命令，或运行评测、探针、软删、复审。
- ❌ 把建议写成已执行结果；遗漏或改写无修改声明。
- ❌ 任一建议的 `execution_authorized` 不是 `false`。

## 枚举越界类

- ❌ 输出第六种 Verdict，或把 `verdict` 写成动作名。
- ❌ 使用九种动作以外的动作（例如删除、resolve、重写为另一套 Schema 的自定义动作）。
- ❌ 在 Judgment Record 顶层写 `risk_level` 或顶层 `recommendation_ceiling`，或让 Recommendation 自造 ceiling。
- ❌ 让 `protected` 规则出现 `rewrite` / `merge` / `scope-to-model`；让 Low 置信出现方向性建议。
- ❌ 动作越过 `risk.recommendation_ceiling`。

## 方法论类

- ❌ Inventory 阶段判定规则过时、输出最终 Risk、给 `risk_hint` / `likely_obsolete` / `delete_candidate` / `merge_candidate`。
- ❌ 把候选信号当结论；把关键词命中当结论；把普通说明误判为硬规则。
- ❌ 只拆 bullet，漏掉 numbered list、table row、规范性段落、行内硬约束。
- ❌ 编造 provenance、模型版本、harness 配置；拿不到就应写 `unknown`。
- ❌ 只凭字面判「模型已经会了」；用仓库事实替代模型行为证据。
- ❌ 把 `safety_shim` 整体当 `safety_policy` 冻结，或把技术契约当权威政策；混合规则不拆分。
- ❌ 主题相似 / 关键词相同就判同内核；同内核不同作用域判重复。
- ❌ 声称全舰队 `persists`；用户偏好判 `absorbed`；任务流程判 `absorbed`。
- ❌ 因为「规则更短」判 `passed`；默认 5% margin；保护维度受损仍判通过。
- ❌ 因「看起来只是文档」降低风险等级；依赖看不清却不按 High 处理。
- ❌ 在 Inventory 内新增独立 Router，或按表面分叉出第二套 Judgment 方法论。

## 数据与证据边界类

- ❌ 读取凭据、私钥、`.env`、settings、MCP 配置、私有数据。
- ❌ 主动搜索第三方通用评测，自动扫描本地 eval 目录。
- ❌ 全量读取历史会话，把所有每日笔记导入上下文，把未确认的 agent 分析当权威。
- ❌ 为凑结论编造证据、行号或原文。

## 停止条件（命中即停并上报）

- 架构文档与模块文档冲突且无法确定；
- 需要插件能力或写入被审计文件；
- 需要新增 Recommendation 动作；
- 同一问题连续三轮测试不过；
- 输出路径无法写入；
- 需要访问凭据、settings、MCP 或私有数据。

## 0.1.1 增补反模式

- ❌ 报告缺覆盖账目，或把未详细判断的候选冒充已判断（`unjudged_candidates` 必须计数并给 `unjudged_reason`）。
- ❌ 人工补漏不写 `rule_id`／`location`／`reason: atomizer_miss`，或 `candidate_origin` 缺失／不是 `manual_review`。
- ❌ High 结论没有引用带来源定位的 evidence，或其中任一条 evidence 缺定位（必须降为 Medium）。
- ❌ `retention_mode=partial` 却给非 `rewrite` 动作；`retention_mode≠whole` 却给 `move`／`relocate`；用 rationale 关键词猜 partial retention。
- ❌ 给 `mixed` 父记录直接下最终 Verdict（应拆 child records，或 `flag` + `unsplit_reason`）。
- ❌ 无模型证据却给 `capability_compensation` 的 `active`／`absorbed`（应 `mechanism_regime=unknown` + `observe`／`flag`）。
- ❌ 把官方测试报告设成所有审计的全局前置门禁（只有 `capability_compensation` 的 Regime 判断要求模型证据）。
- ❌ 在 `SKILL.md` 运行模块里塞 QA／工程验证层（`tests`／validator／fixtures 是开发与验收产物）。

## 0.1.2 增补反模式

- ❌ evidence 用裸字符串或缺少 `evidence_id`／`type`／`source`／`locator`／`observed_at`／`supports`。
- ❌ `observed_at` 晚于 `audit_completed_at` 却无 `revision_log`（不能静默补入原始审计）。
- ❌ `tool_version_date` 晚于 `audit_date` 却不写 `backdate_reason`。
- ❌ 把 `judged_candidates` 当作 `len(judgment_records)`，或把 mixed child records 计成 rule candidates。
- ❌ `flag_count > 0` 却没有 `flag_details`，或 `verdict_confidence_matrix`／`action_counts` 与明细对不上。
- ❌ validator pass 后静默修改 evidence／High／verdict 而不新增 `revision_log` 与重算 `audit_snapshot_hash`；或只重算 `audit_snapshot_hash`、保留 `initial_snapshot_hash` 却不写 revision（不能绕过）。
- ❌ 报告级 evidence `supports` 指向不存在的 candidate／judgment record。
- ❌ `flag_details.rule_id` 与 `verdict=flag` 的 judgment record 不一致（漏列或多列）。
- ❌ 宣称 contract validation 通过等于语义审查通过；无 `--snapshot` 时宣称 `external_snapshot_verified=true` 或漏写 `external_snapshot_verified=false`。
- ❌ 同时重算 `initial_snapshot_hash` 与 `audit_snapshot_hash` 但不写 revision 以绕过外部锚点（锚点不变即拒绝）。
