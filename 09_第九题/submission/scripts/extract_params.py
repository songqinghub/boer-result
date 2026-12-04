"""Extract located parameter candidates and explicit effective evidence."""

import argparse
import csv
from decimal import Decimal, InvalidOperation
import io
import json
from pathlib import Path
import re
import sys

from inventory_materials import child_pointer, dump_json, get_pointer, inventory, loads_json, safe_path, tokens


DIMENSIONS = {
    "target": ("target", "artifact"), "run": ("run", "run_id"), "phase": ("phase", "stage"),
    "group": ("group", "arm"), "version": ("version", "code_version"),
    "split": ("split", "partition"), "object": ("object", "subject", "metric"),
}
STATES = {
    "default": "default", "planned": "planned", "plan": "planned",
    "configured": "configured", "config": "configured", "launched": "launched",
    "launch": "launched", "effective": "effective", "applied": "effective",
    "measured": "measured", "observed": "measured", "cache_hit": "cache",
    "cached": "cache",
}
STATE_KEYS = ("state", "status", "event")
IDENTITY_KEYS = {alias for aliases in DIMENSIONS.values() for alias in aliases}
METADATA = IDENTITY_KEYS | set(STATE_KEYS) | {"unit", "units", "field", "parameter", "value"}
ASSIGNMENT = re.compile(
    r"""(?<![\w.-])(?P<key>[\w][\w./-]{0,79})\s*(?:=|:(?=\s|["']))\s*"""
    r"""(?P<value>"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|"""
    r"""[^\s,;#|]+(?:[ \t]+(?:ms|s|min|h|Hz|kHz|MHz|GHz|KiB|MiB|GiB|MB|GB|mm|cm|m|V|mV|mA|A|Pa|kPa|MPa|K|°C|%)(?=$|[\s,;#|]))?)"""
)
QUANTITY = re.compile(r"^([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)\s*((?:[^\W\d_]|[%°‰/]).*)?$")
CSV_SUFFIX = {".csv": ",", ".tsv": "\t"}


def context(fields, inherited, default_state):
    fields = {str(key).lower(): str(value).strip("'\"") for key, value in fields.items()
              if value is not None and isinstance(value, (str, int, float))}
    scope = dict(inherited.get("scope", {}))
    for name, aliases in DIMENSIONS.items():
        value = next((fields[key] for key in aliases if fields.get(key)), None)
        if value is not None:
            scope[name] = value
    tag = next((fields[key] for key in STATE_KEYS if fields.get(key)), "")
    state = STATES.get(tag.lower(), "unspecified") if tag else inherited.get("state", default_state)
    return {"scope": scope, "state": state, "state_label": tag or inherited.get("state_label", "")}


def short_excerpt(text):
    return text if len(text) <= 320 else text[:317] + "..."


def candidate(path, at, field, raw, excerpt, ctx, declared_unit=""):
    rendered = raw.strip()
    quantity = QUANTITY.fullmatch(rendered.strip("'\""))
    unit = str(declared_unit) if declared_unit else ""
    value = rendered
    if quantity:
        value = quantity[1]
        if not unit:
            unit = quantity[2] or ""
    # JSON strings and CSV fields may quote a scalar; raw_value retains that spelling.
    return {"file": path, "at": at, "field": field, "raw_value": raw,
            "value": value, "unit": unit, "excerpt": short_excerpt(excerpt),
            "scope": dict(ctx["scope"]), "state": ctx["state"], "state_label": ctx["state_label"]}


def json_spans(source):
    """Record the precise source spelling for each JSON value and key."""
    decoder = json.JSONDecoder()
    whitespace = re.compile(r"\s*")
    spans = {}
    keys = {}

    def ws(index):
        return whitespace.match(source, index).end()

    def consume(index, pointer):
        start = ws(index)
        char = source[start]
        if char not in "{[":
            _, end = decoder.raw_decode(source, start)
        else:
            pos = ws(start + 1)
            index_in_list = 0
            close = "}" if char == "{" else "]"
            while source[pos] != close:
                if char == "{":
                    key, key_end = decoder.raw_decode(source, pos)
                    child = child_pointer(pointer, key)
                    keys[child] = source[pos:key_end]
                    pos = ws(key_end) + 1
                else:
                    child = child_pointer(pointer, index_in_list)
                    index_in_list += 1
                pos = ws(consume(pos, child))
                if source[pos] == ",":
                    pos = ws(pos + 1)
            end = pos + 1
        spans[pointer] = (start, end)
        return end

    consume(0, "")
    return spans, keys


