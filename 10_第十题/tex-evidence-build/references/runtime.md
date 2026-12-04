# 运行环境

先读案例资源清单。用 `shutil.which` 或系统的 `Get-Command` / `command -v` 核当前工具。清单声明的路径应能实际打开。只探测本案使用的入口。脚本以 UTF-8 文本和 JSON 为公共接口，核心依赖 Python 3.11+ 标准库。独立环境可用 `python -m pip install pymupdf jsonschema` 取得选件，安装策略遵从执行环境。

| 能力 | 工具、发现方式和下次恢复 |
|---|---|
| 编译 | 从案例镜像、TeX Live 或 MiKTeX 取得指定引擎。用 `pdflatex --version`、`xelatex --version` 或 `lualatex --version`，检查 `kpsewhich PACKAGE.sty`、模板版本、实际字体及许可证。MiKTeX 的用户配置、数据与缓存需要可写。 |
| 原生配方 | `latexmk --version`。有些发行版需要独立 Perl；PS 配方还需 latex、dvips 和 ps2pdf。检查出版方 rc 及实物输出目录。 |
| 书目和索引 | TeX 发行版提供 BibTeX、Biber、MakeIndex 或 makeglossaries。先看 AUX、BCF 和 TeX 日志再调用。报告中的版本探测有独立短时限；原生后端日志也会显示版本。 |
| PDF | 默认优先 PyMuPDF，缺失时依次探测 pdfplumber、Poppler、pypdf。PyMuPDF 和 pdfplumber 提供词框/字框与坐标。使用 `--parser` 显式锁定解析器。`--renderer` 可选 PyMuPDF、pypdfium2（需 Pillow）或 pdftoppm。文本后备保留页号，几何与表格回到实渲染核对。 |
| OCR | Tesseract 加对应语种；用 `tesseract --version` 和 `tesseract --list-langs` 查环境。只选需要 OCR 的物理页，输出真实日志和框。 |
| 合同 | jsonschema 及其本地引用解析验证原方言。标准库后备覆盖常见结构、组合和边界约束，其余项需按题面人工核定。 |
| DOCX | 标准库 ZIP/XML 支持生成基本编辑稿、带修订段落及读取原件。使用已有 LibreOffice 或在 Windows 显式使用 Word 生成真实校样。 |
| RDF | 本地 TriG 写出不依赖外部工具，RDFLib 可读回实际语法，科学证据另核。 |

`python3 -B scripts/runtime_probe.py --require tex --require pdf-geometry` 返回本机工具、可发现的 Python 包和版本。将要求项换为本案实际能力。它只做发现，真正能否编译、识别或渲染以各工具实际输出为准。

主引擎缺失、专用字体不可用、书目或索引后端缺失时，报告实际运行边界并按案例保留可交部分。只有案例允许时使用替代模板或预览。

技术参考。[MiKTeX 配置工具](https://docs.miktex.org/manual/initexmf.html) · [latexmk 手册](https://tug.ctan.org/support/latexmk/latexmk.pdf) · [Biber 手册](https://tug.ctan.org/biblio/biber/base/documentation/biber.pdf) · [Tesseract 安装文档](https://tesseract-ocr.github.io/tessdoc/Installation.html) · [PyMuPDF Page 坐标](https://pymupdf.readthedocs.io/en/latest/page.html) · [JSON Schema 2020-12](https://json-schema.org/draft/2020-12)
