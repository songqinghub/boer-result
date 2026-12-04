"""PDF reads, page provenance and reading structure for the compatibility format."""
from collections import defaultdict
import csv
import io
from pathlib import Path
import re
import shutil
from statistics import median
import subprocess
from tempfile import TemporaryDirectory
from xml.etree import ElementTree

from compat_order import arrange
from open_tables import extract_tables, table_series, region_for
from page_evidence import folio_for
from passages import anchor, turns
from ocr import digest
from pages import fitz

SECTION = re.compile(r"^(\d+(?:\.\d+)*)(?:[.)、]|\s)\s*(?=[A-Za-z\u4e00-\u9fff])")
OBJECT = re.compile(
    r"(?:(?<![A-Za-z])(fig(?:ure)?\.?|table)\s*|([图表])\s*)"
    r"([SA]?\d+(?:[.-]\d+)*[a-z]?|[IVX]+|[一二三四五六七八九十]+)(?![A-Za-z0-9])",
    re.IGNORECASE,
)
MENTION = re.compile(
    r"^\s*(?:所?[示见]|显示|展示|说明|给出|列出|汇总|比较|对比|描绘|绘制|表明|中|"
    r"(?:shows?|compares?|contrasts?|depicts?|represents?|plots?|outlines?|contains?|illustrates?|"
    r"presents?|summari[sz]es?|lists?|gives?|demonstrates?|displays?|was|is|reports?|provides?|"
    r"identifies?|reveals?|indicates?)\b)", re.IGNORECASE,
)
COORDINATE_SYSTEM = "PDF points from the top left of the unrotated page; physical pages start at 1"


def rounded(box):
    return [round(float(item), 2) for item in box]



SCRIPTS = {
    "raised": str.maketrans("0123456789+-−=()in", "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁻⁼⁽⁾ⁱⁿ"),
    "lowered": str.maketrans("0123456789+-−=()aeijorux", "₀₁₂₃₄₅₆₇₈₉₊₋₋₌₍₎ₐₑᵢⱼₒᵣᵤₓ"),
}


def display_spans(spans):
    visible = [s for s in spans if s["text"].strip()]
    if not visible:
        return "".join(s["text"] for s in spans)
    largest = max(s["size"] for s in visible)
    normal = median(s["origin"][1] for s in visible if s["size"] >= .9 * largest)
    parts = [s["text"] for s in spans]
    for i in range(1, len(spans)):
        prev, current = spans[i-1], spans[i]
        value = parts[i]
        gap = current["bbox"][0] - prev["bbox"][2]
        offset = current["origin"][1] - normal
        if (current["size"] > .88 * largest or abs(offset) < .14 * largest or
                not -.24 * largest <= gap <= .45 * largest or prev["text"].endswith(" ")):
            continue
        mapping = SCRIPTS["raised" if offset < 0 else "lowered"]
        if value and all(ord(char) in mapping for char in value):
            parts[i] = value.translate(mapping)
    return "".join(parts)

def native_lines(page):
    for block in page.get_text("rawdict", flags=0)["blocks"]:
        for index, line in enumerate(block.get("lines", [])):
            spans = [{**span, "text": "".join(char["c"] for char in span["chars"])}
                     for span in line["spans"]]
            text = "".join(span["text"] for span in spans)
            if not text.strip():
                continue
            view = display_spans(spans)
            record = {"text": text, "bbox": rounded(line["bbox"]), "method": "text",
                      "spans": [{"text": s["text"], "size": round(s["size"], 2), "flags": s["flags"],
                                 "bbox": rounded(s["bbox"]), "baseline": s["origin"][1],
                                 "font": s["font"], "origin": list(s["origin"]),
                                 "glyphs": [{"text": char["c"], "bbox": rounded(char["bbox"]),
                                             "origin": list(char["origin"]),
                                             "synthetic": char.get("synthetic", False)} for char in s["chars"]]} for s in spans],
                      "block": block.get("number"), "block_line": index}
            if view != text:
                record["display_text"] = view
            yield record


