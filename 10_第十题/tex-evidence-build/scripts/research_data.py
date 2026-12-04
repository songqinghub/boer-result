"""Audit bibliography keys and preserve source-backed relationships in structured exports."""
import argparse
from collections import Counter, defaultdict, deque
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from citations import entries, keys
from tex_source import CITES, clean, commands, dump, load


KEYS = re.compile(r"@([\w:.+\-]+)", re.UNICODE)
IRI = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*:[^\s<>\"{}|^\\\x00-\x1f]+")
LANGUAGE = re.compile(r"[A-Za-z]+(?:-[A-Za-z0-9]+)*")
NP = "http://www.nanopub.org/nschema#"
PROV = "http://www.w3.org/ns/prov#"
DCT = "http://purl.org/dc/terms/"
RDF = "http://www.w3.org/1999/02/22-rdf-syntax-ns#"
XSD = "http://www.w3.org/2001/XMLSchema#"


def citation_report(payload):
    text, records = payload["text"], payload["records"]
    if not isinstance(text, str) or not isinstance(records, list):
        raise ValueError("text and a records array are required")
    text = clean(text)
    actual = {key for item in commands(text,CITES) for key in keys(item)}
    for cluster in re.findall(r"(?<!\\)\[[^\n\[\]]*@[^]\n]*\]", text):
        actual.update(KEYS.findall(cluster))
    ids = [row.get("key",row.get("id")) for row in records]
    if not all(isinstance(key, str) and key for key in ids):
        raise ValueError("every bibliography record requires key")
    counts = Counter(ids)
    missing = sorted(actual-counts.keys()-{"*"})
    duplicate = sorted(key for key in counts if counts[key]>1)
    return {"status":"review" if missing or duplicate else "checked",
            "cited_keys":sorted(actual-{"*"}),"missing_keys":missing,"duplicate_keys":duplicate,
            "uncited_keys":[] if "*" in actual else sorted(counts.keys()-actual),
            "scope":"Literal key audit. Read the source to check scientific support and the final PDF for styling."}


def nonempty(value, label):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(label+" must be a nonempty string")
    return value


def indexed(records, label):
    if not isinstance(records, list):
        raise ValueError(label+" must be an array")
    result = {}
    for record in records:
        key = nonempty(record["id"],label+" id")
        if key in result:
            raise ValueError(f"duplicate {label} id: {key}")
        result[key] = record
    return result


def check_edges(edges, nodes):
    for key, edge in edges.items():
        for field in ("source","target"):
            endpoint = nonempty(edge[field],field)
            if endpoint not in nodes:
                raise ValueError(f"edge {key} references unknown {field}: {endpoint}")
        nonempty(edge["relation"],"relation")
        if not isinstance(edge.get("evidence"), list) or not edge["evidence"] or not all(edge["evidence"]):
            raise ValueError(f"edge {key} needs a nonempty evidence array")


def graph(graph_value):
    nodes, edges = (indexed(graph_value[key],key) for key in ("nodes","edges"))
    if not nodes:
        raise ValueError("graph needs at least one node")
    check_edges(edges,nodes)
    return nodes,edges


def paths(graph_value, source, target=None, hops=3, limit=100):
    nodes, edges = graph(graph_value)
    if source not in nodes or target is not None and target not in nodes:
        raise ValueError("subject and target must identify supplied nodes")
    if not 1 <= hops <= 6 or not 1 <= limit <= 1000:
        raise ValueError("max-hops must be 1..6 and max-paths 1..1000")
    from_node = defaultdict(list)
    for edge in edges.values():
        from_node[edge["source"]].append(edge)
    queue = deque([([source],[])])
    output, checked = [], 0
    while queue and checked < 20000:
        chain, links = queue.popleft()
        if links and (target is None or chain[-1]==target):
            if len(output)==limit:
                break
            evidence = {}
            for edge in links:
                for item in edge["evidence"]:
                    evidence.setdefault(json.dumps(item,sort_keys=True,ensure_ascii=False), item)
            output.append({"node_ids":chain,"edges":links,"evidence":list(evidence.values())})
        if len(links)==hops or target is not None and chain[-1]==target:
            continue
        for edge in from_node[chain[-1]]:
            if checked >= 20000:
                break
            checked += 1
            if edge["target"] not in chain:
                queue.append((chain+[edge["target"]],links+[edge]))
    else:
        truncated = bool(queue or checked>=20000)
        return path_report(output,truncated,hops)
    return path_report(output,True,hops)


def path_report(output, truncated, hops):
    return {"status":"found" if output else "not_found","paths":output,"max_hops":hops,
            "truncated":truncated,
            "scope":"Paths show supplied directed edges with their original evidence and conditions."}


def merge(base, addition):
    nodes, edges = graph(base)
    more_nodes, more_edges = (indexed(addition[key],key) for key in ("nodes","edges"))
    check_edges(more_edges,nodes.keys()|more_nodes.keys())
    conflicts = []
    for kind, existing, incoming in (("nodes",nodes,more_nodes),("edges",edges,more_edges)):
        for name, incoming_record in incoming.items():
            if name in existing and existing[name] != incoming_record:
                conflicts.append({"collection":kind,"id":name,"retained":existing[name],
                                  "incoming":incoming_record})
            else:
                existing[name] = incoming_record
    return {"status":"review" if conflicts else "checked","conflicts":conflicts,
            "graph":{"nodes":list(nodes.values()),"edges":list(edges.values())}}


def iri(value):
    if not isinstance(value,str) or not IRI.fullmatch(value) or chr(96) in value:
        raise ValueError("expected a valid absolute IRI or URN")
    return "<"+value+">"


