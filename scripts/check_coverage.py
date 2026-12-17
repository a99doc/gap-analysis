"""Coverage checks: does the obligations register account for every line of the Regulations?

Reads source/MLRs_2017.json, register/MLRs_2017_obligations.json (run build_register.py first) and
obligations/labels.json; writes register/coverage.json; exits 1 if any check fails.

Check A (no obligation left out): every node that uses duty wording is the core of at least one
  register entry. Duty wording is found mechanically, not by judgment: "must", "shall", "is/are
  required to", "may not", "is/are prohibited" in a node's text, plus every node under such a node
  whose words continue its sentence (a list item under "The relevant person must—"). A flagged node
  that is not core needs a label in labels.json saying why.
Check A2 (no permission or exemption left out): the same for permission and exemption wording ("may",
  "need not", "need only", "is/are not required", "no longer required", "does/do not apply"), so that
  reliefs a policy may rely on (e.g. reg 33(2), reg 35(15)) are entries in their own right and are not
  only cited as supporting text.
Check B (no line left behind): every node with text is cited somewhere in the register (an entry's
  core or supporting text, or a glossary term), or has a label in labels.json saying why not.

Scope: by default, the nodes covered so far (the "scope" lists of the authored entry files); --all
for the whole of the body and the Schedules; or --scope ID [ID ...] for given nodes and everything
under them.
"""

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_register import Source  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "source" / "MLRs_2017.json"
REGISTER = ROOT / "register" / "MLRs_2017_obligations.json"
LABELS = ROOT / "obligations" / "labels.json"
OUT = ROOT / "register" / "coverage.json"

