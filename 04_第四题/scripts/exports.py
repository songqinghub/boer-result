"""Build RDF datasets and serialize optional claims and evidence outputs."""
import csv
from io import StringIO
import json
import re
from urllib.parse import quote

from common import encode, sha, stable

BASE = "urn:nanopub-evidence:"
RDF = "http://www.w3.org/1999/02/22-rdf-syntax-ns#"
XSD = "http://www.w3.org/2001/XMLSchema#"
NP = "http://www.nanopub.org/nschema#"
PROV = "http://www.w3.org/ns/prov#"
OA = "http://www.w3.org/ns/oa#"


def iri(value):
    return "<" + value + ">"


def literal(value):
    text = value if isinstance(value, str) else encode(value, compact=True)
    return json.dumps(text, ensure_ascii=False).replace("\x7f", r"\u007F")


def quads(ledger, base=BASE):
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9+.-]*:[^\s<>\x00-\x20\x7f\"{}|^\\`]+", base):
        raise ValueError("RDF base must be an absolute IRI")
    if not base.endswith(("/", "#", ":")):
        base += "/"
    rows = set()
    sources = {source["file"]: source for source in ledger["sources"]}
    for claim in ledger["findings"]:
        pub = base + claim["id"]
        graphs = {key: pub + ":" + key for key in ("head", "assertion", "provenance", "pubinfo")}

        def relation(graph, subject, predicate, target):
            rows.add((iri(subject), iri(predicate), iri(target), iri(graphs[graph])))

        def fact(graph, subject, predicate, value, datatype=None):
            target = literal(value)
            if datatype:
                target += "^^" + iri(datatype)
            rows.add((iri(subject), iri(predicate), target, iri(graphs[graph])))

        relation("head", pub, RDF + "type", NP + "Nanopublication")
        for kind, link in (("assertion", "hasAssertion"), ("provenance", "hasProvenance"),
                           ("pubinfo", "hasPublicationInfo")):
            relation("head", pub, NP + link, graphs[kind])
        assertion = pub + ":statement"
        if claim["relation"] == "other" and claim.get("original_relation"):
            name = claim["original_relation"]
        else:
            name = claim["relation"]
        predicate = base + "relation:" + quote(name, safe="")
        relation("assertion", assertion, RDF + "type", RDF + "Statement")
        subject = base + stable("entity-", claim["subject"])
        relation("assertion", assertion, RDF + "subject", subject)
        fact("assertion", subject, "http://www.w3.org/2000/01/rdf-schema#label", claim["subject"])
        relation("assertion", assertion, RDF + "predicate", predicate)
        for field in ("object", "statement", "interpretation", "confidence", "basis", "qualifiers"):
            pred = RDF + "object" if field == "object" else base + field
            fact("assertion", assertion, pred, claim[field])
        for field in ("assertion_type", "split_group", "original_relation", "confidence_evidence"):
            if field in claim:
                fact("assertion", assertion, base + field, claim[field])
        for field in ("measurement", "derivation"):
            if field in claim:
                value = claim[field]
                node = assertion + ":" + field
                relation("assertion", assertion, base + field, node)
                fact("assertion", node, base + "value", value["value"], XSD + "decimal")
                fact("assertion", node, base + "unit", value["unit"])
                fact("provenance", node, base + "calculationInputs", value)
        if "table_selection" in claim:
            fact("provenance", graphs["assertion"], base + "tableSelection", claim["table_selection"])
        if "quantity_checks" in claim:
            fact("provenance", graphs["assertion"], base + "quantityChecks", claim["quantity_checks"])
        for witness in claim["evidence"]:
            source = sources[witness["file"]]
            source_iri = base + "source:" + quote(source["file"], safe="") + ":" + source["sha256"]
            anchor = base + witness["id"]
            link = pub + ":" + stable("link-", witness)
            relation("provenance", graphs["assertion"], PROV + "wasDerivedFrom", source_iri)
            relation("provenance", graphs["assertion"], base + "evidenceUse", link)
            relation("provenance", link, base + "anchor", anchor)
            relation("provenance", anchor, PROV + "wasDerivedFrom", source_iri)
            for key in ("role", "purpose", "evidence_type"):
                if key in witness:
                    fact("provenance", link, base + key, witness[key])
            for key in ("file", "sha256", "title", "year", "version", "authors", "identifier", "source_type","license"):
                if source.get(key) is not None:
                    fact("provenance", source_iri, base + key, source[key])
            for key in ("locator", "view", "extractor_version", "region", "panel", "precision", "observed", "method",
                        "bbox", "block_id", "physical_page", "selection","printed_label","section","row_id",
                        "paragraph_id","sentence","table_id","ocr","draft_quote","headers","notes"):
                if witness.get(key) is not None:
                    fact("provenance", anchor, base + key, witness[key])
            if "exact" in witness:
                selector = anchor + ":quote"
                relation("provenance", anchor, OA + "hasSelector", selector)
                relation("provenance", selector, RDF + "type", OA + "TextQuoteSelector")
                for key in ("exact", "prefix", "suffix"):
                    fact("provenance", selector, OA + key, witness[key])
                position = anchor + ":position"
                relation("provenance", anchor, OA + "hasSelector", position)
                relation("provenance", position, RDF + "type", OA + "TextPositionSelector")
                for key in ("start", "end"):
                    fact("provenance", position, OA + key, str(witness[key]), XSD + "nonNegativeInteger")
        generator = base + "generator:1.3"
        relation("pubinfo", pub, PROV + "wasGeneratedBy", generator)
        fact("pubinfo", pub, base + "publicationStatus", "local_unsigned_unpublished")
        fact("pubinfo", generator, base + "version", "1.3")
        fact("pubinfo", pub, base + "contentSha256", sha(encode(claim, compact=True).encode("utf-8")))
        if "validation_status" in claim:
            fact("pubinfo", pub, base + "validationStatus", claim["validation_status"])
    return sorted(rows)