def classify(line, ordinary):
    text = line["text"].strip()
    obj = OBJECT.match(text)
    if obj and not MENTION.match(text[obj.end():]):
        return "caption"
    if re.fullmatch(r"(abstract|references|acknowledg(e)?ments|摘要|参考文献)\s*[:：]?", text, re.I):
        return "heading"
    if SECTION.match(text) and len(text) < 95:
        return "heading_candidate"
    if re.search(r"[=∑∫≥≤≈]", text) and re.search(r"\(\d+[a-z]?\)\s*$", text):
        return "numbered_equation"
    if len(text) < 160 and any(s["size"] > ordinary * 1.22 for s in line.get("spans", ())):
        return "heading_candidate"
    return "body"


def ocr_records(pdf, page, number, size, region, language):
    exe = shutil.which("tesseract")
    if not exe:
        raise ValueError("Tesseract is unavailable")
    dpi = 220
    pixmap = None
    with TemporaryDirectory(prefix="pdf-evidence-compat-") as work:
        image = Path(work) / "page.png"
        if page is not None:
            pixmap = page.get_pixmap(dpi=dpi, clip=region, alpha=False)
            pixmap.save(image)
        else:
            raster = shutil.which("pdftoppm")
            if not raster:
                raise ValueError("page rendering is unavailable")
            subprocess.run([raster, "-f", str(number), "-l", str(number), "-r", str(dpi), "-cropbox",
                            "-png", "-singlefile", str(pdf), str(image.with_suffix(""))],
                           capture_output=True, check=True, timeout=75)
        run = subprocess.run([exe, image.name, "stdout", "-l", language,
                              "--psm", "3", "tsv"], cwd=work, capture_output=True,
                             check=True, timeout=90)
    rows = csv.DictReader(io.StringIO(run.stdout.decode("utf-8-sig")), delimiter="\t", quoting=csv.QUOTE_NONE)
    groups = defaultdict(list)
    pixel_size = None
    for row in rows:
        if row["level"] == "1":
            pixel_size = [int(row["width"]), int(row["height"])]
        if row["level"] == "5" and row["text"].strip():
            groups[tuple(row[key] for key in ("block_num", "par_num", "line_num"))].append(row)
    if not groups:
        return
    if not pixel_size or min(pixel_size) <= 0:
        raise ValueError("Tesseract did not report the raster size")
    if pixmap is None:
        origin = [0, 0]
        scale = [points / pixels for points, pixels in zip(size, pixel_size)]
    else:
        scale = [72 / dpi] * 2
        origin = [pixmap.x * scale[0], pixmap.y * scale[1]]
    mapping = {"dpi": dpi, "raster_size_px": pixel_size, "origin_pt": origin,
               "pt_per_pixel": scale, "clip_pt": list(region) if region is not None else None}

    def point_box(pixel_box):
        return rounded(origin[i % 2] + value * scale[i % 2] for i, value in enumerate(pixel_box))

    for rows in groups.values():
        words = []
        for row in rows:
            left, top, width, height = (int(row[key]) for key in ("left", "top", "width", "height"))
            pixel_box = [left, top, left + width, top + height]
            words.append({"text": row["text"], "bbox_px": pixel_box, "bbox": point_box(pixel_box),
                          "confidence": float(row["conf"])})
        boxes = [word["bbox"] for word in words]
        bbox = [min(box[0] for box in boxes), min(box[1] for box in boxes),
                max(box[2] for box in boxes), max(box[3] for box in boxes)]
        confidence = min(word["confidence"] for word in words)
        yield {"text": " ".join(word["text"] for word in words), "bbox": bbox, "words": words,
               "ocr_mapping": mapping, "method": "ocr", "min_word_conf": confidence,
               "needs_review": confidence < 75}


def inside(box, line):
    l, t, r, b = line["bbox"]
    return box[0] <= (l+r)/2 <= box[2] and box[1] <= (t+b)/2 <= box[3]


