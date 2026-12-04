"""Extract PDF evidence, render selected pages, or test a final PDF for phrases."""
import argparse
from collections import defaultdict
from contextlib import redirect_stdout
import csv
from importlib.util import find_spec
from io import StringIO
from pathlib import Path
import re
import shutil
import subprocess

from pdf_backends import plumber_page, png_size, render_page, transform
from tex_source import dump, sha, ws


def selected_pages(spec, count, maximum=None):
    if not spec:
        return list(range(1, min(count, maximum or count) + 1))
    items = []
    for value in spec.split(","):
        interval = value.strip().split("-")
        if not 1 <= len(interval) <= 2:
            raise ValueError(f"Invalid physical-page range: {value}")
        start, end = int(interval[0]), int(interval[-1])
        if not 1 <= start <= end <= count:
            raise ValueError(f"Page range outside 1 through {count}: {value}")
        items.extend(range(start, end + 1))
    return sorted(set(items))


def union(boxes):
    return [min(box[0] for box in boxes), min(box[1] for box in boxes),
            max(box[2] for box in boxes), max(box[3] for box in boxes)] if boxes else None


def lines(words):
    result = []
    for word in sorted(words, key=lambda w: (w["bbox"][1], w["bbox"][0])):
        y = word["bbox"][1]
        previous = result[-1] if result else None
        if previous and abs(previous[0]["bbox"][1] - y) <= 3:
            previous.append(word)
        else:
            result.append([word])
    return [sorted(line, key=lambda w: w["bbox"][0]) for line in result]


def identify_gaps(rows, width):
    candidates = []
    for index, row in enumerate(rows):
        for left, right in zip(row, row[1:]):
            if right["bbox"][0] - left["bbox"][2] < 22:
                continue
            middle = (right["bbox"][0] + left["bbox"][2]) / 2
            if width * .18 <= middle <= width * .82:
                candidates.append((middle, index))
    groups = []
    for x, index in sorted(candidates):
        if not groups or abs(x - groups[-1][0][0]) > width * .06:
            groups.append([])
        groups[-1].append((x, index))
    valid = [group for group in groups if len({index for _, index in group}) >= 3]
    valid.sort(key=lambda group: -len(set(index for _, index in group)))
    return sorted(sum(x for x, _ in g) / len(g) for g in valid[:2])


def reading_blocks(words, width):
    rows = lines(words)
    gaps = identify_gaps(rows, width)
    if not gaps:
        return [row for row in rows], [], "Physical line order; confirm ambiguous columns on the page image."
    blocks = []
    band = defaultdict(list)

    def flush():
        for column in sorted(band):
            blocks.extend(band[column])
        band.clear()

    for row in rows:
        columns = defaultdict(list)
        for word in row:
            column = sum((word["bbox"][0] + word["bbox"][2]) / 2 > gap for gap in gaps)
            columns[column].append(word)
        across = any(
            row[0]["bbox"][0] < gap < row[-1]["bbox"][2]
            and not any(left["bbox"][2] <= gap <= right["bbox"][0]
                        and right["bbox"][0] - left["bbox"][2] >= 22
                        for left, right in zip(row, row[1:]))
            for gap in gaps)
        if across:
            flush()
            blocks.append(row)
        else:
            for column, chunk in columns.items():
                band[column].append(chunk)
    flush()
    return blocks, gaps, "Repeated horizontal gaps; full-width lines divide vertical reading bands."


