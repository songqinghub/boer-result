"""Record source intake, explicit editorial stages and checked deliverables."""

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys

from check_result import inspect
from common import decode, json_bytes, nonempty, publish, read_json, require, within
from prepare import inventory
from revise import apply_plan, report


STAGES = ("intake", "terms", "draft", "sentence-review", "full-review", "delivery")


def checkpoint(work, stage, coverage, reason, state):
    path = work / "progress.json"
    events = read_json(path) if path.exists() else []
    event = {"at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
             "stage": stage, "state": state, "coverage": coverage, "reason": reason}
    publish(work, {path.name: json_bytes(events + [event])})


def intake(args):
    root, work = args.input, args.work
    errors = []
    opened = {}
    names = ["case.json", "task.md", args.source, *args.material]
    for name in dict.fromkeys(names):
        try:
            path = within(root, name)
            if path.suffix.lower() in {".md", ".txt", ".tex", ".json", ".csv", ".tsv"}:
                data = path.read_bytes()
                decode(data)
                if name == "case.json":
                    read_json(path)
            opened[name] = path
        except UnicodeDecodeError as error:
            prefix = data[:error.start]
            line = prefix.replace(b"\r\n", b"\n").replace(b"\r", b"\n").count(b"\n") + 1
            errors.append({"file": name, "kind": "encoding", "line": line,
                           "bytes": [error.start, error.end], "reason": error.reason})
        except (ValueError, OSError) as error:
            errors.append({"file": name, "kind": "missing" if isinstance(error, FileNotFoundError)
                           else "input-error", "reason": str(error)})
    publish(work, {"intake.json": json_bytes({"opened": list(opened), "issues": errors})})
    if args.source in opened:
        source = opened[args.source]
        if source.suffix.lower() in {".md", ".txt", ".tex"}:
            publish(work, {"inventory.json": json_bytes(inventory(source, args.source))})
    checkpoint(work, "intake", list(opened), errors, "partial" if errors else "finished")
    return 2 if errors else 0


def run_plan(args):
    plan = read_json(args.plan)
    polished, changes, audit = apply_plan(args.source, plan)
    require((args.work / ("draft" + args.source.suffix)).resolve() != args.source.resolve(),
            "Draft path collides with original")
    publish(args.work, {"draft" + args.source.suffix: polished, "edits.json": json_bytes(changes),
                        "audit.json": json_bytes(audit), "review.md": report(changes, audit)})
    checkpoint(args.work, "draft", [row["location"]["locator"] for row in changes], "",
               "finished")
    return 0


def verify(args):
    case, result = read_json(args.input / "case.json"), read_json(args.output / "result.json")
    findings = inspect(case, result, args.output)
    publish(args.work, {"deliverable-check.json": json_bytes(findings)})
    checked = findings["status"] == "checked"
    checkpoint(args.work, "delivery", ["result.json", *[path for _, path in findings["files"]]],
               findings["errors"] + findings["manual_review"], "finished" if checked else "partial")
    return 0 if checked else 2


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", type=Path, default=Path("/app/work"))
    commands = parser.add_subparsers(dest="command", required=True)
    p = commands.add_parser("intake")
    p.add_argument("--input", type=Path, default=Path("/input"))
    p.add_argument("--source", required=True, help="Original relative path")
    p.add_argument("--material", action="append", default=[], help="Glossary, evidence or other original")
    p = commands.add_parser("apply")
    p.add_argument("source", type=Path)
    p.add_argument("plan", type=Path)
    p = commands.add_parser("verify")
    p.add_argument("--input", type=Path, default=Path("/input"))
    p.add_argument("--output", type=Path, default=Path("/app/output"))
    p = commands.add_parser("record")
    p.add_argument("stage", choices=STAGES)
    p.add_argument("coverage")
    p.add_argument("--reason", default="")
    p.add_argument("--state", choices=("started", "finished", "partial", "unable"), default="finished")
    args = parser.parse_args()
    if args.command == "record":
        require(nonempty(args.coverage), "Give the actual completed or affected location")
        checkpoint(args.work, args.stage, args.coverage, args.reason, args.state)
        return 0
    return {"intake": intake, "apply": run_plan, "verify": verify}[args.command](args)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, TypeError, KeyError) as error:
        print(json.dumps({"kind": "tool-failure", "reason": str(error)}, ensure_ascii=False),
              file=sys.stderr)
        sys.exit(2)
