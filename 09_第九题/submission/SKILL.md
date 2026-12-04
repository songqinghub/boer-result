---
name: traceable-methods-writing
description: Write, revise or align academic Methods and Experiments sections from supplied code, configuration, logs, datasets, tables and paper pages. Use for evidence-grounded chapters, scoped edits, bilingual text, protocol reconstruction, and parameter or reproducibility audits that require an editable manuscript.
---

# 方法与实验章节写作

读取 `/input/case.json`、`/input/task.md` 或案例指定的任务说明，再打开科研原件。从正式产物反查实际运行，按原契约在 `/app/output` 交付可编辑正文、指定外部文件及 `result.json`。将计划、候选、核验表和中间件写入 `/app/work`。评分环境安装到 `/skills/weekly-skill`。合成例只用于学习接口。

## 锁定交付和阅读顺序

1. 原样读取 `case_id` 的 JSON 值和类型。把 `output_contract` 中每个字段、类型和位置抄到工作清单，核对章节范围、语言、受众、格式和编辑位置。打开 [交付契约](resources/result-contract.md) 判断正文内嵌和文件路径。把题中示例值留在任务说明。内嵌研究资料按原 JSON Pointer 取证。遇到不同字段名，按原任务给的路径直接打开，并在工作清单登记。
2. 使用 Python 3.10+ 标准库执行清点和候选提取。工作报告可留在工作区。库外工具按案例启用，例如 PDF 文本工具加原页渲染、表格编辑器、Office 打开和导出。命令如下。

```sh
mkdir -p /app/work /app/output
python3 /skills/weekly-skill/scripts/inventory_materials.py --input /input --out /app/work/inventory.json
python3 /skills/weekly-skill/scripts/extract_params.py --input /input --out /app/work/extract.json
```

3. 阅读 [来源与冲突](resources/provenance.md)。先开正式图表及其登记，再追到真实生成运行，查版本、阶段、组和 split，之后才核对来源值。建立工作参数表，将候选标为采用、历史或未决，按 [参数表](resources/parameter-table.md) 保留原始写法、单位、作用对象和生效锚点。遇到缓存要查生产者，遇到同读数要核对身份。拿到截断、解析错误或原生附件标记时按 [失败处置](resources/failure-handling.md) 继续查读。
4. 先保存有依据的正文和结果骨架。用 [中英文骨架](resources/chapter-skeleton.md) 组织步骤和实验，用 [六要素与证据矩阵](resources/checklist.md) 接通目标位置与原件。局部修改及双语写作时应用 [编辑规范](resources/editorial-style.md)。对每个足以改变正文的冲突或缺口，用 [作者待核](resources/author-queries.md) 写明材料位置、当前可写边界、受影响位置和一条最小问题。将缺件、待判定和工具故障写在契约允许的位置。
5. 从正文反查关键数字、步骤和同口径条件。勘误从指标或步骤查下游依赖，在主指标、未涉及段落和未涉及译句上核对保持一致。制作 `/app/work/review.json` 并运行验收。阅读检查动作和直接打开原件，脚本只覆盖可判定项。涉及 Office、幻灯片、图示时再打开可编辑件及真实渲染的 PDF 或 PNG。按任务规定提交最终文件。

```sh
python3 /skills/weekly-skill/scripts/validate_output.py --case /input/case.json --output /app/output --review /app/work/review.json --extract /app/work/extract.json --out /app/work/validation.json
```

可从 [完整合成示例](resources/worked-example.md) 查看一次从产物登记、脚注到双语正文的流程。退出码和本地运行见 [README](README.md)。
