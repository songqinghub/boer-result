"""The portable, case-independent paragraph index."""
import json
from pathlib import Path

from common import Invalid, digest, nonempty, decode_json, within, write_json
from intake import doi_value

SOURCE_KEYS = ("source_id", "paper_id", "document_id")
PARAGRAPH_KEYS = ("paragraph_id", "paragraphId", "paragraphID", "jats_paragraph_id", "jats_id", "pid")
TEXT_KEYS = ("text", "paragraph_text", "raw_text", "content", "body", "paragraph", "markdown")
PARAGRAPH_GROUPS = {"paragraphs", "items", "segments", "children", "body"}
DOI_GROUPS = {"paragraphs", "sections", "items", "children"}


def first_identifier(record, keys):
    for key in keys:
        value = record.get(key)
        if nonempty(value):
            return value.strip()
        if type(value) is int:
            return str(value)
    return None


def first_text(record):
    return next((record[key] for key in TEXT_KEYS if nonempty(record.get(key))), None)


def paragraphs(value, source, origin, parent=None):
    if isinstance(value, list):
        for child in value:
            yield from paragraphs(child, source, origin, parent)
    elif isinstance(value, dict):
        here = first_identifier(value, SOURCE_KEYS)
        if here is None and DOI_GROUPS & value.keys():
            here = first_identifier(value, ("doi",))
        here = here or source
        text = first_text(value)
        paragraph_id = first_identifier(value, PARAGRAPH_KEYS)
        if paragraph_id is None and text and parent in PARAGRAPH_GROUPS:
            paragraph_id = first_identifier(value, ("id",))
        if paragraph_id is not None and text:
            yield {"source_id": here, "paragraph_id": paragraph_id, "text": text, "origin_file": origin}
        for key, child in value.items():
            if isinstance(child, (dict, list)):
                yield from paragraphs(child, here, origin, key)


def material_files(root):
    def first_match(name):
        return next(iter(sorted(path for path in root.rglob(name) if path.is_file())), None)

    independent = [(role, first_match(f"{role}-material.json")) for role in ("primary", "secondary")]
    picked = [(role, path) for role, path in independent if path]
    if picked:
        return picked
    aggregate = first_match("material.json")
    return [("material", aggregate)] if aggregate else []


def run(input_dir, output):
    root = Path(input_dir).resolve()
    selected = material_files(root)
    materials, rows, seen, failed, warnings, errors = [], [], {}, [], [], []
    dois, article_texts, article_ids, blocked = {}, {}, {}, set()
    selected_roles = {role for role, _ in selected}
    for role in ("primary", "secondary"):
        if role not in selected_roles:
            failed.append({"role": role, "category": "missing_material", "file": f"{role}-material.json"})
    for role, path in selected:
        origin = path.relative_to(root).as_posix()
        try:
            raw = within(root, origin).read_bytes()
            document = decode_json(raw)
        except (OSError, ValueError) as error:
            failure = {"file": origin, "role": role, "category": "parse_failure", "error": str(error)}
            materials.append(failure)
            failed.append(failure)
            warnings.append(f"{path.name}: cannot read this original")
            continue
        meta = document if isinstance(document, dict) else {}
        doi = doi_value(meta.get("doi")) if role != "material" else None
        if role == "material" and isinstance(document, dict):
            document = {key: value for key, value in document.items() if key not in (*SOURCE_KEYS, "doi")}
        indexed = list(paragraphs(document, None if role == "material" else role, origin))
        indexed = [row for row in indexed if row["source_id"]]
        material = {"file": origin, "role": role, "sha256": digest(raw), "paragraph_count": len(indexed)}
        if role != "material":
            material.update({key: meta[key] for key in ("doi", "title", "authors") if key in meta})
        materials.append(material)
        if not indexed:
            failed.append({"file": origin, "role": role, "category": "zero_paragraphs"})
            continue
        if role != "material":
            corpus = tuple(sorted({" ".join(row["text"].split()) for row in indexed}))
            ids = {row["source_id"] for row in indexed}
            duplicate = ((dois.get(doi) if doi else None) or article_texts.get(corpus)
                         or next((article_ids[id_] for id_ in sorted(ids) if id_ in article_ids), None))
            if duplicate:
                failed.append({"file": origin, "role": role, "category": "duplicate_article",
                               "existing_file": duplicate})
                # Check conflicts even if the same article appears in two wrappers.
                indexed = [row for row in indexed if (row["source_id"], row["paragraph_id"]) in seen]
            else:
                article_ids.update(dict.fromkeys(ids, origin))
                article_texts[corpus] = origin
                if doi:
                    dois[doi] = origin
        for paragraph in indexed:
            key = paragraph["source_id"], paragraph["paragraph_id"]
            folded = " ".join(paragraph["text"].split())
            if key not in seen:
                seen[key] = folded
                rows.append(paragraph)
            elif seen[key] != folded:
                blocked.add(key)
                errors.append(f"{key[0]}/{key[1]} in {origin}: conflicting text for an existing paragraph")
    conflicts = [row for row in rows if (row["source_id"], row["paragraph_id"]) in blocked]
    rows = [row for row in rows if (row["source_id"], row["paragraph_id"]) not in blocked]
    source_ids = sorted({item["source_id"] for item in rows})
    if len(selected) == 1:
        warnings.append("Only one material file was selected; two independent originals are expected")
    if len(source_ids) < 2:
        warnings.append("Fewer than two article identities have usable text")
    if not rows:
        errors.append("No usable paragraphs were found in the selected materials")
    index = {"schema_version": "1.0", "paragraphs": rows, "materials": materials, "source_ids": source_ids,
             "paragraph_count": len(rows), "expected_independent_sources": 2,
             "layout": "aggregate_only" if selected_roles == {"material"} else "independent" if selected else "missing",
             "incomplete": bool(len(selected) < 2 or failed or len(source_ids) < 2 or not rows),
             "failed_materials": failed, "warnings": warnings, "errors": errors}
    index["diagnostics"] = [{**item, "stage": "index",
                             "next_step": "Locate the corresponding original and rerun index."} for item in failed]
    index["diagnostics"].extend(
        {"stage": "index", "file": row["origin_file"], "source_id": row["source_id"],
         "paragraph_id": row["paragraph_id"], "reason": "conflicting text for the same paragraph",
         "next_step": "Compare this paragraph in the original and reconcile the duplicate locator."}
        for row in conflicts)
    output = Path(output).resolve()
    write_json(output, index)
    print(json.dumps({"index": str(output), "paragraph_count": len(rows), "source_ids": source_ids,
                      "incomplete": index["incomplete"], "warnings": len(warnings), "errors": len(errors)},
                     ensure_ascii=True))
    return 2 if errors else 0
