"""Build and query a knowledge graph from one or more evidence ledgers."""
import argparse
from collections import defaultdict, deque
import csv
from io import StringIO
from pathlib import Path
import sys
from xml.etree import ElementTree as ET

from common import atomic, encode, load, save, stable


def normalized(label):
    return " ".join(label.casefold().split())


def build(ledgers):
    nodes, edges, sources = {}, {}, {}
    for ledger in ledgers:
        by_file = {}
        for source in ledger["sources"]:
            source_id = stable("S-", [source["file"], source["sha256"]])
            by_file[source["file"]] = source_id
            sources.setdefault(source_id, dict(source, id=source_id))
        for claim in ledger["findings"]:
            ends = []
            for slot in ("subject", "object"):
                label = claim[slot]
                kind = claim.get(slot+"_type", "quantity" if slot == "object" and
                                 claim["relation"] == "measured_value" else "entity")
                entity_id = stable("N-", [normalized(kind), normalized(label)])
                node = nodes.setdefault(entity_id, {"id": entity_id, "label": label, "type": kind, "sources": []})
                ends.append(node)
            relation = claim.get("original_relation", "other") if claim["relation"] == "other" else claim["relation"]
            subject, obj = (node["id"] for node in ends)
            edge_id = stable("R-", [subject, relation, obj, claim["qualifiers"],
                                    claim["interpretation"], claim.get("assertion_type")])
            edge = edges.setdefault(edge_id, {"id": edge_id, "subject": subject, "object": obj,
                                               "relation": relation, "qualifiers": claim["qualifiers"],
                                               "interpretation": claim["interpretation"],
                                               "assertion_type": claim.get("assertion_type"), "claims": [],
                                               "sources": [], "evidence": []})
            edge["claims"].append({"case_id": ledger["case_id"], "id": claim["id"],
                                    "statement": claim["statement"],
                                    "status": claim.get("validation_status", "verified")})
            for witness in claim["evidence"]:
                sid = by_file[witness["file"]]
                item = dict(witness, source=sid)
                if item not in edge["evidence"]:
                    edge["evidence"].append(item)
                for record in [*ends, edge]:
                    if sid not in record["sources"]:
                        record["sources"].append(sid)
    return {"nodes": list(nodes.values()), "edges": list(edges.values()), "sources": list(sources.values())}


def table(rows, fields):
    stream = StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=fields, lineterminator="\n")
    writer.writeheader()
    for row in rows:
        writer.writerow({k: encode(row[k], compact=True) if isinstance(row[k], (dict, list)) else row[k]
                         for k in fields})
    return stream.getvalue()


def graphml(graph):
    root = ET.Element("graphml", xmlns="http://graphml.graphdrawing.org/xmlns")
    ET.SubElement(root, "key", {"id": "payload", "for": "all", "attr.name": "payload", "attr.type": "string"})
    network = ET.SubElement(root, "graph", {"id": "claims", "edgedefault": "directed"})
    ET.SubElement(network, "data", key="payload").text = encode(graph["sources"], compact=True)
    for node in graph["nodes"]:
        element = ET.SubElement(network, "node", id=node["id"])
        ET.SubElement(element, "data", key="payload").text = encode(node, compact=True)
    for edge in graph["edges"]:
        element = ET.SubElement(network, "edge", id=edge["id"], source=edge["subject"], target=edge["object"])
        ET.SubElement(element, "data", key="payload").text = encode(edge, compact=True)
    return ET.tostring(root, encoding="unicode", xml_declaration=True) + "\n"


