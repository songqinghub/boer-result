"""Represent scalar observations with their own row and source coordinates."""
import csv
import json

from contract import escaped

IDENTIFIERS = {"id", "paper_id", "study_id", "document_id", "source_id", "run_id", "sample_id",
               "title", "section", "year", "doi", "name", "group", "sample", "condition", "study", "dataset"}


def scalar(value):
    return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)


def json_records(data, source, append, prefix=""):
    def walk(value, path, context):
        if isinstance(value, list):
            for position, member in enumerate(value):
                yield from walk(member, f"{path}/{position}", context)
        elif isinstance(value, dict):
            fields, children = [], []
            for key, item in value.items():
                field_path = f"{path}/{escaped(key)}"
                if isinstance(item, (dict, list)):
                    children.append((field_path, item))
                else:
                    anchor = append(source, field_path, scalar(item))
                    fields.append({"field": key, "id": anchor})
            if fields:
                yield {"source": source, "location": path or "/", "fields": fields,
                       "parents": list(context.values())}
            inherited = {**context, **{f["field"]: f for f in fields if f["field"].casefold() in IDENTIFIERS}}
            for child_path, child in children:
                yield from walk(child, child_path, inherited)
        else:
            append(source, path or "/", scalar(value))

    yield from walk(data, prefix, {})


def delimited_records(path, source, append):
    delimiter = "\t" if path.suffix.lower() == ".tsv" else ","
    with path.open(encoding="utf-8-sig", newline="") as stream:
        records = csv.reader(stream, delimiter=delimiter, strict=True)
        prior_line = 0
        header = []
        for number, values in enumerate(records, 1):
            first_line = prior_line + 1
            prior_line = records.line_num
            if not values:
                continue
            identity = f"R{number}"
            cells = [{"field": label, "column": column,
                      "id": append(source, f"{identity}:C{column}", label)}
                     for column, label in enumerate(values, 1)]
            if not header:
                header = cells
                continue
            for cell in cells:
                index = cell["column"] - 1
                reference = header[index] if index < len(header) else {}
                cell["field"] = reference.get("field") or f'#{cell["column"]}'
                if reference:
                    cell["header"] = reference["id"]
            yield {"source": source, "location": identity, "lines": [first_line, prior_line], "fields": cells}


def lookup(index, source, criteria, selected, limit=12):
    if limit < 1:
        raise ValueError("limit must be positive")
    if not any(entry["path"] == source for entry in index["files"]):
        raise ValueError(f"source is absent from this index: {source}")
    anchors = {anchor["id"]: anchor for anchor in index["sources"]}

    def named(field, name):
        return field["field"] == name or (
            "column" in field and name == f'#{field["column"]}')

    def evidence(field):
        anchor = anchors[field["id"]]
        item = {"field": field["field"], "id": anchor["id"], "location": anchor["location"], "quote": anchor["text"]}
        if "header" in field:
            head = anchors[field["header"]]
            item["header"] = {"id": head["id"], "location": head["location"], "quote": head["text"]}
        return item

    matches = []
    total = 0
    for row in index["records"]:
        if row["source"] != source:
            continue
        fields = row["fields"]
        local_names = {cell["field"] for cell in fields}
        context = [cell for cell in row.get("parents", []) if cell["field"] not in local_names]
        pool = fields + context
        conditions = [[f for f in pool if named(f, name) and anchors[f["id"]]["text"] == expected]
                      for name, expected in criteria]
        if any(not found for found in conditions):
            continue
        chosen = [f for f in fields if not selected or any(named(f, name) for name in selected)]
        if not chosen:
            continue
        total += 1
        if len(matches) < limit:
            keys = dict.fromkeys(f["id"] for group in conditions for f in group)
            matched = {f["id"]: f for f in pool}
            hit = {"location": row["location"], "matched_fields": [evidence(matched[key]) for key in keys],
                   "values": [evidence(f) for f in chosen]}
            if "lines" in row:
                hit["lines"] = row["lines"]
            matches.append(hit)
    return {"case_id": index["case_id"], "source": source, "total": total, "matches": matches}
