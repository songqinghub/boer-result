"""Index the case attachments, find evidence and validate or assemble a case result."""
import argparse
import csv
from hashlib import sha256
import json
from pathlib import Path
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile
from subprocess import SubprocessError

from case_output import validate
from compat_layout import parse_document
from contract import check_files, read, write
from delivery import deliver
from ooxml_sources import parts
from source_records import delimited_records, json_records, lookup

TEXT = {".txt", ".md", ".rst", ".log"}
OFFICE = {".docx", ".pptx", ".xlsx"}


def source_index(folder, work, lang):
    folder = folder.resolve()
    work = work.resolve()
    if not folder.is_dir() or folder == work or work in folder.parents:
        raise ValueError("choose an existing input folder and a separate work directory")
    case_path = folder / "case.json"
    case = read(case_path) if case_path.is_file() else {}
    if not isinstance(case, dict):
        raise ValueError("case.json must contain an object")
    files, sources, records, issues = [], [], [], []

    def append(source, location, text, extra=None):
        anchor = "s" + sha256(f"{source}\0{location}".encode("utf-8")).hexdigest()[:20]
        sources.append({"id": anchor, "source": source, "location": location, "text": text, **(extra or {})})
        return anchor

    for file in sorted(folder.rglob("*")):
        if not file.is_file() or file.is_symlink() or work in file.parents:
            continue
        name = file.relative_to(folder).as_posix()
        files.append({"path": name, "bytes": file.stat().st_size})
        ext = file.suffix.lower()
        issue = lambda location, reason: issues.append({"file": name, "location": location, "reason": reason})
        try:
            if file == case_path:
                data = {k: v for k, v in case.items() if k not in {"case_id", "output_contract", "task"}}
                records.extend(json_records(data, name, append))
            elif ext == ".json":
                records.extend(json_records(read(file), name, append))
            elif ext == ".jsonl":
                for n, text in enumerate(file.read_text(encoding="utf-8-sig").splitlines(), 1):
                    if not text.strip():
                        continue
                    try:
                        row = json.loads(text)
                    except ValueError as exc:
                        issue(f"L{n}", str(exc))
                    else:
                        records.extend(json_records(row, name, append, f"L{n}:"))
            elif ext in {".csv", ".tsv"}:
                records.extend(delimited_records(file, name, append))
            elif ext == ".pdf":
                layout = parse_document(file, lang)
                for page in layout["pages"]:
                    for line in page["lines"] + page["marginalia"]:
                        append(name, line["id"], line["text"], {"page": page["page"], "bbox": line["bbox"],
                                                               "method": line["method"]})
                for error in layout["issues"]:
                    issue(error.get("anchor", f'p{error["page"]}' if "page" in error else ""), error["reason"])
            elif ext in OFFICE:
                for location, text, *metadata in parts(file, issue):
                    if text.strip():
                        append(name, location, text, metadata[0] if metadata else None)
            elif ext in TEXT:
                raw_lines = file.read_text(encoding="utf-8-sig").splitlines()
                start = None
                for number, line in enumerate(raw_lines + [""], 1):
                    if line.strip():
                        start = number if start is None else start
                    elif start is not None:
                        append(name, f"L{start}-L{number-1}", "\n".join(raw_lines[start-1:number-1]))
                        start = None
            else:
                issue("", "unsupported attachment; inspect the original application format")
        except (OSError, ValueError, KeyError, TypeError, ImportError, RuntimeError, BadZipFile,
                ParseError, SubprocessError, csv.Error) as error:
            issue("", str(error))
    index = {"case_id": case.get("case_id"), "files": files, "sources": sources, "records": records, "issues": issues}
    write(work / "sources.json", index)
    return index


