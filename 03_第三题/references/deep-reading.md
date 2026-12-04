# 限时解析与独立核验

以下命令以 Skill 根目录为当前目录。示例路径可替换为本机路径。

```sh
python scripts/notes_flow.py parse-pdf --source paper.pdf --work work/pdf --pages 1,3-5 --max-pages 2 --page-seconds 8 --total-seconds 25 --tables auto --render
python scripts/notes_flow.py parse-pdf --source paper.pdf --work work/pdf --pages 1,3-5 --max-pages 4 --page-seconds 8 --total-seconds 40 --tables auto --render
python scripts/notes_flow.py index --case case.json --work work/case --pdf-pages 1,3-5 --pdf-max-pages 4 --pdf-total-seconds 40 --brief
python scripts/notes_flow.py anchor --work work/case --id D1 --context 2
python scripts/notes_flow.py visual --work work/case --document D1 --pages 1,3-5 --region 3:50,60,250,300 --overlay
```

`document.json` 记录原件 SHA-256、物理页、请求参数、后端版本和页状态。`document.md` 按原序列出块 ID、原文和显式渲染页的相对链接。默认总时限 180 秒、英文自动 OCR、解析页数不限。`--render-pages 1,4-5` 只渲染指定的已请求页。`--render` 渲染所有请求页。首次运行指向空目录。同原件、同选页和提取配置可复用完成页，调整时间或页数限额可继续。原件或配置变更时用新目录重建，并重新回读锚点。跳页、超时和损坏页保留物理页槽。`complete` 表示请求页已解析。`partial` 仍有请求页未完成。`failed` 返回退出码 1。

可把 `document.json` 当作案例材料导入。`outline` 查实际生成的节 ID。回导验证包内签名，锚点指向原 PDF 的文件名、指纹、物理页和坐标。需要重渲染时，把相同 SHA-256 的原 PDF 一并加入案例。 `visual` 区域以显示页的 PDF 点表示，结果同时给未旋转原件的坐标映射。输出包括 PNG、SVG 与开启 `--overlay` 时的标框 PNG。

`--password-env NAME` 和案例索引的 `--pdf-password-env NAME` 只接受环境变量名。由当前环境提供合法密码。提取权限、错误密码和破损的错误可在回执中查到。

依赖使用本地安装。Python 3.8 以上可运行文本流程。建议安装 `PyMuPDF`、`jsonschema`，可选安装 `pdfplumber` 作为候选表格后端。 `--tables auto` 会在原生识别无可信表格候选时尝试后备。 `--tables pdfplumber` 指定后备路径。系统 Tesseract 在 PATH 可用时支持逐词 TSV 和置信度，PyMuPDF 内置 OCR 需要可读的 `.traineddata`。图像原件请用实际语言。 `--ocr off`、`--ocr pages --ocr-pages D1:3`、`--ocr force --ocr-pages D1:3` 和 `--ocr-engine tesseract|pymupdf` 可控制触发。 `--ocr-data PATH` 指定语言模型目录。 `--ocr auto` 根据原生正文和图像范围选页。 OCR 结果与原生层分开，缺少置信度的后端保留空值。

```sh
python scripts/notes_flow.py audit --case case.json --work work/case
python scripts/notes_flow.py repair --case case.json --work work/case
python scripts/notes_flow.py repair --case case.json --work work/case --apply
python scripts/notes_flow.py check-contract --case case.json --work work/case --result output/result.json
```

`standalone-audit.json`、`repair-plan.json` 和 `external-contract-check.json` 保存在工作区。旧文字锚点找不到原引文时，显式修复可用 16–500 字符的无省略号短引，搜索同一原件所有页和章节。唯一连续命中可恢复定位，多处命中、跨块短引和需重新绑定的表格或子图仍需人工回读。已验证的文字锚点可补定位或纠正页码。修复计划记录原值和新值。存在错误时保留底稿。改稿后用新目录发布并用 `--draft` 查询草稿证据。最后用 `check` 核验底稿、证据、附件和已发布版本。

论文卡的 `canonical_fields` 保留新版六个标准键。旧 `standard_fields` 的对应为 `research_question` 对研究问题，`data_sample` 对 `data_and_materials`，`methods_conditions` 对 `methodology_and_conditions`，`findings` 对 `key_findings`，`premises` 对 `premises_and_assumptions`，`limitations` 对 `limitations_and_scope`。每个新版槽位含陈述、条件（有记录时）、范围、状态、证据和核验状态。契约可以把标准科学字段声明在顶层。声明数组或字符串时，按底稿中的原子主张投影。案例声明 `machine-report.json` 时随主结果提供自动核验收据。
