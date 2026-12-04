"""Check case delivery structure and produce eight source-level readback actions."""

import argparse
from collections import defaultdict
import json
from pathlib import Path
import re
import sys
import zipfile

from inventory_materials import child_pointer, dump_json, get_pointer, read_json, safe_path


CHECKS = {
    "task_artifacts": "Compare task.md and case output_contract with each delivered editable item. Open each item through its normal editor.",
    "body_edit_scope": "Compare the editable body with the requested language, original sections, numbering, equations and citations. For local edits compare untouched spans.",
    "six_elements": "Read each target paragraph against the six-element matrix. Verify step inputs, actions, criteria and outputs and justify exclusions.",
    "values_sources": "Read quantities, units and evidence excerpts at original lines, cells, JSON nodes or native pages. Recompute any derived values.",
    "run_identity": "Start at the formal figure, table or result registry. Follow cache/reuse to its generating run, phase, group, version and split, even when values match.",
    "comparisons_reproduction": "Read denominators and footnotes per metric. Verify matched conditions, repetitions, seeds, environment, commands and unavailable resources.",
    "edits_queries": "Recheck errata in each dependent language, table and result field. Compare both effective records in any unresolved conflict and read the author query.",
    "final_contract": "Reread the original contract, including inline vs external delivery and partial status. Open native previews and check they correspond to the editable files.",
}
ELEMENTS = {"method_steps", "experiment_setup", "parameters", "dataset_split",
            "comparisons", "reproduction_limits"}
TYPES = {
    "object": lambda v: isinstance(v, dict),
    "array": lambda v: isinstance(v, list),
    "string": lambda v: isinstance(v, str),
    "integer": lambda v: type(v) is int,
    "number": lambda v: type(v) in (int, float),
    "boolean": lambda v: type(v) is bool,
    "null": lambda v: v is None,
}
CONTRACT_META = {"required", "type", "properties", "schema", "result_schema", "result_json",
                 "required_fields", "required_result_fields", "fields", "required_artifacts",
                 "required_files", "artifacts", "files", "description", "notes", "format",
                 "language", "sections", "target_sections", "edit_scope", "output_format",
                 "template", "example", "examples", "result_template", "preview",
                 "additionalProperties", "$schema", "$id", "title", "$defs", "definitions",
                 "output_dir", "status", "instructions", "inline", "external"}
FILE_SUFFIX = {".md", ".tex", ".txt", ".json", ".docx", ".odt", ".xlsx", ".pptx", ".pdf", ".png", ".csv", ".tsv"}
NATIVE_SIGNATURE = {".pdf": b"%PDF-", ".png": b"\x89PNG\r\n\x1a\n"}
OOXML = {".docx": "word/document.xml", ".xlsx": "xl/workbook.xml", ".pptx": "ppt/presentation.xml"}


def exact(a, b):
    return json.dumps(a, sort_keys=True, allow_nan=False) == json.dumps(b, sort_keys=True, allow_nan=False)


def describe(value):
    return type(value).__name__


