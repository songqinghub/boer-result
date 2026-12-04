"""Report locally available research and build tools without invoking or installing them."""
import argparse
from importlib.metadata import PackageNotFoundError, version
from importlib.util import find_spec
from pathlib import Path
import shutil
import sys

from tex_source import dump


GROUPS = {
    "tex": ("pdflatex", "xelatex", "lualatex"),
    "bibliography": ("bibtex", "biber"),
    "native-recipe": ("latexmk","perl"),
    "index": ("makeindex", "makeglossaries"),
    "pdf": ("pdfinfo","pdftotext"),
    "render-pdf": ("pdftoppm",),
    "ocr": ("tesseract",),
    "office-render": ("soffice","libreoffice"),
}
MODULES = {"pymupdf":"PyMuPDF","pdfplumber":"pdfplumber","pypdfium2":"pypdfium2",
           "pypdf":"pypdf","rdflib":"rdflib","jsonschema":"jsonschema"}


def installed(import_name, distribution):
    available = find_spec(import_name) is not None
    try:
        release = version(distribution) if available else None
    except PackageNotFoundError:
        release = None
    return {"available":available,"version":release}


def probe(required):
    executables={name:shutil.which(name) for names in GROUPS.values() for name in names}
    packages={name:installed(name,distribution) for name,distribution in MODULES.items()}
    flags={label:any(executables[name] for name in names) for label,names in GROUPS.items()}
    flags["native-recipe"]=bool(executables["latexmk"])
    flags["pdf-geometry"]=any(packages[m]["available"] for m in ("pymupdf","pdfplumber"))
    flags["pdf"]=flags["pdf-geometry"] or packages["pypdf"]["available"] or all(executables[x] for x in GROUPS["pdf"])
    flags["render-pdf"]=flags["render-pdf"] or any(packages[m]["available"] for m in ("pymupdf","pypdfium2"))
    flags["rdf"]=packages["rdflib"]["available"]
    unavailable=[name for name in required if not flags[name]]
    status="review" if unavailable or sys.version_info<(3,11) else "checked"
    return {"status":status,"python":sys.version.split()[0],"minimum_python":"3.11",
            "programs":executables,"packages":packages,"capabilities":flags,"unavailable_required":unavailable,
            "scope":"Discovery only. Actual commands, language packs, recipe dependencies and output need runtime verification."}


def cli():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--require",action="append",default=[],
                        choices=(*GROUPS,"pdf-geometry","rdf"))
    parser.add_argument("--report",type=Path)
    args=parser.parse_args()
    report=probe(args.require)
    dump(report,args.report)
    return 0 if report["status"]=="checked" else 2


if __name__=="__main__":
    raise SystemExit(cli())