def extract_json(source, path, prefixes=None, line=None):
    doc = loads_json(source)
    spans, keys = json_spans(source)
    default = "configured" if Path(path).stem.lower() in {"config", "settings", "params"} else "unspecified"

    def raw(pointer):
        start, end = spans[pointer]
        return source[start:end]

    def position(pointer):
        result = {"kind": "json_pointer", "pointer": pointer}
        if line is not None:
            result["line"] = line
        return result

    def visit(value, pointer, ctx):
        if isinstance(value, dict):
            ctx = context(value, ctx, default)
            named = value.get("field", value.get("parameter"))
            if isinstance(named, str) and "value" in value and not isinstance(value["value"], (dict, list)):
                loc = child_pointer(pointer, "value")
                row = candidate(path, position(loc), named, raw(loc), raw(pointer), ctx, value.get("unit") or "")
                row["raw_field"] = raw(child_pointer(pointer, "field" if "field" in value else "parameter"))
                yield row
            for key, item in value.items():
                if key.lower() in METADATA:
                    continue
                yield from visit(item, child_pointer(pointer, key), ctx)
        elif isinstance(value, list):
            for i, item in enumerate(value):
                yield from visit(item, child_pointer(pointer, i), ctx)
        else:
            parts = tokens(pointer)
            name = next((part for part in reversed(parts) if not part.isdecimal()), pointer)
            row = candidate(path, position(pointer), name, raw(pointer), f"{keys.get(pointer, repr(name))}: {raw(pointer)}", ctx)
            if pointer in keys:
                row["raw_field"] = keys[pointer]
            yield row

    blank = {"scope": {}, "state": default}
    if prefixes is None:
        yield from visit(doc, "", blank)
    else:
        seen = set()
        for prefix in prefixes:
            for row in visit(get_pointer(doc, prefix), prefix, blank):
                actual = row["at"]["pointer"]
                if actual not in seen:
                    seen.add(actual)
                    yield row


def extract_table(source, path, delimiter, issues):
    reader = csv.reader(io.StringIO(source, newline=""), delimiter=delimiter, strict=True)
    header = next(reader, [])
    if not header or not all(header) or len(set(header)) != len(header):
        raise ValueError("table header missing, empty or duplicated")
    prior_line = reader.line_num
    physical = source.splitlines()
    for row_number, cells in enumerate(reader, 2):
        start = prior_line + 1
        prior_line = reader.line_num
        if not cells:
            continue
        if len(cells) != len(header):
            issues.append({"location": f"{path}:L{start}", "message": f"expected {len(header)} columns, got {len(cells)}"})
            continue
        values = dict(zip(header, cells))
        ctx = context(values, {}, "unspecified")
        field_column = next((name for name in ("field", "parameter") if values.get(name)), None)
        columns = ["value"] if field_column and "value" in values else [name for name in header if name.lower() not in METADATA]
        for key in columns:
            if not values[key].strip():
                continue
            at = {"kind": "table", "row": row_number, "column": key,
                  "column_index": header.index(key) + 1, "line": start, "line_end": prior_line}
            evidence = "\n".join(physical[start - 1:prior_line])
            yield candidate(path, at, values[field_column] if field_column else key,
                            values[key], evidence, ctx, (values.get("unit") or "") if field_column else "")


def extract_lines(source, path):
    suffix = Path(path).suffix.lower()
    default = "configured" if suffix in {".ini", ".cfg", ".conf", ".toml", ".yaml", ".yml"} else "unspecified"
    section = None
    for line, text in enumerate(source.splitlines(), 1):
        stripped = text.strip()
        if not stripped or stripped.startswith(("#", ";", "//", "<!--")):
            continue
        if suffix in {".ini", ".toml", ".cfg"} and stripped.startswith("[") and stripped.endswith("]"):
            section = stripped
            continue
        matches = list(ASSIGNMENT.finditer(text))
        values = {match["key"]: match["value"] for match in matches}
        ctx = context(values, {}, default)
        if section:
            ctx["scope"]["section"] = section
        for match in matches:
            field = match["key"]
            if field.lower() in METADATA:
                continue
            at = {"kind": "line", "line": line, "column": match.start("value") + 1}
            unit = values.get("unit", "") if sum(key.lower() not in METADATA for key in values) == 1 else ""
            yield candidate(path, at, field, match["value"], text, ctx, unit)


def fingerprint(row):
    value = row["value"]
    try:
        number = Decimal(value)
        if number.is_finite():
            value = number
    except InvalidOperation:
        pass
    return value, row["unit"]