class Audit:
    def __init__(self, output):
        self.output = output
        self.errors = defaultdict(list)
        self.readbacks = defaultdict(list)
        self.linked = set()
        self.done = set()

    def error(self, check, loc, message):
        self.errors[check].append({"location": loc, "message": message})

    def readback(self, check, entry):
        self.readbacks[check].append(entry)

    def artifact(self, relative, loc, check="final_contract"):
        try:
            path = safe_path(self.output, relative)
            if not path.is_file():
                raise ValueError(f"required output file missing: {relative!r}")
            if path.stat().st_size == 0:
                raise ValueError(f"output file is empty: {relative!r}")
            if path in self.linked:
                return path
            suffix = path.suffix.lower()
            if suffix in NATIVE_SIGNATURE:
                with path.open("rb") as stream:
                    expected = NATIVE_SIGNATURE[suffix]
                    if stream.read(len(expected)) != expected:
                        raise ValueError(f"file signature disagrees with {suffix}")
            if suffix in OOXML:
                with zipfile.ZipFile(path) as content:
                    if OOXML[suffix] not in content.namelist():
                        raise ValueError(f"missing {OOXML[suffix]} inside {relative!r}")
            if suffix == ".json":
                read_json(path)
            elif suffix in {".md", ".txt", ".tex", ".csv", ".tsv"}:
                path.read_text(encoding="utf-8-sig")
            self.linked.add(path)
            return path
        except (OSError, ValueError, zipfile.BadZipFile) as exc:
            self.error(check, loc, str(exc))
            return None

    def report(self):
        return {"valid_machine_checks": not any(self.errors.values()),
                "checks": [{"id": key, "machine_status": "fail" if self.errors[key] else
                            "checked" if key in self.done else "manual_only",
                            "errors": self.errors[key],
                            "readback": {"action": action, "targets": self.readbacks[key]}}
                           for key, action in CHECKS.items()],
                "verified_output_files": sorted(path.relative_to(self.output).as_posix() for path in self.linked)}


def check_schema(audit, value, schema, loc, contract_loc, root_schema):
    def invalid(message):
        audit.error("final_contract", loc, message)

    if isinstance(schema, str) and schema in TYPES:
        schema = {"type": schema}
    if not isinstance(schema, dict):
        return
    if "$ref" in schema:
        ref = schema["$ref"]
        if not isinstance(ref, str) or not ref.startswith("#/"):
            audit.readback("final_contract", {"at": contract_loc, "manual": "Resolve external or unsupported schema reference."})
            return
        try:
            target = get_pointer(root_schema, ref[1:])
            if target is schema:
                raise ValueError("self-referential schema")
            check_schema(audit, value, target, loc, ref, root_schema)
        except (ValueError, KeyError, IndexError, RecursionError) as exc:
            audit.error("final_contract", contract_loc, f"cannot resolve schema reference: {exc}")
        return
    for keyword in ("anyOf", "oneOf", "allOf", "if", "then", "else", "patternProperties", "dependentRequired", "not", "prefixItems"):
        if keyword in schema:
            audit.readback("final_contract", {"at": contract_loc, "result_at": loc,
                                              "manual": f"Evaluate JSON Schema keyword {keyword} against the original contract."})
    types = schema.get("type")
    if types is not None:
        types = types if isinstance(types, list) else [types]
        if not types or any(not isinstance(name, str) or name not in TYPES for name in types):
            audit.error("final_contract", contract_loc, "unrecognized JSON Schema type")
            return
        if not any(TYPES[name](value) for name in types):
            invalid(f"expected {' or '.join(types)}, got {describe(value)}")
            return
    if "const" in schema and not exact(value, schema["const"]):
        invalid("value differs from contract const")
    choices = schema.get("enum")
    if isinstance(choices, list) and not any(exact(value, item) for item in choices):
        invalid("value is outside contract enum")
    if schema.get("format") in ("relative-path", "file-path", "artifact-path") or schema.get("x-output-file") is True:
        audit.artifact(value, loc)
    if isinstance(value, dict):
        properties = schema.get("properties", {})
        needed = schema.get("required", [])
        if not isinstance(needed, list) or any(not isinstance(key, str) for key in needed) or not isinstance(properties, dict):
            audit.error("final_contract", contract_loc, "malformed properties or required list")
            return
        for key in needed:
            if key not in value:
                audit.error("final_contract", child_pointer(loc, key), "required field missing")
        for key, item in value.items():
            item_loc = child_pointer(loc, key)
            if key in properties:
                schema_loc = child_pointer(contract_loc + "/properties", key)
                check_schema(audit, item, properties[key], item_loc, schema_loc, root_schema)
            elif schema.get("additionalProperties") is False:
                audit.error("final_contract", item_loc, "additional field forbidden by contract")
            elif isinstance(schema.get("additionalProperties"), dict):
                check_schema(audit, item, schema["additionalProperties"], item_loc, contract_loc + "/additionalProperties", root_schema)
    if isinstance(value, list):
        item_schema = schema.get("items")
        if isinstance(item_schema, (dict, str)):
            for index, item in enumerate(value):
                check_schema(audit, item, item_schema, child_pointer(loc, index), contract_loc + "/items", root_schema)
    if isinstance(value, (str, list, dict)):
        length = {"str": "Length", "list": "Items", "dict": "Properties"}[type(value).__name__]
        for prefix, fails in (("min", lambda n: len(value) < n), ("max", lambda n: len(value) > n)):
            bound = schema.get(prefix + length)
            if type(bound) is int and fails(bound):
                invalid(f"{prefix}{length} is {bound}, got {len(value)}")
    if isinstance(value, str) and isinstance(schema.get("pattern"), str):
        try:
            if re.search(schema["pattern"], value) is None:
                invalid(f"value does not match pattern {schema['pattern']!r}")
        except re.error as exc:
            audit.error("final_contract", contract_loc, f"invalid or unsupported regex: {exc}")