def literal(value, language=None, datatype=None):
    if not isinstance(value,(str,bool,int,float)) or language is not None and datatype is not None:
        raise ValueError("literal needs a scalar and at most one language or datatype")
    raw = str(value).lower() if isinstance(value,bool) else str(value)
    text = json.dumps(raw,ensure_ascii=False)
    if language is not None:
        if not isinstance(language,str) or not LANGUAGE.fullmatch(language):
            raise ValueError("invalid language tag")
        return text+"@"+language
    return text+"^^"+iri(datatype) if datatype is not None else text


def statement(subject, predicate, obj):
    return f"  {iri(subject)} {iri(predicate)} {obj} ."


def dataset(record, created):
    obj = record["object"]
    if not isinstance(obj,dict) or ("value" in obj)==("iri" in obj):
        raise ValueError("object must use exactly one of iri or value")
    if "iri" in obj and set(obj)!={"iri"}:
        raise ValueError("IRI object cannot take language or datatype")
    obj_token = (iri(obj["iri"]) if "iri" in obj
                 else literal(obj["value"],obj.get("language"),obj.get("datatype")))
    evidence = record.get("evidence")
    if not isinstance(evidence,list) or not evidence:
        raise ValueError("an assertion requires an evidence array")
    fingerprint = sha256(json.dumps(record,sort_keys=True,ensure_ascii=False,allow_nan=False).encode()).hexdigest()
    root = "urn:tex-evidence:assertion:"+fingerprint
    head, assertion, provenance, pubinfo = [root+":"+part for part in ("head","assertion","provenance","publication")]
    groups = {
        head: [statement(root,RDF+"type",iri(NP+"Nanopublication")),
               statement(root,NP+"hasAssertion",iri(assertion)),
               statement(root,NP+"hasProvenance",iri(provenance)),
               statement(root,NP+"hasPublicationInfo",iri(pubinfo))],
        assertion: [statement(record["subject"],record["predicate"],obj_token)],
        provenance: [],
        pubinfo: [statement(root,DCT+"created",literal(created,datatype=XSD+"dateTime")),
                  statement(root,DCT+"identifier",literal(record["id"]))],
    }
    if record.get("conditions"):
        condition = record["conditions"]
        groups[assertion].append(statement(assertion,DCT+"description",literal(
            condition if isinstance(condition,str) else json.dumps(condition,ensure_ascii=False,sort_keys=True))))
    for index, supporting in enumerate(evidence,1):
        occurrence=root+f":source:{index}"
        quote = nonempty(supporting["quote"],"quote")
        locator = nonempty(supporting["locator"],"locator")
        groups[provenance].extend([
            statement(assertion,PROV+"wasDerivedFrom",iri(occurrence)),
            statement(occurrence,PROV+"wasQuotedFrom",iri(supporting["source"])),
            statement(occurrence,RDF+"value",literal(quote)),
            statement(occurrence,DCT+"description",literal(locator)),
        ])
    trig="\n\n".join(iri(name)+" {\n"+"\n".join(lines)+"\n}" for name,lines in groups.items())+"\n"
    return fingerprint,root,trig


def export_dataset(payload, output):
    assertions = indexed(payload["assertions"],"assertions")
    if not assertions:
        raise ValueError("provide at least one assertion")
    created = datetime.now(timezone.utc).isoformat(timespec="seconds")
    exports = [(key,*dataset(row,created)) for key,row in assertions.items()]
    try:
        from rdflib import Dataset
    except ImportError:
        Dataset = None
    if Dataset:
        for _,_,_,trig in exports:
            Dataset().parse(data=trig,format="trig")
    directory=output.parent/(output.stem+"-graphs")
    directory.mkdir(parents=True,exist_ok=True)
    records=[]
    with TemporaryDirectory(dir=directory) as temp:
        for name,fingerprint,ident,trig in exports:
            filename=fingerprint+".trig"
            tmp=Path(temp)/filename
            tmp.write_text(trig,encoding="utf-8")
            dest=directory/filename
            tmp.replace(dest)
            records.append({"id":name,"iri":ident,"file":dest.relative_to(output.parent).as_posix(),
                            "sha256":sha256(dest.read_bytes()).hexdigest()})
    return {"status":"checked" if Dataset else "review","syntax":"parsed" if Dataset else "parser_unavailable",
            "created_at":created,"assertions":records,
            "scope":"Local RDF dataset. Verify the supplied quotations and their support on the original source."}


def cli():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode",choices=("bibliography","citations","paths","merge","nanopub"))
    parser.add_argument("--input",required=True,type=Path)
    parser.add_argument("--out",required=True,type=Path)
    parser.add_argument("--subject")
    parser.add_argument("--target")
    parser.add_argument("--max-hops",type=int,default=3)
    parser.add_argument("--max-paths",type=int,default=100)
    args=parser.parse_args()
    try:
        if args.input.resolve()==args.out.resolve():
            raise ValueError("a separate output is required")
        if args.mode=="bibliography":
            records=list(entries(args.input))
            result={"status":"checked" if records else "review","records":records,
                    "unresolved":[{"key":r["key"],"fields":r["unresolved"]} for r in records if r["unresolved"]]}
        else:
            payload=load(args.input)
            if args.mode=="citations":
                result=citation_report(payload)
            elif args.mode=="paths":
                result=paths(payload,args.subject,args.target,args.max_hops,args.max_paths)
            elif args.mode=="merge":
                result=merge(payload["base"],payload["addition"])
            else:
                result=export_dataset(payload,args.out)
        dump(result,args.out)
        return 2 if result["status"]=="review" else 0
    except (OSError,ValueError,TypeError,KeyError,RuntimeError) as error:
        dump({"status":"failed","error":str(error)},None if args.out.resolve()==args.input.resolve() else args.out)
        return 1


if __name__=="__main__":
    raise SystemExit(cli())
