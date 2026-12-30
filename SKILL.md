---
name: manuscript-argument-consistency-reviewer
description: 对学术论文全文与附表执行无截断句级锚定、五语境防误报隔离、跨章节数值与显著性极性核对、引用可得性分级及 PRISMA 2020/RoB 2/GRADE 核验，按动态 output_contract 交付中文审稿报告与 <= 21,500 B 的 result.json。
---

# 论文逻辑论证与跨章节一致性全证据审查规程

## 1. 适用范围、输入别名与核心红线

- **受理格式（严格离线）**：原生解析 `/input` 中 `.pdf`、`.docx`、`.md`、`.txt`、`.rst`、`.tex`、`.html`、`.csv`、`.tsv`、`.xlsx`、`.json`、`.yaml` 及 `case.json` 内联稿件（`manuscript_text` / `paper_text` / `full_text` / `source_text` / `sections`）；所有可选依赖均带纯标准库降级。
- **元数据与契约别名**：
  - 案例标识：`case_id` / `id` / `task_id`
  - 动态契约：`output_contract` / `output_schema` / `expected_output` / `schema` / `contract`
  - 审查维度：`review_facets` / `facets` / `audit_facets` / `check_items` / `checklist` / `audit_dimensions` / `evaluation_dimensions` / `rubric_items`
- **职责边界**：聚焦主张抽取、证据支撑、推理链、引用边界与跨章节口径一致性；不负责纯语言润色、查重与学术不端定性、参考文献排版、原始个体数据重算或选刊建议。
- **语种分工与零编造底线**：
  - 分析说明、缺陷机理、严重度依据与修订建议全部用严谨中文；
  - 所有逐字引文（`quote` / `verbatim_quote` / `quote_a` / `quote_b`）必须摘自源稿原语种连续子串，严禁翻译、改写或拼句；
  - 修订稿严禁捏造原稿未出现的实验样本量、百分比、效应量或精确 `p` 值，严禁按标签臆测未读内容。

## 2. 五类语境隔离、三态裁决与引用三层边界

### 2.1 五类发言语境防误报分流（须记入 `false_positive_exclusions`）
将任意差异升级为缺陷前，必先判别句子语境，严禁将后四类误判为作者自相矛盾：

| 语境 (`voice`) | 典型特征 | 审查处置 |
| :--- | :--- | :--- |
| `author_claim` | 本文结论、摘要断言、方法声明、引言承诺 | 纳入跨章节与证据强度核查 |
| `attributed_citation` | `Author et al. (Year) reported...`、`prior work`、`前人研究` | 第三方文献观点，**绝不判为作者自相矛盾** |
| `explicit_hypothesis` | `We hypothesize`、`Hypothetically`、`under a hypothetical`、`假设情形` | 显式假定或反事实推演，**绝不与实测基线对立报错** |
| `control_or_sensitivity` | `negative control`、`abiotic blank`、`placebo`、`sham`、`对照组` | 有意设置的质控对比；文表一致时记为 `consistent_confirmed` |
| `explicit_limitation` | `remain important limitations`、`we did not perform`、`本研究局限` | 作者主动披露边界；不指责隐瞒，核查结论是否同步降级 |

### 2.2 三态诚实裁决与干净稿件空数组保障
- **`verified_inconsistency`**：经原文逐字证据（跨节冲突须配异锚点 `anchor_a != anchor_b`）坐实的数值、显著性、因果、承诺或悬空引用问题。
- **`reporting_omission_unverifiable`**：稿件未披露细节或输入未附被引文献全文；**未报告绝不等同于做错**，状态标 `to_verify`，严禁拉高至 `high`/`critical`。
- **`consistent_confirmed`**：经双端原文确认口径一致或对照合理的正面核验项。
- **诚实零缺陷铁律**：绝不凑数造错；若某维度或全文确实严密一致，须如实输出 `findings: []` 并在 `consistent_items` / 覆盖矩阵留存核验锚点。

### 2.3 引用支持三层可得性规范
1. **`dangling_citation`**：正文出现标号（如 `[9]`）但文末 `References` 缺失对应条目 -> 内部坐实缺陷（`factual_error`，通常 `low`）。
2. **`reference_entry_only_no_fulltext`**：`References` 有条目但 `/input` 未附全文 -> **严禁断言“引用不支持”**，记为 `reporting_omission_unverifiable`（`to_verify`）并写入 `uncertainty`。
3. **`available_in_input`**：输入包内已附被引原文 -> 双向逐句核对后方可判定支持或歪曲。