def required_field(audit, result, key, loc):
    try:
        pointer = key if key.startswith("/") else child_pointer("", key)
        get_pointer(result, pointer)
    except (TypeError, ValueError, KeyError, IndexError) as exc:
        audit.error("final_contract", f"result.json#{pointer}", f"required result field missing or inaccessible ({exc})")
    return loc


def artifacts(audit, result, specs, loc):
    if isinstance(specs, dict):
        if any(key in specs for key in ("path", "filename", "file", "result_pointer")):
            specs = [specs]
        else:
            specs = list(specs.values())
    if not isinstance(specs, list):
        audit.readback("task_artifacts", {"at": loc, "manual": "Interpret the external deliverable description."})
        return
    for index, spec in enumerate(specs):
        here = f"{loc}/{index}"
        path = None
        if isinstance(spec, dict):
            if spec.get("required") is False or spec.get("inline") is True:
                continue
            path = spec.get("path", spec.get("filename", spec.get("file")))
            pointer = spec.get("result_pointer")
            if pointer is not None:
                try:
                    actual = get_pointer(result, pointer)
                    if path is not None and path != actual:
                        audit.error("final_contract", f"result.json#{pointer}", f"contract filename is {path!r}")
                    audit.artifact(actual, f"result.json#{pointer}")
                except (KeyError, ValueError, IndexError) as exc:
                    audit.error("final_contract", f"result.json#{pointer}", f"artifact reference inaccessible: {exc}")
            elif path is None:
                audit.readback("task_artifacts", {"at": here, "manual": "Interpret the artifact role and output location."})
        elif isinstance(spec, str) and (Path(spec).suffix.lower() in FILE_SUFFIX or "/" in spec or "\\" in spec):
            path = spec
        else:
            audit.readback("task_artifacts", {"at": here, "manual": "Read the task for the artifact filename or inline content field."})
        if path is not None:
            audit.artifact(path, here, "task_artifacts")


