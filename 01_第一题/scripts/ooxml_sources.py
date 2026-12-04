"""Read scoped evidence locations directly from standard Office Open XML parts."""
import posixpath
import re
from xml.etree import ElementTree as ET
from zipfile import ZipFile

WORD = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
MATH = "{http://schemas.openxmlformats.org/officeDocument/2006/math}"
DRAW = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
PRES = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
SHEET = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
REL = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
SCRIPT_DIGITS = {
    "sup": str.maketrans("0123456789+-=()", "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁼⁽⁾"),
    "sub": str.maketrans("0123456789+-=()", "₀₁₂₃₄₅₆₇₈₉₊₋₌₍₎"),
}


def xml(archive, path):
    return ET.fromstring(archive.read(path))


def position(text, mode):
    if not text:
        return ""
    if all(ord(c) in SCRIPT_DIGITS[mode] for c in text):
        return text.translate(SCRIPT_DIGITS[mode])
    marker = "^" if mode == "sup" else "_"
    return f"{marker}({text})"


def formula(node):
    tag = node.tag.removeprefix(MATH)
    if tag.endswith("Pr"):
        return ""
    if tag == "t":
        return node.text or ""
    parts = {child.tag.removeprefix(MATH): formula(child) for child in node}
    if tag == "f":
        return f"({parts.get('num', '')})/({parts.get('den', '')})"
    if tag in {"sSub", "sSup", "sSubSup", "sPre"}:
        operand = parts.get("e", "")
        scripts = position(parts.get("sub", ""), "sub") + position(parts.get("sup", ""), "sup")
        return scripts + operand if tag == "sPre" else operand + scripts
    if tag == "rad":
        degree = parts.get("deg")
        return (f"root[{degree}]" if degree else "√") + "(" + parts.get("e", "") + ")"
    if tag in {"oMath", "oMathPara", "num", "den", "e", "deg", "r", "sup", "sub"}:
        return "".join(formula(child) for child in node)
    return f"⟦OMML:{tag}⟧"


def word_text(node):
    tag = node.tag.removeprefix(WORD)
    if node.tag.startswith(MATH):
        return formula(node)
    if tag in {"del", "moveFrom", "instrText", "rPr", "pPr"}:
        return ""
    if tag == "t":
        return node.text or ""
    if tag in {"br", "tab", "cr", "noBreakHyphen"}:
        return {"br": "\n", "tab": "\t", "cr": "\n", "noBreakHyphen": "‑"}[tag]
    if tag.endswith("}AlternateContent"):
        options = list(node)
        candidate = next((entry for entry in options if entry.find(f".//{MATH}oMath") is not None), None)
        if candidate is None:
            candidate = next((entry for entry in options if entry.tag.endswith("}Fallback")), None)
        return word_text(candidate) if candidate is not None else ""
    content = "".join(word_text(child) for child in node)
    if tag == "r":
        align = node.find(f"{WORD}rPr/{WORD}vertAlign")
        if align is not None:
            level = align.get(WORD + "val")
            if level in {"subscript", "superscript"}:
                return position(content, level[:3])
    return content


def word_parts(archive):
    member = "word/document.xml"
    root = xml(archive, member)
    paragraph_numbers = {}
    for n, paragraph in enumerate(root.iter(WORD + "p"), 1):
        paragraph_numbers[paragraph] = n
        yield f"{member}:p{n}", word_text(paragraph)
    for n, grid in enumerate(root.iter(WORD + "tbl"), 1):
        for row_no, row in enumerate(grid.findall(WORD + "tr"), 1):
            before = row.find(f"{WORD}trPr/{WORD}gridBefore")
            column = 1 + (int(before.get(WORD + "val", "0")) if before is not None else 0)
            for cell in row.findall(WORD + "tc"):
                merge = cell.find(f"{WORD}tcPr/{WORD}gridSpan")
                span = int(merge.get(WORD + "val", "1")) if merge is not None else 1
                right = f"-C{column+span-1}" if span > 1 else ""
                text = "\n".join(word_text(p) for p in cell.findall(WORD + "p"))
                yield f"{member}:tbl{n}:R{row_no}:C{column}{right}", text
                column += span
    for kind in ("footnote", "endnote"):
        path = f"word/{kind}s.xml"
        if path not in archive.namelist():
            continue
        for note in xml(archive, path):
            if note.get(WORD + "type") in {"separator", "continuationSeparator", "continuationNotice"}:
                continue
            key = note.get(WORD + "id")
            references = [n for p, n in paragraph_numbers.items()
                          if any(r.get(WORD + "id") == key for r in p.iter(WORD + kind + "Reference"))]
            for n, p in enumerate(note.iter(WORD + "p"), 1):
                yield f"{path}:{key}:p{n}", word_text(p), {"reference_paragraphs": references}


