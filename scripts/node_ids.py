"""Give every node of source/MLRs_2017.json a unique, stable "id".

The id is what the obligations register and the coverage checks key on.

  * A node with a unique citation takes the citation as its id: "reg 28(2)(a)", "Sch 6 para 7",
    "reg 3(1) “auditor”".
  * A citation that occurs more than once gets "#2", "#3", ... on its later occurrences. Only
    reg 54(1A) does this: the text inserted in 2020 (F362) and the substituted text in force for
    specified purposes from 25.2.2026 (F361) are both printed, so reg 54(1A) is "reg 54(1A)" and
    "reg 54(1A)#2" (and likewise its sub-paragraphs).
  * A node without a citation (text quoted into another enactment, cross-headings, Parts and
    Chapters) takes its parent's id plus a segment: its label or number if it has one, otherwise
    its type and position, e.g. "reg 82(2)(a)/quoted1/4/a", "Sch 6B/crossheading2".
    Parts and Chapters are "Part 3" and "Part 3 Ch 1"; a Part of a Schedule is "Sch 7 Pt 1".

Run as a script to (re)assign ids in source/MLRs_2017.json in place; structure_mlrs.py also calls
assign_ids() before it writes the file.
"""

import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "source" / "MLRs_2017.json"


def _with_id_first(node: dict, node_id: str) -> None:
    items = [(k, v) for k, v in node.items() if k != "id"]
    node.clear()
    node["id"] = node_id
    node.update(items)


def assign_ids(doc: dict) -> None:
    seen: Counter = Counter()
    used: set[str] = set()

    def visit(node: dict, parent_id: str, position: Counter) -> None:
        t = node.get("type")
        if t == "part":
            node_id = f"{parent_id} Pt {node['number']}" if parent_id else f"Part {node['number']}"
        elif t == "chapter":
            node_id = f"{parent_id} Ch {node['number']}"
        elif node.get("citation"):
            c = node["citation"]
            seen[c] += 1
            node_id = c if seen[c] == 1 else f"{c}#{seen[c]}"
        else:
            seg = node.get("label") or node.get("number")
            if not seg:
                position[t] += 1
                seg = f"{t}{position[t]}"
            node_id = f"{parent_id}/{seg}" if parent_id else seg
        n = 2
        base = node_id
        while node_id in used:  # never expected; keeps ids unique whatever the input
            node_id = f"{base}#{n}"
            n += 1
        used.add(node_id)
        _with_id_first(node, node_id)
        child_pos: Counter = Counter()
        for c in node.get("children", []):
            visit(c, node_id, child_pos)

    top: Counter = Counter()
    for n in doc["body"]:
        visit(n, "", top)
    top = Counter()
    for n in doc["schedules"]:
        visit(n, "", top)


def iter_nodes(doc: dict):
    """Yield (node, ancestors) for every node in the body and schedules, in document order."""
    def walk(node, ancestors):
        yield node, ancestors
        for c in node.get("children", []):
            yield from walk(c, ancestors + (node,))
    for n in doc["body"] + doc["schedules"]:
        yield from walk(n, ())


def main() -> None:
    doc = json.loads(SOURCE.read_text())
    assign_ids(doc)
    ids = [n["id"] for n, _ in iter_nodes(doc)]
    dups = [i for i, k in Counter(ids).items() if k > 1]
    if dups:
        sys.exit(f"duplicate ids: {dups[:10]}")
    SOURCE.write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n")
    print(f"ids assigned: {len(ids)} nodes", file=sys.stderr)


if __name__ == "__main__":
    main()