def check_contract(audit, case, result):
    if "case_id" not in case:
        audit.error("final_contract", "case.json#/case_id", "original case ID unavailable")
    elif "case_id" not in result or not exact(case["case_id"], result["case_id"]):
        audit.error("final_contract", "result.json#/case_id", "value or JSON type differs from original case ID")
    contract = case.get("output_contract")
    if not isinstance(contract, dict):
        if isinstance(contract, list):
            for index, item in enumerate(contract):
                if isinstance(item, str) and re.fullmatch(r"/?[A-Za-z_][\w/-]*", item):
                    required_field(audit, result, item, f"case.json#/output_contract/{index}")
        audit.readback("final_contract", {"at": "case.json#/output_contract", "manual": "Reconcile contract wording, shape and exact requested fields."})
        if "output_contract" not in case:
            audit.error("final_contract", "case.json#/output_contract", "original output contract missing")
        return

    clock = "case.json#/output_contract"
    for key in ("required_fields", "required_result_fields"):
        required = contract.get(key, [])
        if isinstance(required, dict):
            for name, rule in required.items():
                required_field(audit, result, name, clock + "/" + key)
                try:
                    pointer = name if name.startswith("/") else child_pointer("", name)
                    value = get_pointer(result, pointer)
                except (KeyError, ValueError, IndexError):
                    continue
                check_schema(audit, value, rule, "result.json#" + pointer, clock + "/" + key, rule)
        elif isinstance(required, list) and all(isinstance(value, str) for value in required):
            for name in required:
                required_field(audit, result, name, clock + "/" + key)
        else:
            audit.error("final_contract", clock + "/" + key, "expected a list of field names or a mapping to field schemas")
    for key in ("required_artifacts", "required_files", "artifacts", "files"):
        if key in contract:
            artifacts(audit, result, contract[key], clock + "/" + key)
    for key in ("result_schema", "schema", "result_json"):
        rule = contract.get(key)
        if isinstance(rule, list) and all(isinstance(item, str) for item in rule):
            for name in rule:
                required_field(audit, result, name, clock + "/" + key)
        elif isinstance(rule, dict) and any(k in rule for k in ("type", "properties", "required", "$ref")):
            check_schema(audit, result, rule, "result.json#", clock + "/" + key, rule)
        elif rule is not None:
            audit.readback("final_contract", {"at": clock + "/" + key, "manual": "Map the specified original result shape. Example literals are illustrative."})
    if any(key in contract for key in ("properties", "required", "type", "$ref")):
        check_schema(audit, result, contract, "result.json#", clock, contract)
    derived = {key: rule for key, rule in contract.items() if key not in CONTRACT_META
               and (isinstance(rule, str) and rule in TYPES
                    or isinstance(rule, dict) and any(key in rule for key in ("type", "properties", "required")))}
    if isinstance(contract.get("fields"), dict):
        derived.update(contract["fields"])
    if derived:
        shape = {"properties": derived, "required": list(derived)}
        check_schema(audit, result, shape, "result.json#", clock, shape)
    for key, rule in contract.items():
        if key not in CONTRACT_META and key not in derived:
            audit.readback("final_contract", {"at": child_pointer(clock, key), "manual": "Reconcile this case-specific requirement with result.json."})


def read_ref(audit, ref, source_root, at, check):
    try:
        if not isinstance(ref, dict):
            raise ValueError("reference must be an object")
        location = ref.get("at")
        if not isinstance(location, dict):
            raise ValueError("reference needs an at object")
        root = audit.output if ref.get("from") == "output" else source_root
        path = safe_path(root, ref.get("file"))
        if not path.is_file():
            raise ValueError("referenced source does not exist")
        kind = location.get("kind")
        if kind == "line":
            start = location.get("line")
            end = location.get("line_end", start)
            if type(start) is not int or type(end) is not int or start < 1 or end < start:
                raise ValueError("line must be a positive integer and line_end >= line")
            lines = path.read_text(encoding="utf-8-sig").splitlines(keepends=True)
            if end > len(lines):
                raise ValueError(f"line range ends at {end}, source has {len(lines)} lines")
            return "".join(lines[start - 1:end])
        if kind == "json_pointer":
            if location.get("line") is not None:
                line = location["line"]
                lines = path.read_text(encoding="utf-8-sig").splitlines()
                if type(line) is not int or not 1 <= line <= len(lines):
                    raise ValueError("JSON record line is out of bounds")
                from inventory_materials import loads_json
                doc = loads_json(lines[line - 1])
            else:
                doc = read_json(path)
            return get_pointer(doc, location.get("pointer"))
        if kind == "table":
            row = location.get("row")
            column = location.get("column")
            if type(row) is not int or row < 1 or not isinstance(column, (str, int)) or isinstance(column, bool):
                raise ValueError("table reference needs row >= 1 and a column name or index")
        elif kind == "native":
            page = location.get("page")
            if type(page) is not int or page < 1:
                raise ValueError("native reference needs a positive physical page number")
        elif kind == "figure_panel":
            if not location.get("figure") or not location.get("panel"):
                raise ValueError("figure reference needs figure and panel")
        else:
            raise ValueError(f"unknown source locator {kind!r}")
        return None
    except (KeyError, IndexError, OSError, ValueError) as exc:
        audit.error(check, at, str(exc))
        return None