def find(index, terms, source, location, limit):
    if limit < 1 or any(not term.strip() for term in terms):
        raise ValueError("provide nonempty terms and a positive limit")
    terms = tuple(term.casefold() for term in terms)
    total = 0
    matches = []
    for record in index["sources"]:
        if (source and record["source"] != source) or not record["location"].startswith(location):
            continue
        quote = record["text"]
        if not all(term in quote.casefold() for term in terms):
            continue
        total += 1
        if len(matches) < limit:
            matches.append({**{k: v for k, v in record.items() if k != "text"},
                            "excerpts": [{"quote": quote, "start": 0, "end": len(quote)}]})
    return {"case_id": index["case_id"], "total": total, "matches": matches}


def check_result(case, result, sources=None):
    case_data, values = read(case), read(result)
    problems = validate(case_data, values)
    schema = case_data.get("output_contract")
    if not problems and isinstance(schema, dict) and ("properties" in schema or "$schema" in schema):
        try:
            check_files(schema, values, result.parent)
        except (OSError, KeyError, ValueError) as error:
            problems.append(str(error))
    if sources is not None and isinstance(values, dict):
        by_id = {record["id"]: record["text"] for record in read(sources)["sources"]}
        for n, record in enumerate(values.get("evidence", [])):
            if not isinstance(record, dict):
                problems.append(f"evidence[{n}] needs an ID and literal quote")
                continue
            text = record.get("quote")
            if not isinstance(text, str) or not text or text not in by_id.get(record.get("id"), ""):
                problems.append(f"evidence[{n}] has an unknown source or a nonliteral quote")
    return problems


def parser():
    cli = argparse.ArgumentParser(description=__doc__)
    operations = cli.add_subparsers(dest="op", required=True)
    index = operations.add_parser("index")
    index.add_argument("--input", type=Path, default=Path("/input"))
    index.add_argument("--work", type=Path, default=Path("/app/work"))
    index.add_argument("--lang", default="eng")
    search = operations.add_parser("find")
    search.add_argument("terms", nargs="+")
    search.add_argument("--source")
    search.add_argument("--location", default="")
    rows = operations.add_parser("rows")
    rows.add_argument("--source", required=True)
    rows.add_argument("--where", nargs=2, action="append", default=[], metavar=("FIELD", "VALUE"))
    rows.add_argument("--select", action="append", default=[], metavar="FIELD")
    for query in (search, rows):
        query.add_argument("--index", type=Path, default=Path("/app/work/sources.json"))
        query.add_argument("--limit", type=int, default=12)
    check = operations.add_parser("check")
    check.add_argument("--index", type=Path)
    delivery = operations.add_parser("deliver")
    for operation in (check, delivery):
        operation.add_argument("--case", type=Path, default=Path("/input/case.json"))
        operation.add_argument("--result", type=Path, default=Path("/app/output/result.json"))
    delivery.add_argument("--fields", type=Path)
    for mode in ("json", "text", "file"):
        fields = ("DEST", "FILE", "POINTER") if mode == "json" else ("DEST", "FILE")
        delivery.add_argument("--" + mode, nargs=len(fields), metavar=fields, action="append", default=[])
    return cli


def main(argv=None):
    cli = parser()
    args = cli.parse_args(argv)
    try:
        if args.op == "index":
            data = source_index(args.input, args.work, args.lang)
            payload = {"case_id": data["case_id"], "files": len(data["files"]),
                       "anchors": len(data["sources"]), "issues": data["issues"]}
        elif args.op == "find":
            payload = find(read(args.index), args.terms, args.source, args.location, args.limit)
        elif args.op == "rows":
            payload = lookup(read(args.index), args.source, args.where, args.select, args.limit)
        elif args.op == "deliver":
            print(deliver(args.case, args.result, args.fields, args.json, args.text, args.file))
            return 0
        else:
            payload = {"contract_errors": check_result(args.case, args.result, args.index)}
        print(json.dumps(payload, ensure_ascii=False))
        return int(bool(payload.get("contract_errors")))
    except (OSError, ValueError, TypeError, IndexError, KeyError) as error:
        cli.exit(1, f"{error}\n")


if __name__ == "__main__":
    raise SystemExit(main())