## 3. 证据锚定四要素、三维严重度校准与领域不变量

### 3.1 四要素可复核结构与锚点溯源
每条坐实问题必须具备四要素（详见 `references/severity_and_evidence_rubric.md`）：
1. **精细坐标与异锚点**：标注精确坐标（`D1.ABS.P01.S01`、`D2.TBL.P01.S01`、页码/行号/表行），禁止只写章节名；跨节矛盾必须 `anchor_a != anchor_b` 且引文与所标锚点一致。
2. **双向原语种逐字短引**：主句与对照句均附连续原文短引（`quote` / `quote_a` / `quote_b`）。
3. **清晰分类与三维严重度判据**：
   - 类型枚举：`factual_error`、`cross_section_inconsistency`、`methodology_evidence_mismatch`、`unsupported_claim`、`logical_leap`、`advisory_suggestion`、`needs_verification`/`not_reported`、`consistent_confirmed`。
   - 必须提供三因子 `severity_rationale`（`impacts_core_conclusion` / `remediable_by_text_edit` / `impacts_reproducibility`），严禁全标 `medium`：
     - **`critical` / `high`**：主结局数值冲突、显著性反转（结果 `p >= 0.05` 或 CI 跨 0/跨 1 而结论宣称显著或 `p < 0.01`）、观察性设计作直接因果定论、CI 倒置、PRISMA 算术不守恒、RoB 2 短板违规。
     - **`medium`**：初筛与分析样本混用（方法已交代剔除但摘要未拆分）、引言承诺分析结果缺席、GRADE 定级失算、局部逻辑跳跃。
     - **`low`**：孤立悬空引用、SAMPL 裸报 `NS`/`p > 0.05`、次要未报告项（`to_verify`）。
     - **`info`**：正面一致确认（`consistent_confirmed`）或透明化建议。
4. **落句修订与验收标准**：明确目标锚点句、降级或同步替换表述与 `acceptance_criterion`，**绝不补造原稿不存在的新数字**。

### 3.2 六维核查轴与领域不变量（详见 `references/cross_section_and_prisma_checks.md`）
同步覆盖全部声明 `review_facets` 与六类基础面（`factual_verification`、`citation_support`、`methodological_design`、`statistical_reporting`、`argument_chain`、`academic_reporting_norms`）：
- **六条跨节轴**：① 摘要↔结果↔附表数值与样本守恒；② 显著性与跨零/跨一 CI 极性反转；③ 方法设计↔讨论/结论因果强度校准；④ 引言承诺↔结果交付（含讨论承认缺席双锚点配对）；⑤ 表格↔正文及阴性对照核对；⑥ 局限披露↔结论降级一致。
- **领域不变量**：
  - **SAMPL / CI**：核验 `lo <= point <= hi` 与精确 `p` 值规范；
  - **PRISMA 2020**：核验四条流量守恒（`identified - duplicates = screened`、`screened - excluded = assessed`、`assessed - excluded_ft = included`、`sum(reasons) = excluded_ft`）；
  - **Cochrane RoB 2**：核验五域木桶短板底线，禁用总分求和，区分 `No information` 与未执行；
  - **GRADE**：核验起点（RCT 高 / 观察性低）与五降三升（仅观察性研究可升级）。

## 4. 动态契约绑定、诚实状态与六项伴生交付物

- **契约全键落实**：兼容键值字典、字段数组、JSON Schema（`properties`/`required`）及嵌套 `fields`；完整覆写 `case_id` 与全部根键。结构必选键（`manuscript_coverage`、`coverage_map`、`facet_verdicts`、`summary`、`sources`、`evidence`）严禁留空 `{}`/`""`；无缺陷列表如实允许 `[]`。
- **诚实 `status` 绑定**：可读稿件审毕遵从 `index` 推荐的 `recommended_status`（默认 `"answered"`，若契约指定 `"completed"`/`"complete"`/`"success"` 则对齐）；**严禁对正常审毕稿件输出 `"partial"`**。仅缺失（`"missing_input"`）、空/损毁输入（`"empty_input"`）或扫描无文本/截断（`"partial"`）时诚实降级并披露范围边界。
- **六项可复核交付物（`/app/output/`，详见 `references/contract_aliases_and_companions.md`）**：
  - 预写：`section-numeric-snapshots.csv`（阶段 1 `index` 生成）；
  - 直出：`argument-review-report.md`（第 3 轮）、`result.json`（第 4 轮，控容 `<= 21,500 B`）；
  - 同步伴生：`cross-section-matrix.csv`、`typed-findings.json`、`synchronized-revisions.md`（阶段 3 `audit --autofix` 依据 `result.json` 生成，绝不覆盖智能体内容）。

