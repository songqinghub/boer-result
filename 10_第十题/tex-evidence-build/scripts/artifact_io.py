"""Create editable Word and CSV artifacts, and render Word with a real office engine."""
import argparse
import csv
from datetime import datetime, timezone
from difflib import SequenceMatcher
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from zipfile import BadZipFile, ZIP_DEFLATED, ZipFile

from manuscript import W, extract
from tex_source import dump, load, sha


REL = "http://schemas.openxmlformats.org/package/2006/relationships"
OFFICE_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
TYPES = "http://schemas.openxmlformats.org/package/2006/content-types"
WORD = "application/vnd.openxmlformats-officedocument.wordprocessingml."
ET.register_namespace("w", W[1:-1])


def append(parent, tag, attrs=None, text=None):
    node = ET.SubElement(parent, W + tag, {W + k: str(v) for k, v in (attrs or {}).items()})
    node.text = text
    return node


def text_run(parent, text, deleted=False):
    run = append(parent, "r")
    segments = str(text).replace("\r\n", "\n").replace("\r", "\n").split("\n")
    for index, line in enumerate(segments):
        if index:
            append(run, "br")
        for part_no, part in enumerate(line.split("\t")):
            if part_no:
                append(run, "tab")
            node = append(run, "delText" if deleted else "t", text=part)
            node.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")


def paragraph(parent, text=None, style=None):
    para = append(parent, "p")
    if style:
        append(append(para, "pPr"), "pStyle", {"val": style})
    if text is not None:
        text_run(para, text)
    return para


def table(parent, rows):
    if not isinstance(rows, list) or not rows:
        raise ValueError("table requires a nonempty array of rows")
    physical_rows = []
    for row in rows:
        if not isinstance(row, list) or not row:
            raise ValueError("each table row requires at least one cell")
        cells = []
        for cell in row:
            value, span = cell, 1
            if isinstance(cell, dict):
                if "text" not in cell or set(cell) - {"text", "span"}:
                    raise ValueError("a merged cell requires text and may specify span")
                value, span = cell["text"], cell.get("span", 1)
            if type(span) is not int or span < 1:
                raise ValueError("table cell span must be a positive integer")
            cells.append((value, span))
        physical_rows.append(cells)
    widths = {sum(span for _, span in row) for row in physical_rows}
    if len(widths) != 1:
        raise ValueError("table rows must occupy the same number of grid columns")
    columns = widths.pop()
    grid_width = 9000 // columns
    if grid_width < 1:
        raise ValueError("table has too many columns")
    tbl = append(parent, "tbl")
    props = append(tbl, "tblPr")
    append(props, "tblW", {"w": 9000, "type": "dxa"})
    borders = append(props, "tblBorders")
    for side in ("top", "left", "bottom", "right", "insideH", "insideV"):
        append(borders, side, {"val": "single", "sz": "4", "color": "auto"})
    grid = append(tbl, "tblGrid")
    for _ in range(columns):
        append(grid, "gridCol", {"w": grid_width})
    for row in physical_rows:
        tr = append(tbl, "tr")
        for value, span in row:
            cell = append(tr, "tc")
            properties = append(cell, "tcPr")
            append(properties, "tcW", {"w": grid_width * span, "type": "dxa"})
            if span > 1:
                append(properties, "gridSpan", {"val": span})
            paragraph(cell, str(value) if value is not None else "")


def styles():
    root = ET.Element(W+"styles")
    for key, size, bold in (("Normal", 22, False), ("Title", 34, True), ("Heading1", 28, True)):
        attrs = {"type":"paragraph", "styleId":key}
        if key == "Normal":
            attrs["default"] = "1"
        style = append(root, "style", attrs)
        append(style, "name", {"val": "heading 1" if key == "Heading1" else key})
        if key != "Normal":
            append(style, "basedOn", {"val":"Normal"})
            append(style, "next", {"val":"Normal"})
        properties = append(style, "rPr")
        if bold:
            append(properties, "b")
        append(properties, "sz", {"val":size})
    return root


