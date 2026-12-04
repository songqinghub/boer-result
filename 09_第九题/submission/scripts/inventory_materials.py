"""Inventory case inputs and provide shared path/JSON utilities."""

import argparse
import json
import ntpath
import os
from pathlib import Path, PurePosixPath
import sys


TEXT = {".md", ".txt", ".log", ".json", ".jsonl", ".csv", ".tsv", ".ini",
        ".cfg", ".conf", ".toml", ".yaml", ".yml", ".py", ".tex", ".rst"}
NATIVE = {".pdf", ".docx", ".odt", ".xlsx", ".xlsm", ".xls", ".ods", ".pptx",
          ".png", ".jpeg", ".jpg", ".tif", ".tiff", ".svg", ".parquet", ".zip"}
CONTROLS = {"case.json", "task.md", "task.txt"}
EXCLUDED = {".git", "__pycache__"}


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key {key!r}")
        result[key] = value
    return result


def reject_constant(value):
    raise ValueError(f"invalid JSON constant {value}")


def loads_json(source):
    return json.loads(source, object_pairs_hook=unique_object, parse_constant=reject_constant)


def read_json(path):
    return loads_json(path.read_text(encoding="utf-8-sig"))


def dump_json(data, target):
    payload = json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    if target == "-":
        sys.stdout.buffer.write(payload.encode("utf-8"))
    else:
        path = Path(target)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(payload, encoding="utf-8")


def tokens(pointer):
    if pointer == "":
        return []
    if not isinstance(pointer, str) or not pointer.startswith("/"):
        raise ValueError("expected JSON Pointer beginning with /")
    parts = pointer[1:].split("/")
    for part in parts:
        if "~" in part.replace("~0", "").replace("~1", ""):
            raise ValueError(f"invalid JSON Pointer escape in {part!r}")
    return [part.replace("~1", "/").replace("~0", "~") for part in parts]


def get_pointer(value, pointer):
    for token in tokens(pointer):
        if isinstance(value, list):
            if not token.isascii() or not token.isdecimal() or (len(token) > 1 and token[0] == "0"):
                raise ValueError(f"invalid array index {token!r}")
            value = value[int(token)]
        elif isinstance(value, dict):
            value = value[token]
        else:
            raise ValueError(f"cannot descend through a scalar at {token!r}")
    return value


def child_pointer(pointer, key):
    return pointer + "/" + str(key).replace("~", "~0").replace("/", "~1")


def safe_path(root, raw):
    """Resolve a portable relative path without accepting links or traversal."""
    if not isinstance(raw, str) or not raw or any(ord(ch) < 32 for ch in raw):
        raise ValueError("expected a non-empty relative file path")
    normalized = raw.replace("\\", "/")
    if ntpath.splitdrive(normalized)[0] or normalized.startswith("/"):
        raise ValueError("absolute or drive-relative path")
    parts = PurePosixPath(normalized).parts
    if not parts or any(part == ".." or ":" in part or part.endswith((" ", ".")) for part in parts):
        raise ValueError("path contains traversal or a nonportable component")
    candidate = root
    for part in parts:
        candidate = candidate / part
        is_junction = getattr(candidate, "is_junction", lambda: False)
        if candidate.is_symlink() or is_junction():
            raise ValueError("symbolic link or junction in path")
    candidate = candidate.resolve()
    if not candidate.is_relative_to(root) or candidate == root:
        raise ValueError("path resolves outside the root or to the root itself")
    return candidate


def inventory(root, names):
    issues = []
    materials = []
    inline = []
    controls = set(CONTROLS)
    explicit = []
    try:
        case = read_json(safe_path(root, "case.json"))
        if not isinstance(case, dict):
            raise ValueError("expected a JSON object")
        task_file = case.get("task_file")
        if isinstance(task_file, str):
            controls.add(safe_path(root, task_file).relative_to(root).as_posix().casefold())
        for field, data, dest in (
            ("research_files", case.get("research_files", []), explicit),
            ("research_pointers", case.get("research_pointers", []), inline),
        ):
            if not isinstance(data, list):
                issues.append({"location": f"case.json#/{field}", "message": "expected array"})
                continue
            for index, item in enumerate(data):
                try:
                    if field == "research_files":
                        dest.append(safe_path(root, item).relative_to(root).as_posix())
                    else:
                        if item == "" or not tokens(item):
                            raise ValueError("mark a specific research node, not the case root")
                        get_pointer(case, item)
                        if tokens(item)[0] in {"case_id", "output_contract", "research_pointers",
                                               "research_files", "task", "task_file"}:
                            raise ValueError("this node is reserved for case control data")
                        dest.append(item)
                except (OSError, ValueError, KeyError, IndexError) as exc:
                    issues.append({"location": f"case.json#/{field}/{index}", "message": str(exc)})
    except (OSError, ValueError) as exc:
        issues.append({"location": "case.json", "message": str(exc)})

    def walk_error(exc):
        issues.append({"location": str(exc.filename), "message": str(exc)})

    def scan():
        for directory, folders, files in os.walk(root, onerror=walk_error):
            folders.sort()
            for folder in folders[:]:
                path = Path(directory, folder)
                if folder.casefold() in EXCLUDED or path.is_symlink() or getattr(path, "is_junction", lambda: False)():
                    folders.remove(folder)
                    if folder.casefold() not in EXCLUDED:
                        yield path.relative_to(root).as_posix()
            for filename in sorted(files):
                yield Path(directory, filename).relative_to(root).as_posix()

    seen = set()
    for name in names or sorted(set(scan()) | set(explicit)):
        try:
            path = safe_path(root, name)
            rel = path.relative_to(root).as_posix()
            if any(part.casefold() in EXCLUDED for part in PurePosixPath(rel).parts):
                continue
            key = os.path.normcase(rel)
            if key in seen:
                continue
            seen.add(key)
            is_control = rel.casefold() in controls
            kind = "control" if is_control else "text" if path.suffix.lower() in TEXT else "native" if path.suffix.lower() in NATIVE else "unknown"
            row = {"path": rel, "kind": kind, "declared_research": key in {os.path.normcase(p) for p in explicit}}
            try:
                if not path.is_file():
                    raise OSError("missing or not a regular file")
                row["bytes"] = path.stat().st_size
                with path.open("rb") as stream:
                    stream.read(1)
                row["status"] = {"control": "control_only", "text": "ready",
                                 "native": "native_read_required", "unknown": "unknown_format"}[kind]
            except OSError as exc:
                row.update(status="unreadable", message=str(exc))
                issues.append({"location": rel, "message": str(exc)})
            materials.append(row)
        except (OSError, ValueError) as exc:
            issues.append({"location": name, "message": str(exc)})
            materials.append({"path": name, "kind": "unknown", "status": "unreadable"})
    return {"materials": materials, "inline_research": list(dict.fromkeys(inline)), "issues": issues}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", default="/input", type=Path)
    parser.add_argument("--file", action="append", default=[], help="case-relative file, repeatable")
    parser.add_argument("--out", default="-")
    args = parser.parse_args()
    root = args.input.resolve()
    report = inventory(root, args.file)
    dump_json(report, args.out)
    return 2 if report["issues"] else 0


if __name__ == "__main__":
    sys.exit(main())
