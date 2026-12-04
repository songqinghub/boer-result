"""Exercise editable, bibliographic and evidence exports on a small synthetic workflow."""
import argparse
import json
from pathlib import Path
import subprocess
import sys


SCRIPTS = Path(__file__).resolve().parents[1]/"scripts"


def write(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--render-office", choices=("libreoffice","word"))
    args = parser.parse_args()
    root = args.directory.resolve()
    if Path(__file__).resolve().parents[1] in root.parents:
        parser.error("use a directory outside the Skill")
    root.mkdir(parents=True)
    materials, work, out = (root/name for name in ("materials","work","out"))
    for directory in (materials,work,out):
        directory.mkdir()
    records = []

    def run(script, *params, may_review=False):
        command = [sys.executable,"-B",str(SCRIPTS/script),*map(str,params)]
        process = subprocess.run(command,capture_output=True,encoding="utf-8",errors="replace",timeout=110)
        step={"command":command,"exit":process.returncode,"stdout":process.stdout,"stderr":process.stderr}
        records.append(step)
        write(work/"commands.json",records)
        if process.returncode not in ((0,2) if may_review else (0,)):
            raise RuntimeError(f"{script} exited {process.returncode}. See {work/'commands.json'}")

    quote = "The indoor sensor used three valid cycles."
    (materials/"bench.md").write_text(quote+"\n\nThe outdoor setting was not tested.\n",encoding="utf-8")
    run("manuscript.py","extract",materials/"bench.md","--report",work/"source.json")
    source = json.loads((work/"source.json").read_text(encoding="utf-8"))
    bundle = [{"source_id":source["source_id"],"source_sha256":source["sha256"],
               "segment_id":source["segments"][0]["segment_id"],"quote":quote}]
    write(work/"quotes.json",bundle)
    run("manuscript.py","check-evidence",work/"source.json",work/"quotes.json","--sources",materials,
        "--report",work/"quotes.checked.json")
    write(work/"document.json",{"title":"Indoor sensor note",
                                "blocks":[{"heading":"Recorded scope"},
                                          {"table":[["Condition","Valid cycles"],["Indoor","3"]]},
                                          {"before":"The indoor sensor used two valid cycles.","after":quote}]})
    run("artifact_io.py","docx","--input",work/"document.json","--out",out/"sensor.docx",
        "--report",work/"word.json")
    run("artifact_io.py","extract","--input",out/"sensor.docx","--out",work/"readback.json",may_review=True)
    write(work/"table.json",{"columns":["condition","cycles"],"rows":[{"condition":"indoor","cycles":3}]})
    run("artifact_io.py","csv","--input",work/"table.json","--out",out/"records.csv")
    if args.render_office:
        run("artifact_io.py","render","--input",out/"sensor.docx","--out",work/"office-preview",
            "--renderer",args.render_office,"--report",work/"render.json",may_review=True)

    (materials/"references.bib").write_text(
        "@misc{indoor2026, title={Synthetic Sensor Protocol}, year={2026}}\n",encoding="utf-8")
    run("research_data.py","bibliography","--input",materials/"references.bib","--out",work/"bib.json")
    bib = json.loads((work/"bib.json").read_text(encoding="utf-8"))
    write(work/"citations.json",{"text":r"See \textcite{indoor2026}.","records":bib["records"]})
    run("research_data.py","citations","--input",work/"citations.json","--out",work/"citations.checked.json")

    reference = {"source":"urn:example:bench","quote":quote,"locator":"bench.md:1"}
    write(work/"graph.json",{"nodes":[{"id":"indoor"},{"id":"sensor"}],
                            "edges":[{"id":"e1","source":"indoor","target":"sensor","relation":"includes",
                                      "evidence":[reference],"conditions":["indoor"]}]})
    run("research_data.py","paths","--input",work/"graph.json","--subject","indoor",
        "--target","sensor","--out",work/"paths.json")
    write(work/"assertion.json",{"assertions":[{"id":"recorded-cycles","subject":"urn:example:sensor",
                                              "predicate":"urn:example:indoor-cycles","object":{"value":3,
                                              "datatype":"http://www.w3.org/2001/XMLSchema#integer"},
                                              "conditions":"indoor","evidence":[reference]}]})
    run("research_data.py","nanopub","--input",work/"assertion.json","--out",out/"trig-index.json",may_review=True)
    summary={"status":"review" if any(row["exit"]==2 for row in records) else "checked",
             "input_kind":"synthetic example","commands":str(work/"commands.json"),
             "artifacts":[p.relative_to(root).as_posix() for p in sorted(out.rglob("*")) if p.is_file()]}
    write(root/"demo.json",summary)
    print(json.dumps(summary,ensure_ascii=False))
    return 0 if summary["status"]=="checked" else 2


if __name__=="__main__":
    raise SystemExit(main())