def deliver(graph, out):
    labels = {node["id"]: node["label"] for node in graph["nodes"]}
    report = ["# Knowledge graph", "",
              f'{len(labels)} nodes, {len(graph["edges"])} edges, {len(graph["sources"])} physical sources.', ""]
    for edge in graph["edges"]:
        report.append(f'- **{labels[edge["subject"]]}** → {edge["relation"]} → **{labels[edge["object"]]}**')
        for witness in edge["evidence"]:
            excerpt = witness.get("exact", witness.get("observed", "")).replace("\n", " ")
            report.append(f'  - {witness["file"]} / {witness["locator"]} — {excerpt}')
    save(out / "graph.json", graph)
    atomic(out / "nodes.csv", table(graph["nodes"], ["id", "label", "type", "sources"]))
    atomic(out / "edges.csv", table(graph["edges"], ["id", "subject", "object", "relation",
                                                   "qualifiers", "interpretation", "assertion_type", "claims",
                                                   "sources", "evidence"]))
    atomic(out / "graph.graphml", graphml(graph))
    atomic(out / "report.md", "\n".join(report) + "\n")
    return {key: len(value) for key, value in graph.items()}


def query(graph, args):
    nodes = {node["id"]: node for node in graph["nodes"]}
    edges = graph["edges"]
    if args.relation:
        edges = [edge for edge in edges if normalized(edge["relation"]) == normalized(args.relation)]
    if args.evidence:
        term = normalized(args.evidence)
        edges = [edge for edge in edges if any(term in normalized(
            witness.get("exact", witness.get("observed", ""))) for witness in edge["evidence"])]
    allowed = {item for item, node in nodes.items()
               if not args.type or normalized(node["type"]) == normalized(args.type)}
    if args.shared:
        allowed &= {item for item, node in nodes.items() if len(node["sources"]) > 1}

    def resolve(text):
        hits = [node["id"] for node in nodes.values()
                if text == node["id"] or normalized(text) == normalized(node["label"])]
        if len(hits) != 1:
            raise ValueError(f"Entity {text!r} has {len(hits)} matches. Use a node ID from graph.json.")
        return hits[0]

    adjacency = defaultdict(list)
    for edge in edges:
        adjacency[edge["subject"]].append((edge["object"], edge))
        if not args.directed:
            adjacency[edge["object"]].append((edge["subject"], edge))
    if args.path:
        start, end = map(resolve, args.path)
        queue, seen = deque([(start, [])]), {start}
        while queue:
            here, path = queue.popleft()
            if here == end:
                return {"found": True, "nodes": [nodes[start]]+[nodes[node] for node, _ in path],
                        "edges": [edge for _, edge in path]}
            for other, edge in adjacency[here]:
                if other not in seen and (other == end or other in allowed):
                    queue.append((other, path+[(other, edge)]))
                    seen.add(other)
        return {"found": False, "nodes": [], "edges": []}
    if args.neighbors:
        here = resolve(args.neighbors)
        neighbors = [(other, edge) for other, edge in adjacency[here] if other in allowed]
        return {"entity": nodes[here], "nodes": [nodes[x] for x in dict.fromkeys(y for y, _ in neighbors)],
                "edges": list({edge["id"]: edge for _, edge in neighbors}.values())}
    if args.type or args.shared:
        edges = [edge for edge in edges if edge["subject"] in allowed or edge["object"] in allowed]
    if args.relation or args.evidence:
        allowed &= {edge[slot] for edge in edges for slot in ("subject", "object")}
    return {"nodes": [value for key, value in nodes.items() if key in allowed], "edges": edges}


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    cli = commands.add_parser("build")
    cli.add_argument("--ledger", type=Path, action="append", required=True)
    cli.add_argument("--out", type=Path, required=True)
    cli = commands.add_parser("query")
    cli.add_argument("--graph", type=Path, required=True)
    mode = cli.add_mutually_exclusive_group()
    mode.add_argument("--neighbors")
    mode.add_argument("--path", nargs=2)
    cli.add_argument("--directed", action="store_true")
    cli.add_argument("--shared", action="store_true", help="require an entity witnessed by multiple physical files")
    cli.add_argument("--type")
    cli.add_argument("--relation")
    cli.add_argument("--evidence")
    args = parser.parse_args()
    try:
        result = deliver(build([load(p) for p in args.ledger]), args.out) if args.action == "build" else query(
            load(args.graph), args)
    except (KeyError, TypeError, ValueError, OSError) as exc:
        print(encode({"error": str(exc)}), file=sys.stderr)
        return 2
    print(encode(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