def write_word(spec, out):
    if out.suffix.lower() != ".docx" or not isinstance(spec.get("blocks"), list):
        raise ValueError("a blocks array and a .docx output are required")
    document = ET.Element(W+"document")
    body = append(document, "body")
    if spec.get("title"):
        paragraph(body, spec["title"], "Title")
    author = spec.get("revision_author", "Research editor")
    date = datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    revision = 0
    for block in spec["blocks"]:
        if isinstance(block, str):
            paragraph(body, block)
            continue
        choices = {key for key in ("heading", "text", "table", "before") if key in block}
        if len(choices) != 1:
            raise ValueError("specify one block type: heading, text, table, or before and after")
        if "table" in choices:
            table(body, block["table"])
        elif "before" in choices:
            if not isinstance(block["before"], str) or not isinstance(block.get("after"), str):
                raise ValueError("a revision requires string before and after")
            para = paragraph(body)
            before, after = block["before"], block["after"]
            for op, i, j, k, end in SequenceMatcher(a=before, b=after).get_opcodes():
                if op == "equal":
                    text_run(para, before[i:j])
                else:
                    if i != j:
                        revision += 1
                        text_run(append(para, "del", {"id":revision,"author":author,"date":date}),
                                 before[i:j], deleted=True)
                    if k != end:
                        revision += 1
                        text_run(append(para, "ins", {"id":revision,"author":author,"date":date}), after[k:end])
        elif "heading" in choices:
            paragraph(body, block["heading"], "Heading1")
        else:
            paragraph(body, block["text"])
    section = append(body, "sectPr")
    append(section, "pgSz", {"w":11906,"h":16838})
    append(section, "pgMar", {"top":1134,"right":1134,"bottom":1134,"left":1134,"header":720,"footer":720,"gutter":0})
    types = ET.Element("Types", xmlns=TYPES)
    ET.SubElement(types,"Default", Extension="rels",ContentType="application/vnd.openxmlformats-package.relationships+xml")
    ET.SubElement(types,"Default", Extension="xml",ContentType="application/xml")
    ET.SubElement(types,"Override", PartName="/word/document.xml",ContentType=WORD+"document.main+xml")
    ET.SubElement(types,"Override", PartName="/word/styles.xml",ContentType=WORD+"styles+xml")
    root_rel = ET.Element("Relationships", xmlns=REL)
    ET.SubElement(root_rel,"Relationship", Id="rId1",Type=OFFICE_REL+"/officeDocument",Target="word/document.xml")
    doc_rel = ET.Element("Relationships", xmlns=REL)
    ET.SubElement(doc_rel,"Relationship", Id="rId1",Type=OFFICE_REL+"/styles",Target="styles.xml")
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent) as directory:
        tmp = Path(directory)/"document.docx"
        with ZipFile(tmp, "w", ZIP_DEFLATED) as package:
            for name,node in (("[Content_Types].xml",types),("_rels/.rels",root_rel),
                              ("word/_rels/document.xml.rels",doc_rel),("word/document.xml",document),
                              ("word/styles.xml",styles())):
                package.writestr(name, ET.tostring(node, encoding="utf-8", xml_declaration=True))
        tmp.replace(out)
    return {"status":"checked","docx":str(out),"sha256":sha(out),"tracked_spans":revision}


def write_csv(spec, out):
    columns, rows = spec["columns"], spec["rows"]
    if (not isinstance(columns, list) or not columns or any(not isinstance(c,str) or not c for c in columns)
            or len(columns) != len(set(columns)) or not isinstance(rows,list)
            or any(not isinstance(row, dict) or set(row)-set(columns) for row in rows)):
        raise ValueError("columns must be unique and every row must use declared columns")
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent) as directory:
        tmp = Path(directory)/"output.csv"
        with tmp.open("w", encoding="utf-8-sig", newline="") as stream:
            writer = csv.DictWriter(stream,fieldnames=columns)
            writer.writeheader()
            writer.writerows(rows)
        tmp.replace(out)
    return {"status":"checked","csv":str(out),"sha256":sha(out),"rows":len(rows)}


