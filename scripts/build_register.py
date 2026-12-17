"""Build the MLRs obligations register from the authored files in obligations/.

Inputs
  source/MLRs_2017.json        the Regulations; every node has a unique "id" (see node_ids.py)
  obligations/entries/*.json   authored entries: {"scope": [node ids covered], "entries": [...]}
  obligations/glossary.json    defined terms
  obligations/topics.json      topic taxonomy
Output
  register/MLRs_2017_obligations.json

An authored entry cites source nodes by id, never by copying text; this script copies the text in, so
every excerpt in the register is verbatim. A cite "X/*" means node X and everything under it. An
excerpt is the node's own words: "text", plus "text_after" (the words that close a sentence after a
list), but not its children's text.

Authored entry fields
  id            "OB-<reg>-<para>-<sub>", e.g. OB-33-3A-e; a ".1"/".2" suffix splits one provision
  title         short label
  topic         topic key from topics.json; subtopic: one of that topic's subtopic keys (if it has any)
  duty_holder   who the obligation binds, e.g. "relevant person"
  kind          obligation | prohibition | permission | guidance
  statement     the obligation in plain English, readable on its own: cross-references resolved,
                statutory standards ("reasonable measures", "adequate measures") kept
  core          cites of the text that creates the obligation, including lead-in words
                ("The relevant person must—") of any list item cited
  supporting    {role: [cites]} for text that qualifies the obligation without being part of it;
                roles: exception | condition | scope | interpretation | timing
  defined_terms glossary keys of the defined terms the obligation uses; the build attaches each
                term's cites as supporting excerpts with role "definition" (unless the term has
                "attach": false)
  related       node ids of other provisions the obligation refers to or builds on that are
                obligations in their own right (e.g. "in addition to regulation 28"); the build
                lists the register entries whose core is in each
  notes         optional

Build checks (any failure: nothing is written)
  * every cite and related id exists; cited nodes have text; no node is both core and supporting
  * lead-in rule: every ancestor with text of a core node is core; of a supporting node, is core or
    supporting (a list item cannot be read without the words that introduce it); same within each
    glossary term
  * ids unique, vocabularies respected, topics and glossary keys exist
"""

import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from node_ids import iter_nodes  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "source" / "MLRs_2017.json"
OBL = ROOT / "obligations"
OUT = ROOT / "register" / "MLRs_2017_obligations.json"

KINDS = {"obligation", "prohibition", "permission", "guidance"}
ROLES = {"exception", "condition", "scope", "interpretation", "timing"}
ID_RE = re.compile(r"^OB-[0-9A-Z]+(-[0-9A-Za-z]+)*(\.[0-9]+)?$")


class Source:
    def __init__(self, path: Path):
        self.doc = json.loads(path.read_text())
        self.node: dict[str, dict] = {}
        self.parent: dict[str, str | None] = {}
        self.order: dict[str, int] = {}
        for i, (n, anc) in enumerate(iter_nodes(self.doc)):
            self.node[n["id"]] = n
            self.parent[n["id"]] = anc[-1]["id"] if anc else None
            self.order[n["id"]] = i

    @staticmethod
    def has_text(n: dict) -> bool:
        return "text" in n or "text_after" in n

    def subtree(self, node_id: str) -> list[str]:
        out = []

        def walk(n):
            out.append(n["id"])
            for c in n.get("children", []):
                walk(c)
        walk(self.node[node_id])
        return out

    def ancestors(self, node_id: str) -> list[str]:
        out = []
        p = self.parent[node_id]
        while p:
            out.append(p)
            p = self.parent[p]
        return out

    def text_ancestors(self, node_id: str) -> list[str]:
        return [a for a in self.ancestors(node_id) if self.has_text(self.node[a])]

    def excerpt(self, node_id: str, **extra) -> dict:
        n = self.node[node_id]
        e = {"node": node_id, **extra}
        if "text" in n:
            e["text"] = n["text"]
        if "text_after" in n:
            e["text_after"] = n["text_after"]
        return e

    def sort(self, ids):
        return sorted(ids, key=lambda i: self.order[i])