def destinations(archive, part):
    folder, filename = posixpath.split(part)
    for relation in xml(archive, posixpath.join(folder, "_rels", filename + ".rels")):
        if relation.get("TargetMode") == "External":
            continue
        target = relation.get("Target", "")
        resolved = posixpath.normpath(posixpath.join(folder, target)).lstrip("/")
        yield relation.get("Id"), relation.get("Type", "").rsplit("/", 1)[-1], resolved


def slides(archive):
    part = "ppt/presentation.xml"
    if part in archive.namelist() and "ppt/_rels/presentation.xml.rels" in archive.namelist():
        targets = {key: target for key, kind, target in destinations(archive, part) if kind == "slide"}
        paths = [targets[item.get(REL + "id")] for item in xml(archive, part).iter(PRES + "sldId")
                 if item.get(REL + "id") in targets]
    else:
        paths = sorted((name for name in archive.namelist() if re.fullmatch(r"ppt/slides/slide\d+\.xml", name)),
                       key=lambda path: int(re.search(r"\d+", path).group()))
    for slide_no, path in enumerate(paths, 1):
        root = xml(archive, path)
        for block_no, paragraph in enumerate(root.iter(DRAW + "p"), 1):
            text = "".join(t.text or "" for t in paragraph.iter(DRAW + "t"))
            yield f"{path}:p{block_no}", text, {"slide": slide_no}


def sheet_string(node):
    if node is None:
        return ""
    return "".join(item.text or "" for item in (
        node.findall(SHEET + "t") + node.findall(f"{SHEET}r/{SHEET}t")))


def excel_cells(archive, issue):
    book = "xl/workbook.xml"
    relations = list(destinations(archive, book))
    sheets = {key: target for key, kind, target in relations if kind == "worksheet"}
    aux = {kind: target for _, kind, target in relations}
    strings = [sheet_string(node) for node in xml(archive, aux["sharedStrings"])] if "sharedStrings" in aux else []
    formats = []
    if "styles" in aux:
        styles = xml(archive, aux["styles"])
        codes = {"0":"General", "1":"0", "2":"0.00", "9":"0%", "10":"0.00%"}
        codes.update({n.get("numFmtId"): n.get("formatCode") for n in styles.iter(SHEET + "numFmt")})
        formats = [(entry.get("numFmtId", "0"), codes.get(entry.get("numFmtId", "0")))
                   for entry in styles.findall(f"{SHEET}cellXfs/{SHEET}xf")]
    for sheet in xml(archive, book).iter(SHEET + "sheet"):
        sheet_path = sheets.get(sheet.get(REL + "id"))
        if not sheet_path:
            continue
        title = "'" + sheet.get("name", "").replace("'", "''") + "'!"
        with archive.open(sheet_path) as stream:
            for _, row in ET.iterparse(stream, events=("end",)):
                if row.tag != SHEET + "row":
                    continue
                for index, cell in enumerate(row.findall(SHEET + "c"), 1):
                    yield from cell_parts(cell, title, row.get("r"), index, strings, formats, issue)
                row.clear()


def cell_parts(cell, title, row, col, strings, formats, issue):
    address = cell.get("r")
    if not address:
        letters = ""
        while col:
            col, digit = divmod(col - 1, 26)
            letters = chr(65 + digit) + letters
        address = letters + (row or "?")
    here = title + address
    typ = cell.get("t", "n")
    saved = cell.findtext(SHEET + "v")
    formula_node = cell.find(SHEET + "f")
    style = cell.get("s", "0")
    if style.isdecimal() and int(style) < len(formats):
        number_format, code = formats[int(style)]
        if code and number_format != "0":
            yield here + ":format", code
    if formula_node is not None:
        if formula_node.text:
            yield here + ":formula", "=" + formula_node.text
        else:
            issue(here, "formula expression stored in a shared or array master; inspect the workbook")
        if saved is None or saved == "":
            issue(here, "formula cache is missing; inspect or recalculate the original workbook")
            return
        here += ":cached"
    if typ == "s":
        if not saved or not saved.isdecimal() or int(saved) >= len(strings):
            issue(here, "invalid shared-string reference")
            return
        saved = strings[int(saved)]
    elif typ == "inlineStr":
        saved = sheet_string(cell.find(SHEET + "is"))
    elif typ == "b":
        saved = {"0": "FALSE", "1": "TRUE"}.get(saved, saved)
    elif typ == "e":
        issue(here, f"Excel error {saved or ''}")
        return
    if saved is not None:
        yield here, saved


def parts(path, issue):
    with ZipFile(path) as archive:
        if path.suffix.lower() == ".docx":
            yield from word_parts(archive)
        elif path.suffix.lower() == ".pptx":
            yield from slides(archive)
        else:
            yield from excel_cells(archive, issue)
