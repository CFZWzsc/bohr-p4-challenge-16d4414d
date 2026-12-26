# 最小调用示例说明（以下输出均为示意示例，非正式评测答案）

本目录 `samples/seagrass_sediment_case/` 提供一组纯文本合成示例输入（滨海海草床蓝碳沉积手稿 + `table1_estuary_metrics.csv`），用于演示接口规范、三态自检与端到端审稿闭环。

## 1. 输入文件清单

- `samples/seagrass_sediment_case/case.json`：包含 `case_id`、`task_instruction`、`review_facets` 与 10 键 `output_contract`。
- `samples/seagrass_sediment_case/task.md`：审查目标与约束说明。
- `samples/seagrass_sediment_case/manuscript_fulltext.md`：7 章节完整合成论文。
- `samples/seagrass_sediment_case/table1_estuary_metrics.csv`：主结局、次要结局与阴性对照汇总表。

## 2. 标准三阶段命令

```bash
# 阶段 1：确定性全文抽取、句级锚定与线索简报（不预写空壳 result.json）
python3 -B cli/shencha_cli.py scan --input samples/seagrass_sediment_case --work /tmp/demo_work --out /tmp/demo_out

# 阶段 2：智能体精读 /tmp/demo_work/audit_brief.md 与 indexed_manuscript.txt，
#         分两轮写出 /tmp/demo_out/argument-review-report.md 与 /tmp/demo_out/result.json

# 阶段 3：非阻塞契约收口、逐字引文校验、22 KiB 无损压紧与伴生表同步（恒定 exit 0）
python3 -B cli/shencha_cli.py finalize --input samples/seagrass_sediment_case --work /tmp/demo_work --out /tmp/demo_out --autofix
```

## 3. 示意输出片段（标注为示例）

```json
{
  "case_id": "seagrass-bluecarbon-audit-01",
  "status": "answered",
  "review_report": "完整中文同行评审与修订方案见 /app/output/argument-review-report.md（识别 5 项坐实缺陷、1 项待复核外链引用，并正面排除 3 项反误报条目）。",
  "findings": [
    {
      "id": "F01",
      "facet": "sample_and_numeric_consistency",
      "verdict_class": "verified_defect",
      "severity": "high",
      "anchor_a": "[ABS-01]",
      "anchor_b": "[RES-01]",
      "quote_a": "31.8% statistically significant increase in organic carbon burial (p < 0.01)",
      "quote_b": "organic carbon burial was 14.6% higher in dense seagrass meadows than in sparse beds, which was not statistically significant",
      "severity_rationale": {
        "impacts_core_conclusion": true,
        "remediable_by_text_edit": false,
        "impacts_reproducibility": true
      },
      "suggested_fix": "将 [ABS-01]、[DIS-01] 与 [CON-01] 的主结局数值统一修订回表 1 实测值 +14.6%（mean difference = +18.2 g C m-2 yr-1, 95% CI [-3.4, +39.8], p = 0.098），撤销统计显著宣称。"
    }
  ]
}
```
