"""Perform the default structural comparison against the original case contract."""
import json
from pathlib import Path

from basic_query import Queries
from caseio import STATUS_KEYS, TYPES, TYPE_ALIASES, all_strings, known_status, same_json, validate_schema
from common import Invalid, nonempty, read_json, valid_id, write_json
from graph import require
import round_files


def field_map(contract):
    if isinstance(contract, dict):
        raw = contract.get("properties", contract.get("fields", contract))
    else:
        raw = contract
    if isinstance(raw, dict):
        require(bool(raw), "output contract has no fields")
        require(all(nonempty(field) for field in raw), "output contract contains an unnamed field")
        return raw
    if isinstance(raw, list):
        require(bool(raw), "output contract has no fields")
        fields = {}
        for row in raw:
            if isinstance(row, str):
                key, specification = row, None
            elif isinstance(row, dict):
                key, specification = next((row[name] for name in ("name", "field", "key")
                                           if nonempty(row.get(name))), None), row
            else:
                key, specification = None, None
            require(nonempty(key), "output contract contains an unnamed field")
            require(key not in fields, f"duplicate contract field {key}")
            fields[key] = specification
        return fields
    raise Invalid("output_contract must specify original fields")


def types_in(specification):
    if isinstance(specification, dict):
        specification = specification.get("type")
    if isinstance(specification, str):
        specification = specification.split("|")
    if isinstance(specification, list):
        return [TYPE_ALIASES.get(name.strip().lower(), name.strip().lower())
                for name in specification if nonempty(name)]
    return []


def run(args):
    case, result, graph, queries, validation = (read_json(getattr(args, key)) for key in
                                               ("case", "result", "graph", "queries", "validation"))
    require(all(isinstance(item, dict) for item in (case, result, graph, queries, validation)),
            "case, result, graph, queries and validation must all be JSON objects")
    original_id = case.get("case_id")
    report = {"valid": False, "case_id": original_id, "checked_original_fields": [], "checked_typed_fields": {},
              "executed_queries": 0, "errors": [], "warnings": []}
    errors, warnings = report["errors"], report["warnings"]
    try:
        fields = field_map(case.get("output_contract"))
    except Invalid as error:
        errors.append(str(error))
        fields = {}
    report["checked_original_fields"] = sorted(fields)
    contract = case.get("output_contract")
    required = contract.get("required") if isinstance(contract, dict) else None
    if not isinstance(required, list):
        required = [field for field, spec in fields.items() if not isinstance(spec, dict) or spec.get("required") is not False]
    schema_warnings = set()
    for field in required:
        if field not in result:
            errors.append(f"result is missing original contract field {field}")
    for field, specification in fields.items():
        types = types_in(specification)
        if types:
            report["checked_typed_fields"][field] = types[0] if len(types) == 1 else types
        if field not in result:
            continue
        if types:
            if any(kind not in TYPES for kind in types):
                warnings.append(f"{field}: review the descriptive type {types!r}")
            elif not any(TYPES[kind](result[field]) for kind in types):
                errors.append(f"{field}: expected {' or '.join(types)}")
        if isinstance(specification, dict):
            schema = dict(specification)
            if types:
                schema["type"] = types
            validate_schema(result[field], schema, f"/{field}", errors, schema_warnings, {})
    warnings.extend(sorted(schema_warnings))
    if not nonempty(original_id):
        errors.append("case requires case_id")
    for name, value in (("result", result), ("graph", graph), ("queries", queries)):
        if value.get("case_id") != original_id:
            errors.append(f"{name} case_id differs from the original")
    if validation.get("valid") is not True:
        errors.append("candidate build validation did not pass")
    if validation.get("fingerprint_manifest") == round_files.MANIFEST:
        problems = round_files.verify(Path(args.validation).resolve().parent,
                                      ("graph.json", "graph.md", "graph.graphml", "query-results.json", "query-results.md"),
                                      {"graph.json": args.graph, "query-results.json": args.queries,
                                       "validation.json": args.validation})
        errors.extend(problems)
        report["diagnostics"] = [{"stage": "check-result", "file": problem.split(": ", 1)[0],
                                  "reason": problem, "next_step": "Use the file from the same build or rebuild."}
                                 for problem in problems]
    states = [known_status(result[key], {}) for key in STATUS_KEYS if key in result]
    graph_state = known_status(graph.get("status"), {})
    if not graph_state or not states or any(state != graph_state for state in states):
        errors.append("result status must agree with the verified graph status")
    if graph.get("uncertainties") and not any(key in result for key in ("uncertainty", "uncertainties", "issues", "limitations")):
        errors.append("result omits recorded uncertainty")
    if graph.get("changes") and not any(key in result for key in ("changes", "change_records", "revision")):
        errors.append("result omits recorded changes")
    if not graph.get("conflicts"):
        warnings.append("No conflict is recorded in the candidate; confirm the underlying articles")
    entries = queries.get("queries")
    if not isinstance(entries, list) or len(entries) < 3:
        errors.append("At least three actual query result records are required")
    else:
        report["executed_queries"] = sum(isinstance(row, dict) and row.get("executed") is True for row in entries)
        visible = set(all_strings(result))
        attachment_visible = "query-results.json" in visible
        seen = set()
        for row in entries:
            if not isinstance(row, dict) or not valid_id(row.get("id")):
                errors.append("a query result lacks a stable ID")
                continue
            key = row["id"]
            if key in seen:
                errors.append(f"duplicate query result ID: {key}")
            seen.add(key)
            if row.get("executed") is not True:
                errors.append(f"query {key} was not executed")
            if key not in visible and not attachment_visible:
                errors.append(f"query ID {key} is absent from the delivered result")
        specs = validation.get("query_specs")
        if not isinstance(specs, list) or validation.get("case_id") != original_id or validation.get("status") != graph.get("status"):
            errors.append("validation report does not describe this case and graph")
        else:
            engine = Queries(graph)
            if not same_json(entries, [engine.run(spec) for spec in specs]):
                errors.append("query-results.json differs from independent execution on this graph")
        if validation.get("executed_queries") != report["executed_queries"]:
            errors.append("validation execution count does not match query-results.json")
    report["valid"] = not errors
    output = Path(args.output).resolve()
    write_json(output, report)
    print(json.dumps({"valid": report["valid"], "report": str(output), "errors": len(errors)}, ensure_ascii=True))
    return 0 if report["valid"] else 2