def same_content(row, old):
    if row["text"].strip().casefold() != old["text"].strip().casefold():
        return False
    a, b = row["bbox"], old["bbox"]
    return all(min(a[i+2], b[i+2]) - max(a[i], b[i]) >=
               0.5 * max(1, min(a[i+2] - a[i], b[i+2] - b[i])) for i in (0, 1))


def recover(path, native, page, issues, language):
    size = page["size"]
    lines = page["lines"]
    regions = [
        box for box in page["images"]
        if (box[2]-box[0]) * (box[3]-box[1]) >= .18 * size[0] * size[1]
        and sum(len(r["text"]) for r in lines if inside(box, r)) < 45
    ] if lines else [None]
    for box in regions:
        issue = {"page": page["page"], "bbox": box}
        try:
            captured = list(ocr_records(path, native, page["page"], size, box, language))
            lines.extend(r for r in captured if not any(same_content(r, old) for old in lines))
            if not captured:
                issues.append({**issue, "reason": "OCR returned no readable words; inspect rendered region"})
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
            issues.append({**issue, "reason": "OCR incomplete: " + str(error)})
    sizes = [span["size"] for line in lines for span in line.get("spans", ())]
    ordinary = median(sizes) if sizes else 10
    for line in lines:
        line["role"] = classify(line, ordinary)


def parse_native(path, issues, language):
    pages, labels = [], []
    with fitz.open(path) as doc:
        if doc.needs_pass:
            raise ValueError("encrypted PDF requires an authorized password")
        has_labels = bool(doc.get_page_labels())
        for index, native in enumerate(doc, 1):
            rotation = native.rotation
            if rotation:
                native.set_rotation(0)
            lines = list(native_lines(native))
            page = {"page": index, "original_rotation": rotation,
                    "size": [native.rect.width, native.rect.height], "lines": lines,
                    "images": [list(image["bbox"]) for image in native.get_image_info()],
                    "tables": extract_tables(native, lines)}
            page["cropbox"] = list(native.cropbox)
            recover(path, native, page, issues, language)
            pages.append(page)
            labels.append(native.get_label() if has_labels else None)
        toc = [{"level": level, "text": title, "page": page} for level, title, page in doc.get_toc() if page > 0]
    return pages, labels, toc


def parse_poppler(path, issues, language):
    tool = shutil.which("pdftotext")
    if not tool:
        raise ValueError("requires PyMuPDF or Poppler pdftotext")
    proc = subprocess.run([tool, "-cropbox", "-bbox-layout", str(path), "-"], capture_output=True, check=True, timeout=120)
    xml = ElementTree.fromstring(proc.stdout)
    pages = []
    for index, node in enumerate(xml.findall(".//{*}page"), 1):
        lines = []
        for line in node.findall(".//{*}line"):
            text = " ".join("".join(word.itertext()) for word in line.findall("./{*}word"))
            if text.strip():
                lines.append({"text": text, "method": "poppler",
                              "bbox": rounded(line.attrib[k] for k in ("xMin", "yMin", "xMax", "yMax"))})
        page = {"page": index, "original_rotation": None,
                "size": [float(node.get("width")), float(node.get("height"))],
                "lines": lines, "images": [], "tables": []}
        recover(path, None, page, issues, language)
        pages.append(page)
    return pages, [None] * len(pages), []


def margin_identity(line, height):
    _, y0, _, y1 = line["bbox"]
    side = "top" if y1 < height * .095 else "bottom" if y0 > height * .91 else ""
    return (side, re.sub(r"\d+", "#", line["text"].strip().casefold())) if side else None


