"""Write a synthetic two-page field notebook and its case contract."""
import argparse
import json
from pathlib import Path

import pymupdf


def build(dest):
    dest.mkdir(parents=True, exist_ok=False)
    with pymupdf.open() as doc:
        first = doc.new_page(width=540, height=720)
        first.insert_text((40, 28), "Harbor instrument notebook", fontsize=9)
        for x, rows in ((42, ("Left notes begin here.", "Left notes end here.")),
                        (300, ("Right notes begin here.", "Right notes end here."))):
            for y, line in zip((100, 116), rows):
                first.insert_text((x, y), line, fontsize=11)
        first.insert_text((42, 175), "2. Check", fontsize=16)
        for x, rows in ((42, ("A fresh register starts.", "Compare the two records.")),
                        (300, ("Record the probe number.", "Inspect the calibra-"))):
            for y, line in zip((540, 565), rows):
                first.insert_text((x, y), line, fontsize=11)
        first.insert_text((260, 690), "17", fontsize=10)
        second = doc.new_page(width=540, height=720)
        second.insert_text((40, 28), "Harbor instrument notebook", fontsize=9)
        second.insert_text((42, 80), "tion before shutdown.", fontsize=11)
        second.insert_text((260, 690), "18", fontsize=10)
        doc.set_page_labels([{"startpage": 0, "prefix": "Sheet-", "style": "D", "firstpagenum": 3}])
        doc.set_toc([[1, "Check", 1]])
        doc.save(dest / "sample.pdf")
    contract = {"type": "object", "additionalProperties": False, "required": ["case_id", "text"],
                "properties": {"case_id": {"const": "sample-harbor"}, "text": {"type": "string", "minLength": 1}}}
    (dest / "case.json").write_text(json.dumps({"case_id": "sample-harbor", "output_contract": contract}) + "\n",
                                   encoding="utf-8")
    (dest / "task.md").write_text("Extract the original text and inspect the page turn in calibration.\n",
                                  encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    try:
        build(args.destination)
    except (OSError, ValueError) as error:
        parser.exit(1, f"{error}\n")