def covers_candidate(ref, candidate, root):
    if not isinstance(ref, dict) or ref.get("from") == "output":
        return False
    at = ref.get("at")
    expected = candidate["at"]
    if not isinstance(at, dict) or at.get("kind") != expected["kind"]:
        return False
    try:
        if safe_path(root, ref.get("file")) != safe_path(root, candidate["file"]):
            return False
    except (OSError, ValueError):
        return False
    if at["kind"] == "json_pointer":
        return at.get("pointer") == expected["pointer"] and at.get("line") == expected.get("line")
    if at["kind"] == "table":
        return at.get("row") == expected["row"] and at.get("column") in (expected["column"], expected["column_index"])
    start = at.get("line")
    end = at.get("line_end", start)
    return (type(start) is int and type(end) is int and start <= expected["line"] <= end
            and ("column" not in at or at["column"] == expected["column"]))


def check_review(audit, input_root, review, extract_report):
    if not isinstance(review, dict):
        audit.error("task_artifacts", "review.json", "expected an object")
        return
    candidates = {row["id"]: row for row in extract_report.get("candidates", [])
                  if isinstance(row, dict) and isinstance(row.get("id"), str)}
    conflicts = {row["id"]: row for row in extract_report.get("conflicts", [])
                 if isinstance(row, dict) and isinstance(row.get("id"), str)}
    accounted = set()
    present = set()
    for key in CHECKS:
        records = review.get(key, [])
        if not isinstance(records, list):
            audit.error(key, f"review.json#/{key}", "expected a review array")
            continue
        if records:
            audit.done.add(key)
        for index, row in enumerate(records):
            loc = f"review.json#/{key}/{index}"
            if not isinstance(row, dict):
                audit.error(key, loc, "expected a review record")
                continue
            audit.readback(key, row)
            for group in ("sources", "outputs"):
                refs = row.get(group, [])
                if not isinstance(refs, list):
                    audit.error(key, f"{loc}/{group}", "expected an array of located references")
                    continue
                for number, ref in enumerate(refs):
                    read_ref(audit, ref, input_root, f"{loc}/{group}/{number}", key)
            if key == "six_elements":
                element = row.get("element")
                if not isinstance(element, str) or element not in ELEMENTS:
                    audit.error(key, loc + "/element", "unknown six-element category")
                else:
                    present.add(element)
                status = row.get("status")
                if status == "covered" and (not row.get("sources") or not row.get("outputs")):
                    audit.error(key, loc, "covered element requires both source and output anchors")
                if status in ("partial", "missing", "out_of_scope") and not row.get("reason"):
                    audit.error(key, loc + "/reason", "record the gap or why the element is out of scope")
                if status not in ("covered", "partial", "missing", "out_of_scope"):
                    audit.error(key, loc + "/status", "invalid coverage status")
            if key == "body_edit_scope" and "preserved" in row:
                pair = row["preserved"]
                if not isinstance(pair, list) or len(pair) != 2:
                    audit.error(key, loc + "/preserved", "expected original and revised line spans")
                else:
                    before, after = [read_ref(audit, ref, input_root, f"{loc}/preserved/{i}", key)
                                     for i, ref in enumerate(pair)]
                    if before is not None and after is not None and before != after:
                        audit.error(key, loc + "/preserved", "out-of-scope text differs")
            cid = row.get("candidate_id")
            if key in {"values_sources", "run_identity"} and cid is not None:
                candidate = candidates.get(cid) if isinstance(cid, str) else None
                if candidate is None:
                    audit.error(key, loc + "/candidate_id", "candidate absent from supplied extraction report")
                else:
                    for prop, actual in (("run", candidate["scope"].get("run")), ("value", candidate["value"]),
                                         ("unit", candidate["unit"]), ("phase", candidate["scope"].get("phase")),
                                         ("group", candidate["scope"].get("group")), ("version", candidate["scope"].get("version")),
                                         ("split", candidate["scope"].get("split"))):
                        if prop in row and row[prop] != actual:
                            audit.error(key, loc + "/" + prop, f"review value {row[prop]!r} differs from {cid} at {candidate['file']}: {actual!r}")
            dispute = row.get("conflict_id")
            if key == "edits_queries" and isinstance(dispute, str):
                if dispute not in conflicts:
                    audit.error(key, loc + "/conflict_id", "conflict absent from supplied extraction report")
                elif not row.get("sources") or not row.get("affected") or not row.get("question"):
                    audit.error(key, loc, "conflict needs source locators, affected text and an author question")
                else:
                    refs = row["sources"] if isinstance(row["sources"], list) else []
                    for candidate_id in conflicts[dispute]["candidates"]:
                        candidate = candidates.get(candidate_id)
                        if candidate is None:
                            audit.error(key, loc + "/conflict_id", f"conflict candidate {candidate_id} is missing")
                        elif not any(covers_candidate(ref, candidate, input_root) for ref in refs):
                            audit.error(key, loc + "/sources",
                                        f"missing source for {candidate_id}: {candidate['file']} at {candidate['at']}")
                    accounted.add(dispute)
    if "six_elements" in review:
        for element in sorted(ELEMENTS - present):
            audit.error("six_elements", "review.json#/six_elements", f"untracked element {element}")
    for conflict in sorted(set(conflicts) - accounted):
        audit.error("edits_queries", "review.json#/edits_queries", f"untracked extraction conflict {conflict}")