## 5. 五轮确定性闭环与极简工具纪律

**强制工具与写入红线**：
- `run_python_or_shell` **仅允许**执行第 1 轮 `index` 与第 5 轮 `audit --autofix`；**严禁**执行 `ls`/`list_dir`/`cat`/`head`/`grep`/`findstr`/`python3 -c` 或读取 `/skills/weekly-skill/scripts/*.py` 源码。
- 所有 `/app/output/*` 文件**仅允许使用 `write_file` 写入**；**严禁**用 Bash heredoc（`cat << 'EOF'`）或临时 Python 脚本写报告或 `result.json`。
- **严禁同轮写入两份大文件**，避免突破单轮 16,384 tokens 导致参数截断。

1. **第 1 轮 · 无截断索引与数值快照预写（`index`）**
   ```bash
   python3 /skills/weekly-skill/scripts/run_skill.py index --input /input --work /app/work --output /app/output
   ```
   stdout 仅返回 `<= 2 KB` 摘要，预写 `section-numeric-snapshots.csv`，产出 `/app/work/audit_brief.md`（含 `output_contract`、`recommended_status`、`review_facets`、`read_targets`、预警线索与全章节短引）及 `/app/work/indexed_manuscript.md`（超 `45 KB` 自动分片 `manuscript_chunk_01.md`…）。若 `fallback_written: true`，直接汇报输入边界并结束。
2. **第 2 轮 · 单轮并行精读全文与契约（`read_file`）**
   同轮并行读取 `/input/case.json`、`/input/task.md`（若存在）、`/app/work/audit_brief.md` 及 `read_targets` 所列全部分句文件。表格已无损融入索引文本，**无需再单独读取 `/input/*.csv` 或 `/app/output/*.csv`**，读完即进第 3 轮。
3. **第 3 轮 · 单独直出中文深度审稿报告（`write_file`）**
   仅写 `/app/output/argument-review-report.md`（紧凑高密度，目标 `6–14 KB`），含：覆盖与无截断审计、核心主张与五语境表、双锚点坐实缺陷（附三维严重度与落句修订）、信息缺失与外部引文待复核项、一致确认与反误报排除表、声明维度+六类基础面覆盖矩阵。
4. **第 4 轮 · 单独直出紧凑结构化结果（`write_file`）**
   仅写 `/app/output/result.json`（目标 `10–18 KB`，硬顶 `21,500 B`）：落实 `case_id` 与全部 `output_contract` 根键；若含 `review_report` 类摘要键仅写精炼综述并指向 `/app/output/argument-review-report.md`。
5. **第 5 轮 · 非破坏性九重审计、无损控容与伴生同步（`audit --autofix`）**
   ```bash
   python3 /skills/weekly-skill/scripts/run_skill.py audit --input /input --work /app/work --output /app/output --autofix
   ```
   提升误嵌套契约键、校验必填键/声明维度/异锚点/双向逐字短引（`>= 0.90` 自动微调）与锚点溯源、阻断修订编造新数字、无损压紧至 `<= 21,500 B` 并同步伴生文件。**一旦返回 `"ok": true`，无论有无 warnings 均立刻停止全部工具调用**，直接输出简洁中文总结；仅 `"ok": false` 时按 `hard_errors` 一次修补并复跑。

## 6. 离线校验、独立示例与参考文档

- **10 场景对抗自检**：`python3 /skills/weekly-skill/scripts/run_skill.py --selftest`
- **独立样例演练**：`python3 /skills/weekly-skill/scripts/run_skill.py oneshot --input examples/alpine_glacier_runoff_review --work /app/work --output /app/output`
- **按需参考手册**：
  - `references/severity_and_evidence_rubric.md`
  - `references/cross_section_and_prisma_checks.md`
  - `references/contract_aliases_and_companions.md`
