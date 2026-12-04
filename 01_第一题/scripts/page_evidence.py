"""Physical, printed and embedded page labels and continuation geometry."""
import re

FOLIO = re.compile(r"^(?:page\s+|p\.\s*)?([ivxlcdm]+|\d{1,5})(?:\s*(?:/|of)\s*\d+)?$", re.I)


def folio_for(page, embedded):
    candidates = []
    height = page["size"][1]
    for line in page["lines"] + page["marginalia"]:
        box = line["bbox"]
        if box[3] < .10 * height or box[1] > .88 * height:
            label = FOLIO.fullmatch(line["text"].strip())
            if label:
                candidates.append({"label": label[1], "line": line["id"], "bbox": box})
    visible = len({item["label"].casefold() for item in candidates}) == 1
    return {"physical": page["page"], "printed": candidates[0]["label"] if visible else None,
            "source": "visible folio" if visible else "ambiguous" if candidates else "unmarked",
            "evidence": candidates, "pdf_label": embedded}


def selected(row, columns):
    return [row[i] if i < len(row) else None for i in columns]


def inherited_compatible(series, table, cols, widths, numeric_pattern):
    if len(series["header"]) != len(cols) or not series["data"]:
        return False
    last = series["data"][-1]
    current = next((selected(row, cols) for row in table["row_cells"] if all(selected(row, cols))), [])
    previous = last["cells"]
    if len(previous) != len(current) or not all(previous) or not current:
        return False
    before, after = widths
    for i, (a, b) in enumerate(zip(previous, current)):
        coords = (0,) if i == len(cols)-1 else (0,2)
        if any(abs(a[k]/before-b[k]/after) > .029 for k in coords):
            return False
    def is_evidence(value):
        text = str(value or "").strip()
        return bool(re.search(r"\d", text) and numeric_pattern.fullmatch(text))

    observations = [record["values"] for record in series["data"] if record["page"] == last["page"]]
    numeric_columns = [i for i in range(len(cols)) if any(is_evidence(row[i]) for row in observations)]
    if not numeric_columns:
        return False
    for i in numeric_columns:
        values = [str(row[cols[i]] or "").strip() for row in table["rows"] if cols[i] < len(row)]
        if not any(is_evidence(value) for value in values):
            return False
        if any(value and not numeric_pattern.fullmatch(value) for value in values):
            return False
    return True