def load_document(audit, path, check):
    try:
        value = read_json(path)
        if not isinstance(value, dict):
            raise ValueError("expected a JSON object")
        return value
    except (OSError, ValueError, RecursionError) as exc:
        audit.error(check, path.name, str(exc))
        return None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", type=Path, default=Path("/input/case.json"))
    parser.add_argument("--output", type=Path, default=Path("/app/output"))
    parser.add_argument("--review", type=Path)
    parser.add_argument("--extract", type=Path)
    parser.add_argument("--out", default="-")
    args = parser.parse_args()
    audit = Audit(args.output.resolve())
    audit.readback("task_artifacts", {"at": "case.json#/output_contract", "task": "task.md or case task_file"})
    audit.done.update({"task_artifacts", "final_contract"})
    case = load_document(audit, args.case, "task_artifacts")
    result_path = audit.artifact("result.json", "result.json")
    result = load_document(audit, result_path, "final_contract") if result_path else None
    if case is not None and result is not None:
        try:
            check_contract(audit, case, result)
        except RecursionError:
            audit.error("final_contract", "case.json#/output_contract", "schema nesting exceeds supported depth")
    extracted = load_document(audit, args.extract, "values_sources") if args.extract else {}
    review = load_document(audit, args.review, "task_artifacts") if args.review else {}
    if review is not None and extracted is not None and (args.review or args.extract):
        check_review(audit, args.case.resolve().parent, review, extracted)
    report = audit.report()
    dump_json(report, args.out)
    return 0 if report["valid_machine_checks"] else 2


if __name__ == "__main__":
    sys.exit(main())
