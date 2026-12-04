# 按合同扩展交付

这些命令读取当前任务实际提供的内容。使用现有稿件、作者模板和运行合同确定输出文件。命令中间件写入 work，案例要求的真实文件才进入交付目录。

## 独立保护与重新核证

~~~sh
python3 -B scripts/manuscript.py audit-text --before original.tex --after revised.tex --report work/protected.json
python3 -B scripts/manuscript.py extract originals/notes.md --report work/source.json
python3 -B scripts/manuscript.py check-evidence work/source.json work/quotes.json --sources originals --report work/quotes.checked.json
~~~

quotes.json 是数组或带 evidence 数组的对象。每项给 `source_id`、`source_sha256`、`segment_id` 和 `quote`，ID 及指纹从实际提取取得。提取使用的路径相对于 `--sources`。多文档可提供提取报告数组，重复 ID 会报错。校验从真实原件重提指定页或段，核取数来源和实际短引；OCR 引文复验保留提取器、语言、范围和可用渲染条件。语义支持范围回读原页。audit-text 将数字、单位、比较符、公式、文献键和限定词的增删或重排列出来。需按段对齐时用 evidence.md 的 audit-edits。

## Word、CSV 与真实校样

~~~sh
python3 -B scripts/artifact_io.py docx --input work/draft.json --out out/editable.docx --report work/word.json
python3 -B scripts/artifact_io.py extract --input out/editable.docx --out work/readback.json
python3 -B scripts/artifact_io.py render --input out/editable.docx --out work/preview --report work/render.json
python3 -B scripts/artifact_io.py csv --input work/rows.json --out out/records.csv
~~~

draft.json 例。带 before/after 的块生成可在 Word 中接受或拒绝的修订，其余块是可编辑的段、标题和原生表。跨段、现有专有模板、复杂公式及多层对象仍需要实际作者工程或 Office 工具。

~~~json
{
  "title": "Calibration notes",
  "blocks": [
    {"heading": "Results"},
    {"text": "Report the verified scope and units."},
    {"table": [["Condition", "Signal (mV)"], ["Warm", "2.50"]]},
    {"before": "Two cycles were retained.", "after": "Three cycles were retained."}
  ]
}
~~~

CSV 使用 `{"columns":["group","value"],"rows":[{"group":"warm","value":"2.50"}]}` 的结构，由工具编码及转义。Word 渲染默认发现 LibreOffice，可传 `--office` 指定可执行文件。Windows 安装桌面版 Word 时可显式加 `--renderer word`，启用前确认没有已打开的 Word 工作会话。命令只读本次 DOCX 并把真实新 PDF 写入独立目录。报告给实际工具、输出、指纹和日志。按合同打开校样验证排版。[WordprocessingML 修订](https://learn.microsoft.com/en-us/office/open-xml/word/how-to-accept-all-revisions-in-a-word-processing-document) · [LibreOffice 启动参数](https://help.libreoffice.org/latest/en-US/text/shared/guide/start_parameters.html)

表格横向合并可用 `{"text":"Warm measurements","span":2}` 替代普通单元格值。每行占用的网格列数须相同。读回记录以物理列号定位，从 `column_span` 核对跨度。现有原件中的纵向合并以 `vertical_merge` 与 `merge_start_row` 记录。

## 独立文献检查与关系证据

~~~sh
python3 -B scripts/research_data.py bibliography --input refs.bib --out work/bib.json
python3 -B scripts/research_data.py citations --input work/draft-with-records.json --out work/citations.json
python3 -B scripts/research_data.py paths --input work/graph.json --subject test --target outcome --max-hops 3 --out work/paths.json
python3 -B scripts/research_data.py merge --input work/update.json --out work/merged.json
python3 -B scripts/research_data.py nanopub --input work/assertions.json --out work/trig-index.json
~~~

独立文献记录保留原条目、字段及无法展开的宏。draft-with-records.json 给 `text` 及 `records`，后者可直接取 bib.json 的 records。报告核普通 LaTeX、多组 BibLaTeX，及 Pandoc 方括号内文献键的匹配、重复和未引用项。引用是否支持结论需查 actual source。编译中的对象绑定仍用 build.py。

图给 `nodes` 和 `edges` 数组。点和边各自有稳定 `id`。边需要 `source`、`target`、`relation`、非空 `evidence` 数组，可带 `conditions`。路径按方向查，保留每条边的证据、条件和截断状态。update.json 的 `base` 与 `addition` 都给点、边数组，新增边可连接原点。冲突保留原值及两个版本，交显式裁决。

assertions.json 给 `assertions` 数组，每项给 `id`、绝对 `subject` 和 `predicate` IRI、`object`（`{"iri":"urn:example:value"}` 或 `{"value":"actual term","language":"en"}`，可用 `datatype` 代替 language）、非空 `evidence`（每项含绝对 `source`、`quote`、`locator`）及可选条件。输出每条断言的四个命名图、真实生成时间、索引与散列。已安装 RDFLib 时读回测试语法。局部标识及语法读回核的是格式，引用和科学结论分别确认。[W3C TriG 规范](https://www.w3.org/TR/trig/)

## PDF 替代提取及渲染

~~~sh
python3 -B scripts/pdf_witness.py extract input.pdf --pages 2-4 --characters --parser pdfplumber --render work/preview --renderer pypdfium2 --report work/pdf.json
~~~

普通情况保留现有默认解析器。pdfplumber 可给裁切页文字、字体、坐标和表格候选，保留旋转变换。pypdf 和 Poppler 文本路线给有物理页号的后备。对只有页边文字的扫描正文看真实覆盖，使用 `--ocr` 和已安装语言包按实际页取帧。所有 OCR 都要读原图。对一个矩形用显示坐标在真实渲染中查文字，检查裁切与旋转。实际坐标 API 依赖记录见[运行环境](runtime.md)。[pdfplumber](https://github.com/jsvine/pdfplumber) · [pypdfium2](https://pypdfium2.readthedocs.io/en/stable/python_api.html)

OCR 使用的扫描页另在 `native_text_lines` 保存实际文字层及其位置，可用来核页眉页脚。续表候选给出两个物理页、原表头和两个检测框 `regions`。对照页图确认是否属于同一张表。

## 实际接口示例

~~~sh
python3 -B example/structured_demo.py /path/to/new-demo
~~~

合成示例从原件创建实际 Word、CSV、引证复验结果及来源图谱。开启 `--render-office` 可调用 LibreOffice，Windows 可用 `--render-office word`。摘要记录真实返回码与生成路径。LaTeX 稿件的实编和合同检查用 [example/run.py](../example/run.py)。