def expand(src: Source, cite: str, where: str, errors: list[str]) -> list[str]:
    """Node ids (with text) for a cite; 'X/*' is X and its whole subtree."""
    whole = cite.endswith("/*")
    base = cite[:-2] if whole else cite
    if base not in src.node:
        errors.append(f"{where}: unknown node '{base}'")
        return []
    if whole:
        ids = [i for i in src.subtree(base) if src.has_text(src.node[i])]
        if not ids:
            errors.append(f"{where}: '{cite}' contains no text")
        return ids
    n = src.node[base]
    if n.get("omitted"):
        errors.append(f"{where}: '{base}' is omitted (repealed) text")
        return []
    if not src.has_text(n):
        errors.append(f"{where}: '{base}' has no text of its own (cite its children, or '{base}/*')")
        return []
    return [base]


def check_lead_ins(src: Source, ids: set[str], allowed: set[str], where: str, errors: list[str]) -> None:
    for i in src.sort(ids):
        missing = [a for a in src.text_ancestors(i) if a not in allowed]
        if missing:
            errors.append(f"{where}: '{i}' cited without its lead-in {missing}")


def load_json(path: Path) -> dict:
    try:
        return json.loads(path.read_text())
    except json.JSONDecodeError as e:
        sys.exit(f"{path.relative_to(ROOT)}: invalid JSON: {e}")