WORD_CONVERSION = r"""param([string]$InputFile,[string]$OutputFile)
$ErrorActionPreference = 'Stop'
if (Get-Process -Name WINWORD -ErrorAction SilentlyContinue) {
    throw 'A Word process is already running. Select an independent LibreOffice renderer.'
}
$word = $null
$doc = $null
$discard = 0
try {
    $word = New-Object -ComObject Word.Application
    $word.Visible = $false
    $word.AutomationSecurity = 3
    $word.DisplayAlerts = 0
    $doc = $word.Documents.Open($InputFile,$false,$true,$false)
    $doc.ExportAsFixedFormat($OutputFile,17)
} finally {
    try {
        if ($doc) {
            $doc.Close([ref]$discard)
            [void][Runtime.InteropServices.Marshal]::ReleaseComObject($doc)
        }
    } finally {
        if ($word) {
            $word.Quit([ref]$discard)
            [void][Runtime.InteropServices.Marshal]::ReleaseComObject($word)
        }
    }
}
"""


def render(path, directory, seconds=60, executable=None, backend="libreoffice"):
    tool = (shutil.which("powershell.exe") if os.name=="nt" else None) if backend=="word" else (
        executable or shutil.which("libreoffice") or shutil.which("soffice"))
    if not tool:
        return {"status":"review","reason":f"{backend} is unavailable; no preview was generated."}
    if path.suffix.lower() != ".docx":
        raise ValueError("render requires DOCX")
    directory.mkdir(parents=True, exist_ok=True)
    fresh = Path(tempfile.mkdtemp(prefix="office-preview-", dir=directory))
    pdf = fresh/(path.stem+".pdf")
    if backend=="word":
        script = fresh/"convert.ps1"
        script.write_text(WORD_CONVERSION,encoding="utf-8")
        command=[tool,"-NoProfile","-NonInteractive","-File",str(script),str(path),str(pdf)]
    else:
        command = [tool,"-env:UserInstallation="+(fresh/"profile").as_uri(),"--headless","--convert-to",
                   "pdf","--outdir",str(fresh),str(path)]
    stdout, stderr = b"", b""
    result = {"command":command,"renderer":backend}
    try:
        proc = subprocess.run(command, capture_output=True, timeout=seconds)
        stdout, stderr = proc.stdout, proc.stderr
        result["exit"] = proc.returncode
    except subprocess.TimeoutExpired as error:
        stdout, stderr = error.stdout or b"", error.stderr or b""
        result["timeout"] = True
    for name, payload in (("stdout.log",stdout),("stderr.log",stderr)):
        (fresh/name).write_bytes(payload)
        result[name] = str(fresh/name)
    if result.get("exit") == 0 and pdf.is_file():
        with pdf.open("rb") as stream:
            if stream.read(5) == b"%PDF-":
                return dict(result,status="checked",pdf=str(pdf),sha256=sha(pdf))
    return dict(result,status="review",reason="Office did not generate a readable PDF.")


def cli():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("docx","csv","extract","render"))
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--report", type=Path)
    parser.add_argument("--office", help="Path to a specific LibreOffice executable")
    parser.add_argument("--renderer", choices=("libreoffice","word"), default="libreoffice")
    parser.add_argument("--seconds", type=int, default=60)
    args = parser.parse_args()
    try:
        path, out = args.input.resolve(strict=True), args.out.resolve()
        if path == out or args.seconds < 1:
            raise ValueError("Use distinct paths and a positive timeout")
        if args.mode == "extract":
            result = extract(path)
            dump(result, out)
            return 0 if result["status"] == "checked" else 2
        if args.mode == "render":
            result = render(path,out,args.seconds,args.office,args.renderer)
        else:
            result = (write_word if args.mode == "docx" else write_csv)(load(path),out)
        dump(result,args.report)
        return 0 if result["status"] == "checked" else 2
    except (OSError,ValueError,KeyError,TypeError,ET.ParseError,BadZipFile) as error:
        target = args.out if args.mode == "extract" and args.input.resolve()!=args.out.resolve() else args.report
        dump({"status":"failed","error":str(error)},target)
        return 1


if __name__ == "__main__":
    raise SystemExit(cli())
