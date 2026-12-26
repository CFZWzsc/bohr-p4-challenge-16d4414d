---
name: lunzheng-consistency-auditor
description: 面向科研手稿与数据附表的论文论证逻辑与跨章节一致性审查工具，执行句级锚定抽取、发言角色隔离、数值统计口径对账、四类问题定性与非阻塞契约收口，交付中文同行评审报告与 <= 22,528 B 的结构化 result.json。
---

# 论文论证逻辑与跨章节一致性审查工作流（LunzhengAuditor）

## 1. 适用边界与审查铁律

- **触发范围**：`/input` 提供科研论文全文（PDF/MD/TXT/DOCX/HTML/JSON）、数据表（CSV/TSV/XLSX）或文献材料及 `/input/case.json`、`/input/task.md`，需要核查论点主张、证据支撑、推理链条、引用边界与跨章节口径一致性。
- **不越界声明**：不开展纯语言润色、查重或学术不端定性、参考文献排版格式修正、原始个体数据统计复算或期刊选刊建议。
- **三态诚实裁决与零凑数空数组**：严格区分 `verified_defect`（双端或句级原文坐实的缺陷）、`unverified_or_omitted`（方法未报告或外部被引原文未随包提供，状态标 `to_verify`，**未报告绝不等同于做错**）、`verified_consistent`（经核对前后吻合的合规项）。当某维度或整篇论文确无真实缺陷时，对应问题数组**必须诚实输出 `[]`**，严禁臆造缺陷充数。
- **四类问题定性与五类发言角色防误报**：
  - 每条问题显式归入四类之一：`factual_error`（事实/数值冲突）、`insufficient_evidence`（证据不足/结论超数据/因果越界）、`normative_issue`（统计或承诺报告缺失/悬空引用）、`advisory_suggestion`（建设性完善意见）。
  - 区分五类发言角色：`author_claim`（作者主张）、`cited_opinion`（转述他引观点）、`explicit_hypothesis`（显式反事实或未来假设）、`control_or_sensitivity`（预设阴性对照或敏感性分析）、`explicit_limitation`（作者已主动承认的局限）；**后四类严禁误判为作者自相矛盾**，须列入 `false_positive_exclusions`。
- **中文分析、原语种引文与零造数修订**：报告与分析字段一律用严谨中文；所有逐字短引（`verbatim_quote` / `quote_a` / `quote_b`，`<= 160` 字符）必须原样摘自源稿连续文本（禁翻译、改写或拼句）；每条 `suggested_fix` 必须落到具体锚点句子（写明补何证据、改哪句表述、降哪项结论强度），**严禁编造原稿未出现的实验数字或文献**。
- **极简工具禁令**：`run_python_or_shell` **仅允许**执行阶段 1 `scan` 与阶段 3 `finalize --autofix` 两条指令；**严禁**运行 `ls`、`list_dir`、`head`、`cat`、`grep`、`python3 -c` 试探，**严禁**读取 `/skills/weekly-skill/scripts/*.py`、`cli/*.py` 或 `shencha_engine/*.py` 源码。

## 2. 按需参考手册（本规程已内聚常规判据，常规稿件无需逐一打开参考文件）

| 参考文件 | 按需查阅场景 |
|---|---|
| `references/cross_section_and_voice_rubric.md` | 复杂多表跨节对账、五类发言角色边界或引用三层可得性细则 |
| `references/stats_reconciliation_and_severity.md` | SAMPL 统计五元组极性核验、三维严重度映射与落句修订模板 |
| `references/contract_schema_and_degradation.md` | 嵌套 JSON Schema 契约、22 KiB 分级压紧与残缺/扫描件异常降级 |

## 3. 五轮三阶段确定性收敛规程（预算 64 轮 / 900 秒 / 单轮 16,384 tokens）

### 阶段 1 · 确定性全文解析、句级锚定与线索扫描（第 1 轮）
```bash
python3 /skills/weekly-skill/cli/shencha_cli.py scan --input /input --work /app/work --out /app/output
```
- 离线无截断提取 `/input` 全部文稿与附表（连接双栏 PDF 断行连字符、识别无文本扫描页），按九类规范章节赋予稳定句级锚点（`[ABS-01]`、`[MET-02]`、`[TBL-01]` 等），输出紧凑简报 `/app/work/audit_brief.md`、完整分句与附表索引 `/app/work/indexed_manuscript.txt`（超长稿件自动分片并在简报给出 `read_targets`）及 `/app/output/section_metrics_ledger.csv`。
- 可读稿件下本步**绝不预写空壳 `result.json`**；仅在输入缺失、JSON 损坏或纯扫描无文本层时直接写出诚实降级 `result.json`（此时直接汇报限制并结束）。