def ocr_page(page, image, language, dpi):
    tool = shutil.which("tesseract")
    row = {"language": language, "dpi": dpi, "image": str(image), "exit": None}
    if not tool:
        return [], dict(row, error="Tesseract unavailable; inspect the rendered page")
    command = [tool, str(image), "stdout", "-l", language, "tsv"]
    row["command"] = command
    try:
        proc = subprocess.run(command, capture_output=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return [], dict(row, error=str(exc))
    row["exit"] = proc.returncode
    transcript = image.with_suffix(".ocr.tsv")
    transcript.write_bytes(proc.stdout)
    stderr = image.with_suffix(".ocr.stderr.txt")
    stderr.write_bytes(proc.stderr)
    row.update(tsv=str(transcript), tsv_sha256=sha(transcript), stderr=str(stderr))
    if proc.returncode != 0:
        return [], dict(row, error=proc.stderr.decode("utf-8", errors="replace").strip())
    values = []
    px, py = png_size(image)
    sx, sy = page["display_size"][0]/px, page["display_size"][1]/py
    for token in csv.DictReader(StringIO(proc.stdout.decode("utf-8")), delimiter="\t"):
        if token.get("level") != "5" or not str(token.get("text", "")).strip():
            continue
        x, y, w, h = (int(token[field]) for field in ("left", "top", "width", "height"))
        display = [x*sx,y*sy,(x+w)*sx,(y+h)*sy]
        native = transform(display,page["display_to_native"])
        values.append({"text":token["text"],"bbox":native,"display_bbox":display,"confidence":token["conf"]})
    return values, row


def image_coverage(boxes, width, height):
    clipped = [(max(0, x), max(0, y), min(width, right), min(height, bottom))
               for x, y, right, bottom in boxes if max(0, x) < min(width, right)
               and max(0, y) < min(height, bottom)]
    xs = sorted({x for left, _, right, _ in clipped for x in (left, right)})
    area = 0
    for x, right in zip(xs, xs[1:]):
        intervals = sorted((top, bottom) for left, top, end, bottom in clipped if left <= x < end)
        cursor = 0
        for top, bottom in intervals:
            area += (right - x) * max(0, bottom - max(cursor, top))
            cursor = max(cursor, bottom)
    return area / max(1, width * height)


def margin_candidates(segments, pages):
    similar = defaultdict(list)
    for segment in segments:
        box, height = segment.get("display_bbox"), pages[segment["page"]]["display_size"][1]
        if box and (box[1] < .08 * height or box[3] > .92 * height):
            text = re.sub(r"\d+", "#", ws(segment["text"]))
            similar[text].append(segment)
    result = []
    for text, group in similar.items():
        hits = {segment["page"] for segment in group}
        if len(hits) >= 2 and len(hits) / len(pages) >= .6:
            for segment in group:
                segment["margin_candidate"] = True
            result.append({"text_pattern": text, "pages": sorted(hits),
                           "segments": [s["segment_id"] for s in group]})
    return result


def preview(path, number, directory, renderer, result, fitz_page=None):
    try:
        image, actual = render_page(path,number,directory,renderer,fitz_page)
    except (ValueError,OSError,RuntimeError,subprocess.SubprocessError) as error:
        result["limitations"].append(f"Physical page {number}: rendering failed ({error}).")
        return None
    result["previews"].append({"page":number,"path":str(image),"sha256":sha(image),"renderer":actual,"dpi":144})
    return image


def text_page(path, result, number, text, render, renderer):
    result["pages"].append({"page":number,"needs_reading":len(text.split())<10,"rotation":None,"geometry":False})
    for index, paragraph in enumerate(filter(str.strip,re.split(r"\n\s*\n",text)),1):
        result["segments"].append({"segment_id":f"{result['source_id']}:p{number}:{index}",
                                   "page":number,"text":paragraph.strip(),"bbox":None,
                                   "display_bbox":None,"words":[]})
    if render:
        preview(path,number,render,renderer,result)


def poppler(path, result, pages, maximum, render, renderer):
    info, texttool = shutil.which("pdfinfo"), shutil.which("pdftotext")
    if not info or not texttool:
        raise ValueError("Install PyMuPDF or Poppler (pdfinfo and pdftotext)")
    details = subprocess.run([info, str(path)], capture_output=True, timeout=20)
    match = re.search(rb"(?m)^Pages:\s*(\d+)", details.stdout)
    if details.returncode or not match:
        raise ValueError(details.stderr.decode("utf-8", errors="replace") or "Could not read PDF page count")
    count = int(match[1])
    selected = selected_pages(pages, count, maximum)
    result.update(parser="poppler", mode="text", total_pages=count, selected_pages=selected)
    ver = subprocess.run([texttool, "-v"], capture_output=True, timeout=10)
    result["parser_version"] = (ver.stderr or ver.stdout).decode("utf-8", errors="replace").splitlines()[0]
    result["limitations"].append("Plain text fallback provides physical pages. Coordinates and column order need visual review.")
    for number in selected:
        text = subprocess.run([texttool, "-f", str(number), "-l", str(number), "-enc", "UTF-8", str(path), "-"],
                              capture_output=True, timeout=30, check=True).stdout.decode("utf-8")
        text_page(path,result,number,text,render,renderer)


def pypdf_text(path,result,pages,maximum,render,renderer):
    import pypdf
    from pypdf.errors import PdfReadError
    try:
        with path.open("rb") as stream:
            doc = pypdf.PdfReader(stream)
            if doc.is_encrypted:
                raise ValueError("PDF requires an authorized unlocked copy")
            selected=selected_pages(pages,len(doc.pages),maximum)
            result.update(parser="pypdf",parser_version=pypdf.__version__,mode="text",
                          total_pages=len(doc.pages),selected_pages=selected)
            for number in selected:
                text_page(path,result,number,doc.pages[number-1].extract_text() or "",render,renderer)
    except PdfReadError as error:
        raise ValueError(f"pypdf could not read this PDF: {error}") from error
    result["limitations"].append("Text-only PDF extraction. Confirm columns, tables and positions in the actual preview.")


def geometry_page(path,result,page,words,images,ocr,language,render,renderer,fitz_page=None):
    number=page["page"]
    width,height=page["native_size"]
    body=[word for word in words if .08*height<=word["bbox"][1]<=.92*height]
    coverage=image_coverage(images,width,height)
    sparse=not words or len(body)<10 and coverage>=.5
    page.update(needs_reading=sparse,image_cover_estimate=round(coverage,3))
    result["pages"].append(page)
    if render or (sparse and ocr):
        directory=render or path.parent/"pdf-previews"
        image=preview(path,number,directory,renderer,result,fitz_page)
        if image and sparse and ocr:
            recognized,row=ocr_page(page,image,language,144)
            result["ocr_runs"].append(dict(row,page=number))
            if recognized:
                page["native_text_lines"] = [
                    {"text": " ".join(word["text"] for word in line),
                     "bbox": union([word["bbox"] for word in line]),
                     "display_bbox": transform(union([word["bbox"] for word in line]),
                                               page["native_to_display"])}
                    for line in lines(words)
                ]
                words=recognized
                page.update(needs_reading=False,text_origin="ocr")
    if page["needs_reading"]:
        result["limitations"].append(f"Physical page {number}: sparse text over image or empty text layer.")
    elif page.get("text_origin")=="ocr":
        result["limitations"].append(f"Physical page {number}: reread formula characters and OCR against the image.")
    for word in words:
        word.setdefault("display_bbox",transform(word["bbox"],page["native_to_display"]))
    ordered,gaps,reason=reading_blocks(words,width)
    page.update(gaps=gaps,reading_order=reason)
    for index,block in enumerate(ordered,1):
        result["segments"].append({"segment_id":f"{result['source_id']}:p{number}:{index}",
                                   "text":" ".join(w["text"] for w in block),"page":number,
                                   "bbox":union([w["bbox"] for w in block]),
                                   "display_bbox":union([w["display_bbox"] for w in block]),"words":block})


def finish_geometry(result):
    page_map={page["page"]:page for page in result["pages"]}
    result["margin_candidates"]=margin_candidates(result["segments"],page_map)
    for index,table in enumerate(result["tables"]):
        for previous in result["tables"][:index]:
            if (previous["page"]+1==table["page"] and previous["header"]==table["header"]
                    and any(table["header"])):
                result["continuation_candidates"].append({"pages":[previous["page"],table["page"]],
                                                          "header":table["header"],
                                                          "regions":[previous["bbox"],table["bbox"]]})
    result["status"]="review" if result["limitations"] else "checked"
    return result


def extract(path, pages=None, maximum=None, characters=False, ocr=False, language="eng",
            render=None, identity=None, parser=None, renderer=None):
    fingerprint = sha(path)
    display_name = identity or path.name
    result = {"source_id": f"{display_name}@{fingerprint}", "path": display_name, "sha256": fingerprint,
              "segments": [], "pages": [], "tables": [], "limitations": [], "margin_candidates": [],
              "continuation_candidates": [], "ocr_runs": [], "previews": [], "status": "checked"}
    choices=("pymupdf","pdfplumber","poppler","pypdf")
    def available(name):
        if name=="poppler":
            return bool(shutil.which("pdftotext") and shutil.which("pdfinfo"))
        return find_spec(name) is not None

    if parser is None:
        parser=next((name for name in choices if available(name)),None)
    if parser not in choices or not available(parser):
        raise ValueError(f"PDF parser unavailable: {parser or 'install PyMuPDF, pdfplumber, Poppler or pypdf'}")
    result["extraction_options"]={"pages":pages,"maximum":maximum,"characters":characters,
                                  "ocr":ocr,"language":language,"renderer":renderer}
    if parser in {"poppler","pypdf"}:
        (poppler if parser=="poppler" else pypdf_text)(path,result,pages,maximum,render,renderer)
        if characters or ocr:
            result["limitations"].append("Character geometry and OCR require PyMuPDF or pdfplumber.")
        if any(page["needs_reading"] for page in result["pages"]):
            result["limitations"].append("Some pages have sparse text; read the available page renderings.")
        result["status"] = "review"
        return result
    if parser=="pdfplumber":
        import pdfplumber
        from pdfminer.pdfexceptions import PDFException
        try:
            with pdfplumber.open(path) as doc:
                selected=selected_pages(pages,len(doc.pages),maximum)
                result.update(parser="pdfplumber",parser_version=pdfplumber.__version__,
                              total_pages=len(doc.pages),selected_pages=selected,
                              mode="characters" if characters else "words")
                for number in selected:
                    page,words,images,tables=plumber_page(doc.pages[number-1],number,characters)
                    result["tables"].extend(tables)
                    geometry_page(path,result,page,words,images,ocr,language,render,renderer)
        except PDFException as error:
            raise ValueError(f"pdfplumber could not read this PDF: {error}") from error
        return finish_geometry(result)
    import pymupdf as fitz
    with fitz.open(path) as doc:
        if doc.needs_pass:
            raise ValueError("PDF requires an authorized unlocked copy")
        selected = selected_pages(pages, doc.page_count, maximum)
        result.update(parser="pymupdf", parser_version=fitz.VersionBind, total_pages=doc.page_count,
                      selected_pages=selected, mode="characters" if characters else "words")
        for number in selected:
            page = doc[number - 1]
            width, height = page.cropbox.width, page.cropbox.height
            words = [{"text": word[4], "bbox": list(word[:4]), "block": word[5], "source_line": word[6]}
                     for word in page.get_text("words") if ws(word[4])]
            images = [x["bbox"] for x in page.get_image_info()]
            page_data = {"page": number, "rotation": page.rotation, "native_size": [width, height],
                         "display_size": [page.rect.width, page.rect.height], "cropbox": list(page.cropbox),
                         "native_to_display": list(page.rotation_matrix),
                         "display_to_native":list(page.derotation_matrix), "geometry": True}
            geometry_page(path,result,page_data,words,images,ocr,language,render,renderer,page)
            if characters:
                chars = []
                for block in page.get_text("rawdict", flags=fitz.TEXTFLAGS_RAWDICT & ~fitz.TEXT_PRESERVE_IMAGES)["blocks"]:
                    for line in block.get("lines", []):
                        for span in line["spans"]:
                            chars.extend({"text": ch["c"], "size": span["size"], "font": span["font"],
                                          "bbox": list(ch["bbox"]),
                                          "display_bbox": list(fitz.Rect(ch["bbox"]) * page.rotation_matrix)}
                                         for ch in span["chars"])
                page_data["characters"] = chars
            if page.get_drawings() and hasattr(page, "find_tables"):
                try:
                    with redirect_stdout(StringIO()):
                        tables = page.find_tables().tables
                    for table in tables:
                        rows = table.extract()
                        result["tables"].append({"page": number, "bbox": list(table.bbox), "rows": rows,
                                                 "cells": [list(c) if c else None for c in table.cells],
                                                 "header": list(table.header.names)})
                except (RuntimeError, ValueError) as exc:
                    result["limitations"].append(f"Physical page {number}: table geometry unavailable ({exc}).")
    return finish_geometry(result)


def find_phrases(report, phrases):
    pages = {p["page"]: p for p in report["pages"]}
    matches = {}
    for phrase in phrases:
        needle = ws(phrase)
        pattern = re.compile(r"(?<!\w)" + re.escape(needle) + r"(?!\w)", re.I)
        locations = []
        for number, data in pages.items():
            rows = [s for s in report["segments"] if s["page"] == number]
            words = [w for row in rows for w in
                     (row["words"] or [{"text": t, "display_bbox": None} for t in ws(row["text"]).split()])]
            if data.get("geometry"):
                width, height = data["display_size"]
                words = [w for w in words if (box := w["display_bbox"]) and -.05 <= box[0] < box[2] <= width+.05
                         and -.05 <= box[1] < box[3] <= height+.05]
            offsets, end = [], 0
            for word in words:
                offsets.append((end, end + len(word["text"]), word))
                end += len(word["text"]) + 1
            for match in pattern.finditer(" ".join(w["text"] for w in words)):
                boxes = [w["display_bbox"] for begin, finish, w in offsets
                         if begin < match.end() and finish > match.start() and w.get("display_bbox")]
                locations.append({"page": number, "display_bbox": union(boxes)})
        matches[phrase] = locations
    return matches


def cli():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pdf", help="PDF file, or 'extract' followed by a PDF file")
    parser.add_argument("source", nargs="?")
    parser.add_argument("--pages")
    parser.add_argument("--max-pages", type=int)
    parser.add_argument("--find", action="append", default=[])
    parser.add_argument("--characters", action="store_true")
    parser.add_argument("--ocr", action="store_true")
    parser.add_argument("--ocr-language", default="eng")
    parser.add_argument("--render", type=Path, metavar="DIRECTORY")
    parser.add_argument("--parser",choices=("pymupdf","pdfplumber","poppler","pypdf"))
    parser.add_argument("--renderer",choices=("pymupdf","pypdfium2","pdftoppm"))
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    try:
        if args.max_pages is not None and args.max_pages <= 0:
            raise ValueError("--max-pages must be positive")
        if (args.pdf == "extract") != bool(args.source):
            raise ValueError("Use 'extract PDF' or 'PDF'")
        if any(not ws(phrase) for phrase in args.find):
            raise ValueError("--find requires a nonempty phrase")
        if args.ocr and not args.render:
            if not args.report:
                raise ValueError("Specify --render DIRECTORY or --report FILE for OCR artifacts")
            args.render = args.report.parent / (args.report.stem + "-previews")
        pdf = Path(args.source or args.pdf).resolve(strict=True)
        extracting = args.pdf == "extract"
        report = extract(pdf, args.pages, args.max_pages if extracting else None, args.characters,
                         args.ocr, args.ocr_language, args.render,parser=args.parser,renderer=args.renderer)
        if not extracting:
            matches = find_phrases(report, args.find)
            missing = [phrase for phrase, hits in matches.items() if not hits]
            over = args.max_pages is not None and report["total_pages"] > args.max_pages
            report.update(matches=matches, missing=missing, max_pages=args.max_pages, page_limit_exceeded=over)
            if missing or over:
                report["status"] = "review"
            if not args.characters:
                del report["segments"]
        dump(report, args.report)
        return 0 if report["status"] == "checked" else 2
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
        dump({"status": "failed", "error": str(exc)}, args.report)
        return 1


if __name__ == "__main__":
    raise SystemExit(cli())
