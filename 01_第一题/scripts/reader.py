"""Small HTML building blocks for source-grounded reading reports."""
from base64 import b64encode
from html import escape
from pathlib import PurePosixPath
from urllib.parse import quote
import re


def text(value):
    return escape(str(value), quote=True)


def paragraph(value):
    return f"<p>{text(value)}</p>"


def heading(value, level=2):
    if type(level) is not int or not 1 <= level <= 6:
        raise ValueError("heading level must be an integer from 1 to 6")
    return f"<h{level}>{text(value)}</h{level}>"


def details(label, body):
    return f"<details><summary>{text(label)}</summary>{body}</details>"


def table(headers, rows):
    headers = tuple(headers)
    head = "".join(f'<th scope="col">{text(label)}</th>' for label in headers)
    body = []
    for row in rows:
        cells = tuple(row)
        if len(cells) != len(headers):
            raise ValueError("every table row needs one cell per header")
        body.append("<tr>" + "".join(f"<td>{text(v) if v is not None else ''}</td>" for v in cells) + "</tr>")
    return f"<table><thead><tr>{head}</tr></thead><tbody>{''.join(body)}</tbody></table>"


def columns(left, right):
    return f'<div class="columns"><div>{left}</div><div>{right}</div></div>'


def paragraphs(value):
    parts = re.split(r"\n\s*\n", value.strip())
    return "".join(paragraph(part) for part in parts if part)


def image(data, mime, alt):
    if mime not in {"image/png", "image/jpeg", "image/webp", "image/gif"} or not data:
        raise ValueError("provide bytes for a supported raster image")
    source = b64encode(data).decode("ascii")
    return f'<img src="data:{mime};base64,{source}" alt="{text(alt)}">'


def local_link(path, label, fragment=None):
    if not path or "\\" in path or ":" in path or PurePosixPath(path).is_absolute():
        raise ValueError("local link needs a relative file path")
    if any(part in {"", ".", ".."} for part in path.split("/")):
        raise ValueError("local link must stay within the report directory")
    address = quote(path, safe="/")
    if fragment:
        address += "#" + quote(fragment, safe="")
    return f'<a href="{text(address)}">{text(label)}</a>'


def document(title, body):
    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f"<title>{text(title)}</title><style>"
        "body{max-width:70rem;margin:2rem auto;padding:0 1rem;font:1rem/1.5 system-ui}"
        "img{max-width:100%}table{border-collapse:collapse}th,td{border:1px solid #777;padding:.4rem}"
        ".columns{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:1rem}"
        "@media(max-width:42rem){.columns{grid-template-columns:1fr}}</style>"
        f"</head><body>{body}</body></html>\n"
    )
