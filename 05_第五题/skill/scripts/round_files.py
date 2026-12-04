"""Bind one build's artifacts and report to their exact bytes."""
from pathlib import Path

from common import digest, file_digest, read_json, write_json
from graph import require

MANIFEST = "artifact-fingerprints.json"


def document(paths):
    return {"algorithm": "sha256", "files": {name: file_digest(Path(path)) for name, path in paths.items()}}


def seal(folder, files):
    paths = {name: folder / name for name in sorted(set(files) | {"validation.json"})}
    write_json(folder / MANIFEST, document(paths))


def verify(folder, files, overrides):
    expected = read_json(folder / MANIFEST)
    names = set(files) | {"validation.json"}
    require(expected.get("algorithm") == "sha256" and expected.get("files", {}).keys() == names,
            f"{MANIFEST}: file list does not agree with validation.json")
    problems = []
    for name, checksum in expected["files"].items():
        path = Path(overrides.get(name, folder / name))
        if not path.is_file():
            problems.append(f"{name}: expected file is missing at {path}")
            continue
        actual = file_digest(path)
        if checksum != actual:
            problems.append(f"{name}: SHA-256 mismatch at {path} (expected {checksum}, observed {actual})")
    return problems


def receipt(files):
    return {name: digest(files[name]) for name in ("graph.json", "query-results.json", "validation.json")}
