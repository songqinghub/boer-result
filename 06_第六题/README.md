# academic-language-polish v1.3.0

面向期刊、学位论文、基金、审稿回复、摘要和会议稿的学术润色。给编辑 Agent [SKILL.md](SKILL.md)、实际正文、任务和可用证据。Agent 直接完成六步，先保存可编辑洁净稿，再交逐句表、术语、证据及不确定项。适用纯文本、Markdown、LaTeX 和实际任务所允许的原生格式。纯问答和纯翻译按用户所问处理。

```text
SKILL.md
README.md
requirements.txt
references/
  hedge-strength.md
  register-guide.md
  terminology-template.md
examples/
  polish-examples.md
src/
  reproduce.py
  workflow.py
  prepare.py
  revise.py
  check_result.py
  common.py
```

[证据强度](references/hedge-strength.md)管理命题级语义，[体裁](references/register-guide.md)管理文体和语气，[术语](references/terminology-template.md)管理作者定义、首现与复扫。

## 本地调用和交付

对能读写文件的 Agent 指定 `SKILL.md`、稿件、任务和输出目录。评测输入为 `/input/case.json`、`/input/task.md` 和实际原件，工作状态在 `/app/work`，真实成品和 `result.json` 在 `/app/output`。合同给数组、全文、枚举、嵌套对象或相对附件时逐字段映射。默认有 `case_id`、`register`、`language`、`status`、`status_reason`、`polished_text`、`edits`、`terminology`、`hedge_changes` 和 `uncertainties`。逐句条目记录原文、终稿、位置、类型和原因。严格对照时每条对应句保住自己的事实与证据落点。

[端到端教学例](examples/polish-examples.md)包含完整任务、证据、原稿、成稿和可解析结果。将输入部分给 Agent 按入口独立处理，再检查正文、逐句表和结果字段。物理稿件或事实材料缺失时保存可用部分，标明实际范围与缺口。无法读取关键输入时说明真实原因。原生 Office 文件和预览依当前安装工具。

### 源稿定位、应用与核验

在短稿中可直接编辑。需脚本帮助定位、应用和验收时，从原件读入，使用真实相对名和目录。

```sh
python -B /skills/weekly-skill/src/workflow.py intake --source manuscript.md --material glossary.json --material evidence.md
python -B /skills/weekly-skill/src/workflow.py record terms "摘要 S1 至结论 S8"
python -B /skills/weekly-skill/src/workflow.py apply /input/manuscript.md /app/work/plan.json
python -B /skills/weekly-skill/src/workflow.py verify
```

`intake` 把可读文件与缺口写入 `intake.json`，文本源生成 `inventory.json`。复制为计划，保留 `sha256`、`before`、`id` 与 `locator`，用已审定的 `after`、`types`、`reason` 替换占位。拆句在同一 `after` 写出全部改句。并句若获授权，可合并同段相邻源文本到同一条，并保留两条来源 ID 和并句理由。跳过范围以 `no-change` 保留正文。对受保护公式和代码行使用 `layout`。用 `record` 按实际范围记录分批和工作阶段。

用 `apply` 保存洁净草稿、编辑记录和机械提示。逐条查 `audit.json` 的变化，修回漂移或在计划 `reviewed` 中以提示键登记实际同义或授权依据。句义、强度和引文归属由审校判断。最终合同另写实际正文、附件和 `result.json`，再用 `verify` 检查。脚本遇到无法机械裁决的 Schema 结构时会留下人工检查项。

要检查受控术语，在计划 `terms` 里用 `concept`、`preferred`、`source` 指明概念、规范形态及来源，并在需要时给 `first_form`、`source_forms`、`equivalents` 和源 ID 数组 `scope`。拆句按同一条改文核对。经授权跨条移动可在源行的 `term_actions` 按概念登记 `action: move`、目标 ID `to` 和 `reason`。删除用 `action: delete`，另给授权或实据位置 `evidence`。先查全部区间、阈值、组别和值的实际配对及每条引文的支撑，到原句确认告警。

## 包自检

默认编辑流程和资源自检无强制第三方包。自检使用 Python 3.8+ 标准库，从任意目录指定脚本绝对路径。准备分发时可同时复查 ZIP 的条目、大小和字节。`--out` 可以指定新的记录目录，省略时在 Skill 根生成 `results/`。

```sh
python -B /absolute/skill/src/reproduce.py --out /absolute/check/results
python -B /absolute/skill/src/reproduce.py --out /absolute/archive-check/results --archive /absolute/skill.zip
```

正常完成时可打开 `skill_manifest.json` 和 `run.log`。缺文件、无有效 YAML、不可读编码或归档不一致会返回非零并给实际错误。用退出状态和该次日志判断当前结果。