def evidence_label(row):
    at = row["at"]
    if at["kind"] == "json_pointer":
        record = f":L{at['line']}" if "line" in at else ""
        location = f"{record}#{at['pointer']}"
    elif at["kind"] == "table":
        location = f":R{at['row']} C{at['column_index']} ({at['column']})"
    else:
        location = f":L{at['line']} C{at['column']}"
    return f"{row['id']} {row['file']}{location} = {row['raw_value']}"


def assess(candidates):
    groups = {}
    evidence = []
    for row in candidates:
        if row["state"] not in {"effective", "measured"}:
            continue
        scope = row["scope"]
        established = bool(scope.get("run") and scope.get("phase"))
        evidence.append({"candidate": row["id"], "state": row["state"], "scope_explicit": established,
                         "basis": row["at"], "file": row["file"]})
        if established:
            scope_key = tuple(sorted(scope.items()))
            key = row["field"], scope_key, row["state"]
            groups.setdefault(key, []).append(row)
    conflicts = []
    for (field, scope_key, state), rows in groups.items():
        if len({fingerprint(row) for row in rows}) > 1:
            sides = "; ".join(evidence_label(row) for row in rows)
            run = dict(scope_key)["run"]
            action = (f"Read the original records: {sides}. Record the affected sentences, "
                      "translations, table rows or result fields. Ask: which listed value did "
                      f"run {run} use for the registered artifact, and which record ties it to that artifact?")
            conflicts.append({"id": f"C{len(conflicts) + 1}", "field": field,
                              "scope": dict(scope_key), "state": state,
                              "candidates": [row["id"] for row in rows],
                              "status": "unresolved",
                              "action": action})
    return evidence, conflicts


def extract(root, names, max_bytes):
    inventory_report = inventory(root, names)
    candidates, omitted, deferred = [], [], []
    issues = inventory_report["issues"].copy()
    for entry in inventory_report["materials"]:
        path = entry["path"]
        inline = inventory_report["inline_research"] if path.casefold() == "case.json" else []
        if entry["status"] != "ready" and not (entry["status"] == "control_only" and inline):
            deferred.append({"file": path, "status": entry["status"]})
            continue
        try:
            suffix = Path(path).suffix.lower()
            with safe_path(root, path).open("rb") as stream:
                data = stream.read(max_bytes + 1)
            if len(data) > max_bytes:
                structural = suffix in {".json", *CSV_SUFFIX}
                boundary = 0 if structural else data[:max_bytes].rfind(b"\n") + 1
                omitted.append({"file": path, "from_byte": boundary + 1, "through_byte": entry["bytes"],
                                "from_line": data[:boundary].count(b"\n") + 1,
                                "resume": f"Re-run with --file {path!r} --max-bytes {entry['bytes']} or inspect the omitted original bytes."})
                if not boundary:
                    continue
                data = data[:boundary]
            source = data.decode("utf-8-sig")
            if suffix == ".json":
                candidates.extend(extract_json(source, path, inline or None))
            elif suffix == ".jsonl":
                for line, record in enumerate(source.splitlines(), 1):
                    if not record.strip():
                        continue
                    try:
                        candidates.extend(extract_json(record, path, line=line))
                    except (ValueError, RecursionError) as exc:
                        issues.append({"location": f"{path}:L{line}", "message": str(exc)})
            elif suffix in CSV_SUFFIX:
                candidates.extend(extract_table(source, path, CSV_SUFFIX[suffix], issues))
            else:
                candidates.extend(extract_lines(source, path))
        except (OSError, ValueError, csv.Error, RecursionError) as exc:
            issues.append({"location": path, "message": str(exc)})
    for index, row in enumerate(candidates, 1):
        row["id"] = f"P{index}"
    evidence, conflicts = assess(candidates)
    return {"candidates": candidates, "effective_evidence": evidence, "conflicts": conflicts,
            "issues": issues, "omitted": omitted, "deferred": deferred}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", default="/input", type=Path)
    parser.add_argument("--file", action="append", default=[])
    parser.add_argument("--max-bytes", default=262144, type=int, help="per-file read limit")
    parser.add_argument("--out", default="-")
    args = parser.parse_args()
    if args.max_bytes < 1:
        parser.error("--max-bytes must be positive")
    report = extract(args.input.resolve(), args.file, args.max_bytes)
    dump_json(report, args.out)
    return 2 if report["issues"] or report["omitted"] else 0


if __name__ == "__main__":
    sys.exit(main())
