"""Local case orchestration for the compatibility entry point."""
import argparse
from collections import defaultdict
from hashlib import sha256
from pathlib import Path
import subprocess
from xml.etree.ElementTree import ParseError

from case_output import context, finalize
from compat_layout import parse_document
from passages import search
from parse_pdf import save_layout
from compat_io import atomic_text
from contract import read, write


def parser():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--input", type=Path, default=Path("/input"))
    cli.add_argument("--work", type=Path, default=Path("/app/work"))
    cli.add_argument("--output", type=Path, default=Path("/app/output"))
    cli.add_argument("--fields", type=Path)
    cli.add_argument("--pdf", action="append", help="relative PDF path, repeat to select multiple files")
    cli.add_argument("--lang", default="eng", help="Tesseract languages, e.g. chi_sim+eng")
    cli.add_argument("--find", action="append", default=[], help="find a passage, repeat to search multiple phrases")
    return cli


def select(root, requested, cli):
    if not requested:
        return sorted(f for f in root.rglob("*") if f.is_file() and not f.is_symlink()
                      and f.suffix.lower() == ".pdf")
    chosen = {}
    for name in requested:
        original = root / name
        path = original.resolve()
        if (Path(name).is_absolute() or ".." in Path(name).parts or original != path or
                root not in path.parents or
                path.suffix.lower() != ".pdf" or not path.is_file()):
            cli.error("--pdf must name a PDF in the supplied materials")
        chosen[path] = None
    return list(chosen)


def append_document(out, path, rel, lang, queries, results, evidence, body, issues):
    key = sha256(rel.encode("utf-8")).hexdigest()[:16]
    dest = out / "documents" / key / "layout.json"
    layout = parse_document(path, lang)
    save_layout(dest, layout)

    results["documents"].append({"file": rel, "layout": dest.relative_to(out).as_posix(),
                                 "pages": len(layout["pages"]), "sha256": layout["source_sha256"]})
    structure = layout["structure"]
    for target, entries in (
        ("sections", structure["headings"]), ("paragraphs", structure["paragraphs"]),
        ("figures", (item for item in structure["objects"] if item["kind"] == "figure")),
        ("continued_tables", structure["continued_tables"]),
    ):
        results[target].extend({"file": rel, **item} for item in entries)
    issues.extend({"file": rel, **item} for item in layout["issues"])
    results["passage_matches"].extend({"file": rel, "phrase": phrase, "matches": search(layout, phrase)}
                                      for phrase in queries)
    body.append("# " + rel)
    paragraphs = defaultdict(list)
    for item in structure["paragraphs"]:
        paragraphs[item["page"]].append(item["text"])
    for page in layout["pages"]:
        number, folio = page["page"], page["folio"]
        results["folios"].append({"file": rel, **folio})
        printed = folio["printed"]
        body.append(f"## PDF p. {number}" + (f" · {printed}" if printed else ""))
        body.extend(paragraphs[number])
        for line in page["lines"] + page["marginalia"]:
            record = {"file": rel, "page": number, "printed": printed, "line": line["id"],
                      "bbox": line["bbox"], "role": line["role"],
                      "text": line.get("display_text", line["text"]), "method": line["method"]}
            evidence.append(record)
            if line["role"] == "numbered_equation":
                results["equations"].append(record)
        results["tables"].extend({"file": rel, "page": number, "index": i, **table}
                                 for i, table in enumerate(page["tables"], 1))


def main(argv=None):
    cli = parser()
    args = cli.parse_args(argv)
    try:
        root, work, out, case = context(args)
        if any(not query.strip() for query in args.find):
            raise ValueError("--find needs a nonempty phrase")
        paths = select(root, args.pdf, cli)
        main_result = {name: [] for name in ("documents", "sections", "paragraphs", "tables",
                                             "continued_tables", "equations", "figures", "folios",
                                             "passage_matches")}
        evidence, body, issues = [], [], []
        for path in paths:
            rel = path.relative_to(root).as_posix()
            try:
                append_document(out, path, rel, args.lang, args.find, main_result, evidence, body, issues)
            except (ValueError, RuntimeError, ImportError, OSError, subprocess.SubprocessError, ParseError) as error:
                issues.append({"file": rel, "reason": str(error)})
        if not paths:
            issues.append({"reason": "No PDF in the supplied materials"})
        if main_result["documents"] and not main_result["paragraphs"]:
            issues.append({"reason": "No readable body text recovered; inspect the original pages"})
        text = "\n\n".join(body)
        with atomic_text(out / "document.md") as stream:
            stream.write(text + "\n")
        write(out / "evidence.json", evidence)
        artifacts = ["document.md", "evidence.json"]
        for document in main_result["documents"]:
            layout_path = Path(document["layout"])
            artifacts.extend(p.as_posix() for p in
                             (layout_path, layout_path.with_suffix(".txt"), layout_path.with_suffix(".tables.tsv")))
        extracted = {**main_result, "main_result": main_result, "text": text, "evidence": evidence,
                     "sources": evidence, "headings": main_result["sections"],
                     "reading_order": main_result["paragraphs"], "status": "partial" if issues else "success",
                     "uncertainty": issues, "artifacts": artifacts}
        write(work / "extracted.json", extracted)
        return finalize(case, extracted, args.fields, work, out)
    except (OSError, ValueError) as error:
        cli.exit(1, f"{error}\n")