### 阶段 2 · 单轮精读与双核心产物分轮直出（第 2–4 轮）
1. **第 2 轮单次并行精读（`read_file`）**：同轮一次性读取 `/app/work/audit_brief.md` 与 `read_targets` 所列全部分句文件（若上下文未完整给出 `/input/case.json` 或 `/input/task.md` 则一并读取）。`indexed_manuscript.txt` 已无损收录全部正文与表格行，**切勿再重复读取 `/input/*` 原文件或额外遍历 `references/*.md`，本轮读完第 3 轮立即写报告！**
2. **第 3 轮直出高密度中文评审报告（`write_file`）**：单独写入 `/app/output/argument-review-report.md`（**采用紧凑表格 + 要点清单，目标 `6–12 KB`，禁写冗长过渡套话以防单轮超 16K 截断或网关超时**），依次呈现：① 全文覆盖与无截断审计；② 核心主张、限定条件与发言角色表；③ 坐实缺陷逐条拆解（双端异锚点 `anchor_a != anchor_b`、原语种短引、四类问题标签、三维严重度判据 `impacts_core_conclusion / remediable_by_text_edit / impacts_reproducibility` 与落句修订）；④ 报告缺失与待复核项（`to_verify`）；⑤ 正面核验一致项与反误报排除表；⑥ 六类基础面（`factual_verification / citation_support / methodological_design / statistical_reporting / argument_chain / academic_reporting_norms`）及案例声明 `review_facets` 覆盖矩阵。
3. **第 4 轮直出紧凑结构化结果（`write_file`）**：单独写入 `/app/output/result.json`（**每字段精炼直述，主动控制在 `10–16 KB`，硬上限 `22,528 B`**）：
   - 根层保留 `/input/case.json` 的 `case_id`，并 100% 覆盖 `output_contract` 声明的全部根键及诚实的 `sources`、`uncertainty`、`missing_information`、`change_log`。
   - `review_report` 等摘要键仅写 `250–380` 字精炼中文综述并指向 `/app/output/argument-review-report.md`，**严禁把长篇 Markdown 正文重复塞入 JSON**。
   - `status` 取简报推荐的契约完成态枚举（默认 `"answered"`，若契约限定 `complete/...` 则严格遵从）；无真实缺陷的列表如实保持 `[]`。

### 阶段 3 · 非阻塞契约收口、22 KiB 保真压紧与伴生同步（第 5 轮）
```bash
python3 /skills/weekly-skill/cli/shencha_cli.py finalize --input /input --work /app/work --out /app/output --autofix
```
- 恒定以退出码 `0` 非阻塞运行，绝不覆盖智能体实质判断：自动提升误嵌套契约键、对齐运行时 `status` 枚举、核验逐字短引并自动贴合 `>= 0.90` 空白标点微差、检查异锚点与修订零造数、优先折叠重复长摘要以无损保护 `suggested_fix` 与引文在 `<= 22,528 B` 内，并同步生成 `logic-review.md`、`argument-map.json`、`coverage-map.json`、`cross-section-matrix.csv`、`findings-checklist.csv` 及契约声明路径产物。
- 只要返回 `"ok": true` 且 `within_22kb_cap: true`，**立即停止一切工具调用**，直接输出简明中文审稿总结；仅当提示缺失必填键或引文失配时做一次针对性修补并复跑。

## 4. 异常降级与离线自检

- 缺失输入、空 `{}`、损毁 JSON、纯扫描无文本 PDF 或缺章残稿均诚实记入 `missing_information` 与 `uncertainty` 并 `exit 0`，绝不猜测或补造实验结论。
- 离线 10 场景自检：`python3 -B /skills/weekly-skill/cli/shencha_cli.py --selftest`；三态安全入口：`python3 -B /skills/weekly-skill/scripts/run_skill_safe.py --case <case.json> --output <result.json>`。