def main() -> None:
    src = Source(SOURCE)
    errors: list[str] = []

    # ---- topics
    topics = load_json(OBL / "topics.json")["topics"]
    topic_keys = {t["key"]: {s["key"] for s in t.get("subtopics", [])} for t in topics}

    # ---- glossary
    glossary_in = load_json(OBL / "glossary.json")["terms"]
    glossary: dict[str, dict] = {}
    for t in glossary_in:
        key = t.get("key")
        where = f"glossary '{key}'"
        if not key or key in glossary:
            errors.append(f"{where}: missing or duplicate key")
            continue
        for f in ("term", "definition", "cites"):
            if not t.get(f):
                errors.append(f"{where}: missing '{f}'")
        ids: list[str] = []
        for c in t.get("cites", []):
            ids += [i for i in expand(src, c, where, errors) if i not in ids]
        check_lead_ins(src, set(ids), set(ids), where, errors)
        for r in t.get("related", []):
            if r not in src.node:
                errors.append(f"{where}: unknown related node '{r}'")
        glossary[key] = {**t, "_ids": src.sort(ids)}

    # ---- entries
    files = sorted((OBL / "entries").glob("*.json"))
    scope: list[str] = []
    entries: list[dict] = []
    seen_ids: set[str] = set()
    for path in files:
        data = load_json(path)
        for s in data.get("scope", []):
            if s not in src.node:
                errors.append(f"{path.name}: unknown scope node '{s}'")
            elif s not in scope:
                scope.append(s)
        for e in data.get("entries", []):
            eid = e.get("id", "?")
            where = f"{path.name} {eid}"
            if not ID_RE.match(eid) or eid in seen_ids:
                errors.append(f"{where}: bad or duplicate id")
            seen_ids.add(eid)
            for f in ("title", "topic", "duty_holder", "kind", "statement", "core"):
                if not e.get(f):
                    errors.append(f"{where}: missing '{f}'")
            if e.get("kind") not in KINDS:
                errors.append(f"{where}: kind '{e.get('kind')}' not in {sorted(KINDS)}")
            subs = topic_keys.get(e.get("topic"))
            if subs is None:
                errors.append(f"{where}: unknown topic '{e.get('topic')}'")
            elif subs and e.get("subtopic") not in subs:
                errors.append(f"{where}: subtopic '{e.get('subtopic')}' not in topic '{e.get('topic')}'")

            core: list[str] = []
            for c in e.get("core", []):
                core += [i for i in expand(src, c, where, errors) if i not in core]
            explicit: dict[str, str] = {}
            for role, cites in e.get("supporting", {}).items():
                if role not in ROLES:
                    errors.append(f"{where}: supporting role '{role}' not in {sorted(ROLES)}")
                for c in cites:
                    for i in expand(src, c, where, errors):
                        if i in core:
                            errors.append(f"{where}: '{i}' is both core and supporting")
                        elif i in explicit and explicit[i] != role:
                            errors.append(f"{where}: '{i}' given two roles")
                        explicit[i] = role
            definitions: dict[str, list[str]] = {}
            for k in e.get("defined_terms", []):
                if k not in glossary:
                    errors.append(f"{where}: unknown glossary term '{k}'")
                    continue
                if glossary[k].get("attach", True) is False:
                    continue
                for i in glossary[k]["_ids"]:
                    if i not in core and i not in explicit:
                        definitions.setdefault(i, []).append(k)
            check_lead_ins(src, set(core), set(core), where, errors)
            check_lead_ins(src, set(explicit), set(core) | set(explicit), where, errors)
            for r in e.get("related", []):
                if r not in src.node:
                    errors.append(f"{where}: unknown related node '{r}'")

            supporting = [src.excerpt(i, role=explicit[i]) for i in explicit]
            supporting += [src.excerpt(i, role="definition", terms=ks) for i, ks in definitions.items()]
            supporting.sort(key=lambda x: src.order[x["node"]])
            out = {k: e[k] for k in ("id", "title", "topic", "subtopic", "duty_holder", "kind", "statement") if k in e}
            out["core"] = [src.excerpt(i) for i in src.sort(core)]
            out["supporting"] = supporting
            out["defined_terms"] = e.get("defined_terms", [])
            out["related"] = e.get("related", [])
            if e.get("notes"):
                out["notes"] = e["notes"]
            out["_first"] = min((src.order[i] for i in core), default=10**9)
            entries.append(out)

    if errors:
        print(f"{len(errors)} error(s); register not written:", file=sys.stderr)
        for m in errors:
            print("  " + m, file=sys.stderr)
        sys.exit(1)

    # ---- related: which entries have their core in each related node
    entries.sort(key=lambda x: (x["_first"], x["id"]))
    core_of: dict[str, list[str]] = {}
    for e in entries:
        for c in e["core"]:
            core_of.setdefault(c["node"], []).append(e["id"])

    def entries_under(node_id: str) -> list[str]:
        found: list[str] = []
        for i in src.subtree(node_id):
            found += [x for x in core_of.get(i, []) if x not in found]
        return found

    for e in entries:
        e["related"] = [{"node": r, "entries": entries_under(r)} for r in e["related"]]
        del e["_first"]

    gl_out = []
    for t in glossary.values():
        g = {k: t[k] for k in ("key", "term", "definition") if k in t}
        g["attach"] = t.get("attach", True)
        g["cites"] = [src.excerpt(i) for i in t["_ids"]]
        if t.get("related"):
            g["related"] = [{"node": r, "entries": entries_under(r)} for r in t["related"]]
        if t.get("note"):
            g["note"] = t["note"]
        g["used_by"] = [e["id"] for e in entries if t["key"] in e["defined_terms"]]
        gl_out.append(g)

    topics_out = []
    for t in topics:
        mine = [e for e in entries if e["topic"] == t["key"]]
        to = {"key": t["key"], "title": t["title"]}
        if t.get("subtopics"):
            to["subtopics"] = [{**s, "entries": [e["id"] for e in mine if e.get("subtopic") == s["key"]]}
                               for s in t["subtopics"]]
        else:
            to["entries"] = [e["id"] for e in mine]
        topics_out.append(to)

    kinds = {k: sum(1 for e in entries if e["kind"] == k) for k in sorted(KINDS)}
    register = {
        "title": "MLRs 2017: register of atomic obligations",
        "source": {"file": "source/MLRs_2017.json", "si": src.doc["si"], "version": src.doc["source"]},
        "built_from": [str(p.relative_to(ROOT)) for p in files] + ["obligations/glossary.json", "obligations/topics.json"],
        "scope": scope,
        "counts": {"entries": len(entries), **kinds, "glossary_terms": len(gl_out)},
        "topics": topics_out,
        "entries": entries,
        "glossary": gl_out,
    }
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(register, ensure_ascii=False, indent=1) + "\n")
    holders = sorted({e["duty_holder"] for e in entries})
    print(f"wrote {OUT.relative_to(ROOT)}: {len(entries)} entries {kinds}, {len(gl_out)} glossary terms",
          file=sys.stderr)
    print(f"scope: {', '.join(scope)}", file=sys.stderr)
    print(f"duty holders: {holders}", file=sys.stderr)


if __name__ == "__main__":
    main()