def sequence(pages, labels, issues):
    sightings = defaultdict(set)
    for page in pages:
        for line in page["lines"]:
            identity = margin_identity(line, page["size"][1])
            if identity:
                sightings[identity].add(page["page"])
    for page, embedded in zip(pages, labels):
        body, margin = [], []
        for line in page["lines"]:
            key = margin_identity(line, page["size"][1])
            if len(sightings.get(key, ())) > 1:
                line["role"] = "running_" + key[0]
                margin.append(line)
            else:
                body.append(line)
        page["lines"] = arrange(body, page["size"][0], page["tables"])
        page["marginalia"] = margin
        for marker, records in (("m", margin), ("l", page["lines"])):
            for index, line in enumerate(records, 1):
                line["id"] = f'p{page["page"]}:{marker}{index}'
                if marker == "l" and line.get("needs_review"):
                    issues.append({"anchor": line["id"], "reason": "low-confidence OCR; check page crop"})
        page["folio"] = folio_for(page, embedded)


def paragraph_records(pages):
    for page in pages:
        prior = group = None
        for line in page["lines"]:
            x0, y0, x1, _ = line["bbox"]
            role = line["role"]
            extend = False
            if prior and line.get("block") is not None and line["block"] == prior.get("block"):
                a, b, c, d = prior["bbox"]
                extend = (line["block_line"] == prior["block_line"] + 1 and role == prior["role"]
                          and role in {"body", "caption"} and x0 < c and x1 > a
                          and b - 1 <= y0 <= d + 1.2 * max(1, d - b))
            value = line.get("display_text", line["text"])
            if not extend:
                if group:
                    yield group
                group = {"page": page["page"], "role": role, "text": "", "spans": []}
            else:
                tail = group["text"][-1:]
                adjacent_han = re.match(r"[\u3400-\u9fff]", tail) and re.match(r"[\u3400-\u9fff]", value)
                if tail not in {"-", "\u00ad", "‐"} and not adjacent_han:
                    group["text"] += " "
            start = len(group["text"])
            group["text"] += value
            group["spans"].append({"line": line["id"], "bbox": line["bbox"], "start": start,
                                   "end": len(group["text"]), "method": line["method"]})
            prior = line
        if group:
            yield group


def structure_for(pages, bookmarks):
    headings, objects = [], {}
    for page in pages:
        for line in page["lines"]:
            text = line["text"].strip()
            loc = {**anchor(page["page"], line), "text": text}
            if line["role"] in {"heading", "heading_candidate"}:
                numbered = SECTION.match(text)
                basis = "numbering" if numbered else "named_section" if line["role"] == "heading" else "typography"
                headings.append({**loc, "basis": basis, "number": numbered[1] if numbered else None,
                                 "level": 1 + numbered[1].count(".") if numbered else None})
            for found in OBJECT.finditer(text):
                kind = "table" if (found[1] or found[2]).lower() in ("table", "表") else "figure"
                number = found[3].upper()
                item = objects.setdefault((kind, number), {"kind": kind, "number": number,
                                          "captions": [], "mentions": [], "first_mention": None})
                hit = {**loc, "label": found[0]}
                if found.start() == 0 and line["role"] == "caption":
                    hit["regions"] = region_for(page, line["bbox"], kind)
                    item["captions"].append(hit)
                else:
                    if item["first_mention"] is None:
                        item["first_mention"] = hit
                    item["mentions"].append(hit)
    continuation_diagnostics = []
    structure = {"paragraphs": list(paragraph_records(pages)), "headings": headings,
                 "pdf_bookmarks": bookmarks, "objects": list(objects.values()),
                 "continued_tables": table_series(pages, objects.values(), continuation_diagnostics),
                 "cross_page_words": list(turns(pages))}
    if continuation_diagnostics:
        structure["continuation_review"] = continuation_diagnostics
    return structure


def parse_document(path, language):
    issues = []
    engine = parse_native if fitz else parse_poppler
    pages, labels, bookmarks = engine(path, issues, language)
    sequence(pages, labels, issues)
    structure = structure_for(pages, bookmarks)
    review = structure.pop("continuation_review", [])
    issues.extend(review)
    result = {"file": path.name, "source_sha256": digest(path), "coordinate_system": COORDINATE_SYSTEM,
              "pages": pages, "issues": issues, "status": "partial" if issues else "success", "structure": structure}
    if review:
        result["continuation_review"] = review
    return result