DUTY_RE = re.compile(r"\b(must|shall|(?:is|are) required to|may not|(?:is|are) prohibited)\b", re.I)
PERMISSION_RE = re.compile(
    r"\b(may|need not|need only|(?:is|are) not required|no longer required|(?:does|do) not apply)\b", re.I)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--all", action="store_true", help="check the whole Regulations")
    g.add_argument("--scope", nargs="+", metavar="ID", help="check these nodes and everything under them")
    args = ap.parse_args()

    src = Source(SOURCE)
    reg = json.loads(REGISTER.read_text())
    labels_in = json.loads(LABELS.read_text())
    vocab = labels_in["vocabulary"]
    errors: list[str] = []

    # ---- scope
    if args.all:
        roots = [n["id"] for n in src.doc["body"] + src.doc["schedules"]]
        scope_desc = ["whole Regulations (body and Schedules)"]
    else:
        roots = args.scope or reg["scope"]
        scope_desc = roots
    in_scope: set[str] = set()
    for r in roots:
        if r not in src.node:
            sys.exit(f"unknown scope node '{r}'")
        in_scope.update(src.subtree(r))
    order = sorted(in_scope, key=lambda i: src.order[i])
    text_nodes = [i for i in order if src.has_text(src.node[i])]
    omitted = [i for i in order if src.node[i].get("omitted")]

    # ---- duty / permission wording, carried down lists
    def wording(pattern: re.Pattern) -> set[str]:
        found: set[str] = set()
        for i in sorted(src.node, key=lambda i: src.order[i]):  # document order: parents first
            n = src.node[i]
            own = pattern.search(" ".join([n.get("text", ""), n.get("text_after", "")]))
            p = src.parent[i]
            inherited = p in found and src.has_text(src.node[p])
            if (own or inherited) and src.has_text(n):
                found.add(i)
        return found
    flagged = wording(DUTY_RE)
    permissive = wording(PERMISSION_RE)

    # ---- what the register cites
    core_of: dict[str, list[str]] = {}
    supp_of: dict[str, list[str]] = {}
    gloss_of: dict[str, list[str]] = {}
    for e in reg["entries"]:
        for x in e["core"]:
            core_of.setdefault(x["node"], []).append(e["id"])
        for x in e["supporting"]:
            supp_of.setdefault(x["node"], []).append(e["id"])
    for t in reg["glossary"]:
        for x in t["cites"]:
            gloss_of.setdefault(x["node"], []).append(t["key"])

    # ---- labels
    label_of: dict[str, dict] = {}
    for lab in labels_in["labels"]:
        if lab.get("label") not in vocab:
            errors.append(f"label {lab.get('nodes')}: '{lab.get('label')}' not in vocabulary")
        if not lab.get("reason"):
            errors.append(f"label {lab.get('nodes')}: no reason given")
        for c in lab.get("nodes", []):
            base = c[:-2] if c.endswith("/*") else c
            if base not in src.node:
                errors.append(f"label: unknown node '{base}'")
                continue
            for i in (src.subtree(base) if c.endswith("/*") else [base]):
                label_of[i] = {"label": lab["label"], "reason": lab["reason"]}

    # ---- per node
    nodes, gaps_a, gaps_a2, gaps_b, redundant = [], [], [], [], []
    for i in text_nodes:
        rec = {"id": i, "duty_wording": i in flagged, "permission_wording": i in permissive}
        if i in core_of:
            rec["core_of"] = core_of[i]
        if i in supp_of:
            rec["supporting_of"] = supp_of[i]
        if i in gloss_of:
            rec["glossary"] = gloss_of[i]
        cited = i in core_of or i in supp_of or i in gloss_of
        if i in label_of:
            rec["label"] = label_of[i]
        if i in flagged and i not in core_of and i not in label_of:
            gaps_a.append(i)
        if i in permissive and i not in core_of and i not in label_of:
            gaps_a2.append(i)
        if not cited and i not in label_of:
            gaps_b.append(i)
        if i in label_of and (i in core_of or (cited and i not in flagged and i not in permissive)):
            redundant.append(i)
        rec["status"] = ("core" if i in core_of else "supporting" if i in supp_of else
                         "glossary" if i in gloss_of else
                         f"labelled:{label_of[i]['label']}" if i in label_of else "GAP")
        if i in gaps_a or i in gaps_a2 or i in gaps_b:
            rec["status"] = "GAP"
        nodes.append(rec)

    def count(s):
        return sum(1 for r in nodes if r["status"] == s)
    summary = {
        "text_nodes": len(text_nodes),
        "omitted_nodes": len(omitted),
        "core": count("core"),
        "supporting_only": count("supporting"),
        "glossary_only": count("glossary"),
        "labelled": sum(1 for r in nodes if r["status"].startswith("labelled")),
        "gaps": count("GAP"),
        "duty_wording_nodes": sum(1 for r in nodes if r["duty_wording"]),
        "check_A_failures": len(gaps_a),
        "permission_wording_nodes": sum(1 for r in nodes if r["permission_wording"]),
        "check_A2_failures": len(gaps_a2),
        "check_B_failures": len(gaps_b),
    }
    OUT.write_text(json.dumps({
        "scope": scope_desc, "summary": summary,
        "check_A_failures": gaps_a, "check_A2_failures": gaps_a2, "check_B_failures": gaps_b,
        "redundant_labels": redundant, "errors": errors, "nodes": nodes,
    }, ensure_ascii=False, indent=1) + "\n")

    print(f"scope: {', '.join(scope_desc)}")
    print(f"text nodes: {summary['text_nodes']} (plus {summary['omitted_nodes']} omitted/repealed)")
    print(f"  core of an entry: {summary['core']}, supporting only: {summary['supporting_only']}, "
          f"glossary only: {summary['glossary_only']}, labelled: {summary['labelled']}, GAPS: {summary['gaps']}")
    print(f"check A, duty wording is core: {summary['duty_wording_nodes'] - len(gaps_a)}/"
          f"{summary['duty_wording_nodes']} {'PASS' if not gaps_a else 'FAIL'}")
    for i in gaps_a:
        print(f"    {i}: {src.node[i].get('text', '')[:100]}")
    print(f"check A2, permission wording is core: {summary['permission_wording_nodes'] - len(gaps_a2)}/"
          f"{summary['permission_wording_nodes']} {'PASS' if not gaps_a2 else 'FAIL'}")
    for i in gaps_a2:
        print(f"    {i}: {src.node[i].get('text', '')[:100]}")
    print(f"check B, every line used: {len(text_nodes) - len(gaps_b)}/{len(text_nodes)} "
          f"{'PASS' if not gaps_b else 'FAIL'}")
    for i in gaps_b:
        print(f"    {i}: {src.node[i].get('text', '')[:100]}")
    for i in redundant:
        print(f"  note: '{i}' is labelled but also cited")
    for m in errors:
        print(f"  error: {m}")
    print(f"wrote {OUT.relative_to(ROOT)}")
    sys.exit(1 if gaps_a or gaps_a2 or gaps_b or errors else 0)


if __name__ == "__main__":
    main()