def jsonld(rows):
    graphs = {}
    decoder = json.JSONDecoder()
    for subject, predicate, obj, graph in rows:
        node = graphs.setdefault(graph[1:-1], {}).setdefault(subject[1:-1], {"@id": subject[1:-1]})
        if obj.startswith("<"):
            value = {"@id": obj[1:-1]}
        else:
            literal_value, end = decoder.raw_decode(obj)
            value = {"@value": literal_value}
            if obj[end:].startswith("^^<"):
                value["@type"] = obj[end+3:-1]
        node.setdefault(predicate[1:-1], []).append(value)
    return encode([{"@id": graph, "@graph": list(nodes.values())} for graph, nodes in graphs.items()]) + "\n"


def rdf_text(ledger, fmt, base=BASE):
    rows = quads(ledger, base)
    nquads = "".join(" ".join(row) + " .\n" for row in rows)
    if fmt == "nq":
        text = nquads
    elif fmt == "trig":
        graphs = {}
        for subject, predicate, obj, graph in rows:
            graphs.setdefault(graph, []).append(f"  {subject} {predicate} {obj} .\n")
        text = "".join(graph + " {\n" + "".join(triples) + "}\n" for graph, triples in sorted(graphs.items()))
    elif fmt == "jsonld":
        text = jsonld(rows)
    else:
        raise ValueError(f"Unsupported RDF format: {fmt}")
    try:
        from rdflib import Dataset
    except ImportError:
        return text, "standard_library_serialization"
    reference = Dataset()
    if rows:
        reference.parse(data=nquads, format="nquads")
    expected = {(s, p, o, g) for s, p, o, g in reference.quads((None, None, None, None))}
    verified = Dataset()
    if text.strip():
        verified.parse(data=text, format={"nq": "nquads", "trig": "trig", "jsonld": "json-ld"}[fmt])
    actual = {(s, p, o, g) for s, p, o, g in verified.quads((None, None, None, None))}
    if expected != actual or len(expected) != len(rows):
        raise ValueError("RDF round-trip lost or changed quads")
    return text, "rdflib_roundtrip"


def claims_text(ledger, fmt):
    findings = ledger["findings"]
    if fmt == "jsonl":
        return "".join(encode(row, compact=True) + "\n" for row in findings)
    if fmt != "csv":
        raise ValueError(f"Unsupported claim export: {fmt}")
    fields = ["id", "subject", "relation", "object", "statement", "basis", "confidence", "interpretation",
              "qualifiers", "evidence", "measurement", "derivation", "table_selection", "original_relation",
              "quantity_checks", "validation_status", "confidence_evidence", "split_group", "assertion_type",
              "subject_type", "object_type", "local_ids"]
    stream = StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=fields, lineterminator="\n")
    writer.writeheader()
    for record in findings:
        writer.writerow({k: (encode(v, compact=True) if isinstance(v, (list, dict)) else v)
                         for k, v in record.items()})
    return stream.getvalue()
