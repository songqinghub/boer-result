# Traceable Methods Writing

将实际科研材料中的步骤、参数、实验口径和限制整理为可直接编辑的方法与实验章节。由加载 Skill 的执行者完成材料判读和写作，工具生成清点、候选和核验证据。

## 安装与调用

解包后顶层应有 `SKILL.md`。平台作者入口是 `/app/submission/SKILL.md`，平台安装于 `/skills/weekly-skill`。脚本需要 Python 3.10+，兼容 UTF-8/UTF-8 BOM。Python 脚本路径用安装目录的绝对路径，目录参数可指向独立案例目录。原生查看、编辑和渲染工具依案例格式启用。

在任意 PowerShell 工作目录，替换 `$skill` 为实际解包的绝对路径。结果写入调用位置的 `work`，样例源码保持可复用。

```powershell
$skill = 'E:/absolute/installed-skill'
$sample = Join-Path $skill 'examples'
$reports = Join-Path $PWD 'work'
python "$skill/scripts/inventory_materials.py" --input "$sample/input" --out "$reports/inventory.json"
python "$skill/scripts/extract_params.py" --input "$sample/input" --out "$reports/extract.json"
python "$skill/scripts/validate_output.py" --case "$sample/input/case.json" --output "$sample/output" --review "$sample/review.json" --extract "$reports/extract.json" --out "$reports/validation.json"
```

| 命令 | 参数与默认值 | 结果 |
|---|---|---|
| `inventory_materials.py` | `--input /input`，重复 `--file` 限定案例内相对路径，省略则扫描 | 原相对路径、控制/文本/原生/未知类型、处理状态、显式内嵌研究节点和读取问题 |
| `extract_params.py` | 同上，`--max-bytes 262144` 是每文件读取上限 | 候选、明确的生效或实测记录、同范围未决冲突、异常及省略项 |
| `validate_output.py` | `--case /input/case.json`，`--output /app/output`，`--review` 和 `--extract` 指向工作报告 | 八项机器核查与原件回读动作。供作者浏览，原任务决定最终文件 |
| 三个命令的输出 | `--out -` 为 UTF-8 标准输出，指定路径则写 JSON 并创建父目录 | 确认输出位置可写 |

退出 0 表示该命令未发现其可判定的错误。退出 2 表示参数错误或报告含读取异常、省略、验收错误。可读部分仍留在报告中。参数候选中的未决科学冲突不单独改变提取器的退出码。输出目录权限错误由操作系统报出，可改用标准输出或另一个获准目录。

清点只读取常见文本和可读性探测，不会递归打开附件。案例根 `case.json`、`task.md`、`task.txt` 及 `task_file` 为控制文件。原契约认定的研究附件可位于 `data/task.md`，内嵌研究节点可用 `research_pointers` 传入并保留原位置。其他形式的研究声明由执行者按任务直接读。目录遍历、外部链接和路径穿越受路径规则约束。

提取器读 UTF-8 文本中的赋值、简单配置、JSON、JSONL、CSV/TSV。复杂配置继承、运行缓存、原生 PDF/Excel、编译期默认值和科学语义由执行者回读。结构化文件超过上限时保留省略报告，可用原尺寸重跑或用原生工具查看。候选状态依据明确的状态字段，范围不全时由执行者核对。

验收器可识别文档化的 result schema、必填字段、内外置文件声明和工作回读条目。语义动作、人审结论和未识别的契约声明须手工核对。非文本格式需要相应编辑器及真实渲染工具。无工具时记录受影响的文件和原件页，保存现有可编辑结果。具体处置见 [失败处置](resources/failure-handling.md)。

示例入口见 [最小示例](examples/minimal-example.md)。实现和合成材料为本次编写，使用 Python 标准库。PDF、Office 等原生工具由执行环境提供，安装包未分发它们。
