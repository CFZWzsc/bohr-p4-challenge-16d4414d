# 动态契约映射、22 KiB 预算控制与异常降级规程

## 1. 四类运行时 `output_contract` 自动适配

阶段 1 `scan` 与阶段 3 `finalize` 自动解析 `/input/case.json` 的四种常见契约结构，不硬编码固定字段名：

1. **键值说明字典**：`{"review_report": "string", "findings": "array", ...}` → 过滤 JSON Schema 元键后保留全部业务根键。
2. **字段名或对象数组**：`["case_id", "findings"]` 或 `[{"name": "findings", "type": "array"}]` → 提取每项名称及 `type == "path"` 的显式产物路径。
3. **JSON Schema**：含 `properties` 与 `required` → 合并全部属性键，并自动识别 `properties.status.enum` 或 `type == "object"` 约束。
4. **嵌套 `fields` 包装**：`{"fields": [...]}` 或 `{"fields": {...}}` → 递归展开至根层键表。

阶段 3 `--autofix` 会将误放于 `deliverables`/`output`/`report` 子对象内的契约键无损提升至 `result.json` 根层，同时**完整尊重合法的空数组 `[]`**。

## 2. `status` 运行时状态映射

- **完整可读稿件**：默认填 `"answered"`；若契约显式声明 `status` 枚举（例如 `["complete", "partial", "insufficient_input"]`），自动映射至枚举内首个完成态词（优先序：`answered > complete > completed > success > ok`）；若契约要求 `status` 为对象，自动生成 `{"code": "success", "reason": ""}`。
- **部分截断 / 局部页面无文本层**：诚实标 `"partial"`，并在 `coverage_map` 与 `uncertainty` 列明已读与未读页码。
- **输入目录缺失 / 空 `{}` / 纯扫描无文本 PDF**：标 `"insufficient_input"`，退出码保持 `0`。
- **`case.json` 语法损坏**：标 `"failed"`，仍落盘合法 JSON，退出码保持 `0`。

## 3. `result.json <= 22,528 B` 分级无损压紧策略

- 完整深度中文同行评审全文写入 `/app/output/argument-review-report.md`（不占 `result.json` 字节）；`result.json` 的 `review_report` 键仅放精炼执行摘要与报告路径。
- 若 `result.json` 超过 `22,528 B`（22 KiB），阶段 3 自动执行三阶压紧：① 切换紧凑分隔符（零信息损失）；② 将完整未删减副本归档至 `/app/output/extended-audit-appendix.json`，并温和裁剪单字段超长重复阐述（保留全部契约根键、锚点、逐字短引与核心修订要点）；③ 仅在极端冗长时截断超长列表尾部并在附录保留全集，确保最终 `result.json` 严格 `<= 22,528 B`。

## 4. 六类基础检查面与异常降级表

无论案例自定义何种 `review_facets`，报告与 `coverage-map.json` 均须回应六类基础面：`factual_verification`（事实核验）、`citation_support`（引用支持）、`methodological_design`（方法设计）、`statistical_reporting`（统计报告）、`argument_chain`（论证链）、`academic_reporting_norms`（学术规范）。

| 异常输入情形 | 确定性处置 |
|---|---|
| 长论文超单次读取上限 | `scan` 自动切分 `manuscript_chunk_01.txt`… 并写入 `read_targets`，防止静默截断 |
| 纯扫描版 PDF 无文本层 | 检测 `pages_with_text == 0`，不臆测图像内容，直接降级 `insufficient_input` |
| 可选依赖缺失（`fitz`/`pypdf`/`docx`/`openpyxl`） | 所有可选导入均包在 `try/except ImportError`，自动回退至纯标准库解析 |
| 章节缺失（如缺 Methods/References） | 仅审已有章节，缺席章节入 `missing_information` 与 `not_checked`，绝不补写 |
