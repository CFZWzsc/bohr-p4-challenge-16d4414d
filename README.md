# LunzhengAuditor — 论文论证逻辑与跨章节一致性审查 Skill

面向科研手稿（PDF / Markdown / TXT / DOCX / HTML / JSON）及附表（CSV / TSV / XLSX）的离线审稿套件，专注于抽取作者主张、隔离非作者发言角色、核验跨章节数值与因果口径、校准三维严重度，并输出可独立复核的中文同行评审报告与紧凑 `result.json`（`<= 22,528 B`）。

## 目录结构

- `SKILL.md`：高信噪比中文智能体操作规程（严格三阶段收敛、零试探脚本调用）。
- `cli/shencha_cli.py`：主命令行驱动（`scan` / `finalize --autofix` / `--selftest`）。
- `scripts/run_skill_safe.py`：三态离线安全入口（正常 / 缺失 / 空输入恒定 `exit 0`）。
- `shencha_engine/`：模块化纯标准库优先引擎（`models.py`、`doc_loader.py`、`claim_indexer.py`、`report_finalizer.py`、`selfcheck_runner.py`）。
- `references/`：三份渐进式中文审查手册（跨章节与发言角色、统计口径与严重度、契约与异常降级）。
- `environment/resources.yaml`：容器预装工具与产物清单。
- `samples/seagrass_sediment_case/`：滨海海草床蓝碳沉积纯文本合成示例与 `samples/example_walkthrough.md`。

## 快速离线复现

```bash
# 1. 运行 10 项内置正负对抗自检
PYTHONDONTWRITEBYTECODE=1 python3 -B cli/shencha_cli.py --selftest

# 2. 运行三态安全入口
PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/run_skill_safe.py \
  --case samples/seagrass_sediment_case/case.json \
  --output /tmp/safe_out/result.json
```

## 依赖与约束

- 仅依赖 Python 3.10+ 标准库；可选解析库（`fitz`、`pypdf`、`docx`、`openpyxl`）均封装在 `try/except ImportError` 中并具备纯标准库回退，严格离线无网络请求。
- 无二进制文件、无符号链接、无预制评测答案。
