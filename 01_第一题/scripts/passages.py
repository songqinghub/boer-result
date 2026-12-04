"""Match PDF quotations to physical lines and page-turn evidence."""
import argparse
import json
from pathlib import Path
import re
import unicodedata

from contract import read


def anchor(number, line):
    return {"page": number, "line": line["id"], "bbox": line["bbox"], "text": line["text"]}


def turns(pages):
    for a, b in zip(pages, pages[1:]):
        if b["page"] != a["page"] + 1 or not a["lines"] or not b["lines"]:
            continue
        end, start = a["lines"][-1], b["lines"][0]
        if not (end["role"] == start["role"] == "body" and end["bbox"][1] >= a["size"][1] * .60
                and start["bbox"][3] <= b["size"][1] * .35):
            continue
        tail, head = end["text"].rstrip(), start["text"].lstrip()
        if re.search(r"[^\W\d_][-‐\u00ad]$", tail) and re.match(r"[a-zà-öø-ÿ]", head):
            yield {"anchors": [anchor(a["page"], end), anchor(b["page"], start)],
                   "spellings": [tail[:-1] + head, tail + head],
                   "basis": "Lowercase continuation following a printed line-end hyphen; both spellings retained."}


def normalized(value):
    return " ".join(unicodedata.normalize("NFKC", value).replace("\u00ad", "-").split()).casefold()


def search(layout, phrase):
    needle = normalized(phrase)
    if not needle:
        raise ValueError("Use a non-empty passage")
    hits = []
    for page in layout["pages"]:
        for line in page["lines"]:
            if any(needle in normalized(s) for s in (line.get("display_text", line["text"]), line["text"])):
                hits.append({"anchors": [anchor(page["page"], line)], "form": "literal"})
    for pair in layout["structure"]["cross_page_words"]:
        left = pair["anchors"][0]["text"].rstrip()
        for form, value, prefix in zip(("rejoined", "hyphenated"), pair["spellings"], (left[:-1], left)):
            cut = len(normalized(prefix))
            if any(m.start() < cut < m.end() for m in re.finditer(re.escape(needle), normalized(value))):
                hits.append({"anchors": pair["anchors"], "form": form})
                break
    return hits


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("layout", type=Path)
    cli.add_argument("phrase")
    args = cli.parse_args()
    print(json.dumps(search(read(args.layout), args.phrase), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
