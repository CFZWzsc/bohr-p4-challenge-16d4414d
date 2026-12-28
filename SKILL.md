---
name: manuscript-argument-consistency-reviewer
description: 对学术论文全文执行主张抽取、跨章节数值与逻辑一致性审定、语境消歧（区分作者论断、转述文献、对照组与假设情景）以及 PRISMA 2020、Cochrane RoB 2 与 GRADE 不变量核验，按动态 output_contract 输出可复核的审稿报告与紧凑 result.json。
---

# 论文论证与跨章节一致性审查指南

本技能面向完整学术文稿（PDF、Markdown、TXT、DOCX、CSV、JSON）的逻辑论证与前后口径核查，聚焦主张—证据对齐、推理链严密性与跨章节一致性，不涵盖语言润色、查重、参考文献排版或原始数据重算。

## 运行契约与文件路径

- 输入源：`/input/case.json`（含 `case_id`、`task_instruction`、动态 `output_contract` 及可选 `review_facets`）、`/input/task.md` 与同目录论文/表格材料。
- 工作区：`/app/work/indexed_manuscript.md`（无截断全文句级锚点文本）、`/app/work/audit_brief.md`（契约与机器预警简报）、`/app/work/alignment_alerts.json`。
- 交付物：`/app/output/result.json`（须覆盖 `output_contract` 全部根键与 `case_id`，最终 UTF-8 体积严控 `<= 21,500 B`）及契约要求或配套的 Markdown 审稿报告（如 `/app/output/argument-review-report.md`）。

## 两步工具闭环与深度审稿规程

### 第一步：无截断索引与机器预警（`index`）
先执行离线索引，避免直接截断长文或遗漏表格：
```bash
python3 /skills/weekly-skill/scripts/run_skill.py index --input /input --work /app/work --output /app/output
```
命令 stdout 仅输出 `<= 2 KB` 的紧凑统计 JSON。随后阅读 `/input/case.json`、`/input/task.md`（若存在）、`/app/work/audit_brief.md` 及完整 `/app/work/indexed_manuscript.md`。严禁仅凭预警摘要替代全文通读。

### 第二步：智能体深度论证审定与双产物撰写
基于全文锚点逐面完成独立学术判断，依次写出 Markdown 审稿报告与 `/app/output/result.json`（长文分次写入以防超长截断）：
1. **动态契约全覆盖**：逐键落实 `/input/case.json` 中 `output_contract`（支持对象键、字段列表或 JSON Schema `properties`/`required`）与全部 `review_facets`，绝不遗漏根键或填错 `case_id`。
2. **四要素可复核问题规范**（详见 `references/severity_and_evidence_rubric.md`）：
   - **逐字引文**：每条问题须附稿件原文精确短引，严禁改写或拼凑句子。
   - **精细锚点**：定位须细化至锚点编号/段落/句号/页码/行号/表号（如 `D1.RES.P03.S02`、`Table 1 Row 4`），禁止只写章节名。
   - **类型与可解释严重度**：准确分类为 `factual_error`（事实错误）、`unsupported_claim`（证据不足）、`logical_leap`（逻辑跳跃）、`cross_section_inconsistency`（跨章节不一致）、`methodology_evidence_mismatch`（方法证据失配）、`advisory_suggestion`（建议性意见）或 `needs_verification` / `not_reported`（待复核/未报告）；严重度必须说明三要素依据（是否动摇主结论、可修正性、可复现性影响），切忌全标中等。
   - **落句修订与验收标准**：给出具体到目标句子的可执行改法与验收判据，**严禁在修订稿中编造原文未出现的新实验数值或统计量**。
3. **反误报与诚实零缺陷红线**：
   - 核查前先辨别语境：作者有意设立的对照组/敏感性分析/消融实验、明确标注的反事实或假设情景、以及归属第三方的转述引用，**绝不误判为作者自相矛盾**。
   - **禁止凑数或预设缺陷**：若稿件在某维度甚至全文经核验逻辑严密、口径一致，应如实输出空的缺陷列表 `[]` 并在一致确认项中记录已核查依据。
   - 严格区分「论文未报告（`not_reported` / `needs_verification`）」与「明确做错（`factual_error`）」，对缺失材料或无法获取的外部引文标注待复核，绝不臆造结论。
4. **六维审查覆盖与领域不变量核验**（详见 `references/cross_section_and_prisma_checks.md`）：
   - 逐项覆及**事实核验、引用支持、方法设计、统计报告、论证链与学术规范**六大维度，并同步核对引言承诺—结果交付、摘要—正文—图表数值口径与置信区间有序性（`lower <= point <= upper`）。
   - 若文稿含系统综述筛选流程，必检 **PRISMA 2020** 流量算术守恒（`identified - duplicates = screened`、`screened - excluded = assessed`、`assessed - sum(reasons) = included`）。
   - 若含 **Cochrane RoB 2** 偏倚评估，必检五域木桶短板底线（总体风险不得低于最差单域，禁用总分求和，区分 `No information` 与未执行）。
   - 若含 **GRADE** 证据定级，必检起点（RCT 高 / 观察性低）与五降三升逻辑（仅观察性研究可升级）。
   - 若含观察性/横断面研究，重点核查讨论或结论是否越界使用因果断言，以及 **SAMPL** 精确 `p` 值、效应量与置信区间规范。

### 第三步：非破坏性契约审计与无损压缩（`audit --autofix`）
写完 Markdown 审稿报告与 `/app/output/result.json`（长文分两轮写出以防超 16K 截断）后运行只读核验与无损压缩：
```bash
python3 /skills/weekly-skill/scripts/run_skill.py audit --input /input --work /app/work --output /app/output --autofix
```
该命令绝不覆盖智能体核心判断，仅核验 `output_contract` 根键与 `case_id`、对 `>= 0.90` 相似度的引文微调空白标点对齐、拦截未锚定引文与修订编造数值，并无损压缩 JSON 至 `<= 21,500 B`（绝不删减引文、锚点、定性与修订建议）。返回 `"ok": true` 后立即停止工具调用并输出简洁总结；仅在 `"ok": false` 时按 `hard_errors` 一次性修正并复跑。

## 状态枚举、异常处理与离线复现

- **诚实完成态**：凡稿件完整可读且已按契约审毕，统一填写 `"completed"`（或契约指定等价完成态如 `"answered"`/`"success"`），**严禁把正常完成的审稿误标为 `"partial"`**。
- **降级与边界态**：仅在输入目录/文件缺失（`"missing_input"`）、空输入无有效正文（`"empty_input"`）、或 PDF 扫描无文本层/明显截断/损坏（`"partial"`）时如实降级，并在 `missing_information` 与 `uncertainty` 中披露未覆盖章节与原因。
- **离线验证与示例**：所有脚本仅依赖 Python 标准库（可选 PDF/Office 解析库均带标准库降级），支持以下校验与示例调用：
  - 自检套件：`python3 /skills/weekly-skill/scripts/run_skill.py --selftest`
  - 示例演练：`python3 /skills/weekly-skill/scripts/run_skill.py oneshot --input examples/alpine_glacier_runoff_review --work /app/work --output /app/output`
- **参考文档**：分级判据与反误报细则见 `references/severity_and_evidence_rubric.md`；跨章节矩阵与 PRISMA/RoB 2/GRADE 细则见 `references/cross_section_and_prisma_checks.md`。

## 边界声明与防截断纪律

- 所有事实与数值判断仅以 `/input` 原始稿件与附表为准，不联网检索、不依赖外部预制答案、不依据标签臆测未读内容。
- 若 `index` 提示扫描版 PDF 或截断风险，必须在报告与 `uncertainty` 中显式划定已核查页码/章节边界，严禁宣称完成全文审查。
- 每条命令仅输出紧凑统计摘要（`<= 2 KB`）；除 `index` 与 `audit --autofix` 外不运行冗长源码探索，将推理预算集中于论证核查与精准修订。
