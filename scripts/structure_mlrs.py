"""Split the MLRs 2017 into nested JSON: Part > Chapter > regulation > (1) > (a) > (i) > (aa).

Reads the PDF line stream from pdf_lines.py and writes source/MLRs_2017.json.

How nesting is decided
  * Headings come from typography: PART (14pt), CHAPTER (11pt), "SCHEDULE n Regulation x" lines,
    bold cross-headings (a regulation's title in the body; a grouping heading in the schedules).
  * A regulation / schedule paragraph starts with "N." or "N.—(1)" and must follow the previous
    number in sequence (so a wrapped "2017." is never taken for regulation 2017).
  * Bracketed labels are placed by sequence: each open level remembers its last label, and a new
    label either continues an open level, e.g. (b) after (a), or opens a child level, e.g. (i) under
    (c). Indentation (the label's right edge) only breaks ties, e.g. "(i)" after "(h)" vs a first
    roman. Amendment brackets shift indentation, so it is not the primary signal.
  * Unlabelled lines are continuation text. A line indented less than the open level's text
    belongs to an ancestor: text after a list ("text_after").
  * A block quoted in full (text inserted into another enactment, e.g. Sch 7, Sch 6B) is parsed
    as its own nested "quoted" node, so its internal structure is kept.

A "quoted" node stands for the opening quotation mark of the block; the closing mark stays at the end
of the last text, with the punctuation of the enclosing sentence that follows it ("... or more.”;").

Each node carries "refs": the legislation.gov.uk annotation markers (F12, M3, ...) on its lines;
see source/MLRs_2017_annotations.txt. "text" has the markers and amendment brackets removed.

Problems are reported on stderr; a check that every body line ends up in the JSON runs at the end.

Set MLRS_LINES_CACHE to a pickle path of read_lines() output to skip the slow PDF read while iterating.
"""

import json
import os
import pickle
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from node_ids import assign_ids  # noqa: E402
from pdf_lines import read_lines  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "source" / "MLRs_2017.json"

LABEL_RE = re.compile(r"^\(([0-9]+[A-Z]*|[a-z]{1,4})\)")
PROVISION_RE = re.compile(r"^(\d+[A-Z]*)\.(?=—|\s|$|\.)")
SCHEDULE_RE = re.compile(r"^(?:SCHEDULE|Schedule) (\d+[A-Z]*)\b\s*(.*)$")
PART_RE = re.compile(r"^(?:PART|Part) (\d+[A-Z]*)$")
CHAPTER_RE = re.compile(r"^(?:CHAPTER|Chapter) (\d+[A-Z]*)$")
ROMAN_RE = re.compile(r"^(m{0,3})(cm|cd|d?c{0,3})(xc|xl|l?x{0,3})(ix|iv|v?i{0,3})([a-h]?)$")
ROMAN_VAL = {"i": 1, "v": 5, "x": 10, "l": 50, "c": 100, "d": 500, "m": 1000}

warnings: list[str] = []


def warn(line: dict | None, msg: str) -> None:
    where = f"p{line['page']} " if line else ""
    warnings.append(f"{where}{msg}" + (f" | {line['clean'][:70]}" if line else ""))


# --------------------------------------------------------------------------- text helpers


def tidy(s: str) -> str:
    """Remove amendment brackets and normalise spaces for the readable text."""
    # "country][or", "functions[equivalent": the PDF drops the space at an amendment boundary
    s = re.sub(r"(?<=[A-Za-z])(\]\[|\[)(?=[A-Za-z])", " ", s)
    s = s.replace("[", "").replace("]", "")
    s = re.sub(r"\s+([,;.:)])", r"\1", s)
    s = re.sub(r"\(\s+", "(", s)
    return re.sub(r"\s{2,}", " ", s).strip()


def join(parts: list[str]) -> str:
    """Join wrapped lines. legislation.gov.uk breaks lines only at real hyphens ("sub-|paragraph"),
    so a line ending in a hyphen joins the next without a space."""
    out = ""
    for p in parts:
        p = p.strip()
        if not p:
            continue
        if re.search(r"[A-Za-z]-$", out):
            out += p
        elif re.search(r"\d\([0-9A-Za-z]{1,4}\)$", out) and re.match(r"\(([0-9]+[A-Z]*|[a-z]{1,4})\)", p):
            out += p  # a citation wrapped across lines: "Article 2(1)" + "(13A) of ..."
        else:
            out = f"{out} {p}" if out else p
    return tidy(out)


def omitted(text: str) -> bool:
    return bool(re.fullmatch(r"[\s.…]*", text)) and "." in text


# --------------------------------------------------------------------------- label arithmetic


def roman_value(s: str) -> tuple[int, str] | None:
    m = ROMAN_RE.match(s)
    if not m or not "".join(m.groups()[:4]):
        return None
    core = "".join(m.groups()[:4])
    total, prev = 0, 0
    for ch in reversed(core):
        v = ROMAN_VAL[ch]
        total = total - v if v < prev else total + v
        prev = max(prev, v)
    return total, m.group(5)


def num_key(s: str) -> tuple:
    m = re.fullmatch(r"(\d+)([A-Z]*)", s)
    n, suf = int(m.group(1)), m.group(2)
    if not suf:
        return (n, 0, "")
    if suf.startswith("Z"):
        return (n, 1, suf)
    return (n, 2, suf)


def kinds(label: str) -> list[str]:
    """Possible label types for a label string."""
    if re.fullmatch(r"\d+[A-Z]*", label):
        return ["num"]
    out = []
    if re.fullmatch(r"([a-z])\1+", label):
        out.append("dbl")
    if roman_value(label):
        out.append("roman")
    if re.fullmatch(r"[a-z](z?[a-z])?", label):
        out.append("alpha")
    return out


def key(kind: str, label: str) -> tuple:
    if kind == "num":
        return num_key(label)
    if kind == "roman":
        v, suf = roman_value(label)
        return (v, suf)
    if kind == "dbl":
        return (ord(label[0]) - 96, len(label))
    rest = label[1:]
    sub = (0,) if not rest else (1, rest[1:]) if rest[0] == "z" and len(rest) == 2 else (2, rest)
    if label[0] == "z" and len(label) == 2 and label != "zz":
        return (0, (2, label[1]))
    return (ord(label[0]) - 96, sub)


FIRST = {"num": {"1"}, "alpha": {"a", "za"}, "roman": {"i"}, "dbl": {"aa"}}
LEVEL_NAME = {"num": "paragraph", "alpha": "sub-paragraph", "roman": "head", "dbl": "sub-head"}
SCHED_LEVEL_NAME = {"num": "sub-paragraph", "alpha": "paragraph", "roman": "sub-paragraph", "dbl": "head"}


def successor(kind: str, prev: str, label: str) -> int:
    """0 = not a successor; 2 = the immediate next label; 1 = a plausible later label."""
    if kind not in kinds(label):
        return 0
    a, b = key(kind, prev), key(kind, label)
    if b == a:
        return 1  # the same label again: an alternative version of the provision
    if b < a:
        return 0
    gap = b[0] - a[0]
    if gap == 0:
        return 2  # inserted suffix: (3) -> (3A), (c) -> (ca), (i) -> (ia)
    if gap == 1 and b[1] in ("", 0, (0,)):
        return 2
    if gap <= 3:
        return 1
    return 0


# --------------------------------------------------------------------------- tree


class Node(dict):
    def __init__(self, type_: str, **kw):
        super().__init__(type=type_, **kw)
        self.setdefault("children", [])
        self._text: list[str] = []
        self._after: list[str] = []
        self._refs: list[str] = []
        self._lines: int = 0

    def add_text(self, line: dict, text: str | None = None) -> None:
        (self._after if self["children"] else self._text).append(text if text is not None else line["clean"])
        self._refs += line["refs"]
        self._lines += 1

    def finish(self) -> int:
        n = self._lines
        if self._text:
            self["text"] = join(self._text)
        if self._after:
            self["text_after"] = join(self._after)
        if self._refs:
            self["refs"] = list(dict.fromkeys(self._refs))
        if self.get("text") is not None and omitted(self["text"]) and not self["children"]:
            self["omitted"] = True
            del self["text"]
        for c in self["children"]:
            n += c.finish()
        if not self["children"]:
            del self["children"]
        # stable key order for readability
        order = ["type", "number", "label", "citation", "title", "heading", "term", "omitted", "text",
                 "children", "text_after", "refs"]
        items = sorted(self.items(), key=lambda kv: order.index(kv[0]) if kv[0] in order else 99)
        self.clear()
        self.update(items)
        return n


class Frame:
    """An open level on the parsing stack."""

    def __init__(self, node: Node, kind: str, label: str | None, x0: float, x1: float | None, cont_min: float):
        self.node, self.kind, self.label = node, kind, label
        self.x0, self.x1, self.cont_min = x0, x1, cont_min


# --------------------------------------------------------------------------- parser


class Parser:
    def __init__(self):
        self.doc = {
            "title": "The Money Laundering, Terrorist Financing and Transfer of Funds (Information on the Payer) Regulations 2017",
            "si": "2017 No. 692",
            "source": "legislation.gov.uk consolidated PDF ('MLRs 2017.pdf'), up to date to 3 July 2026",
        }
        self.preamble = Node("preamble")
        self.body = Node("body")
        self.schedules = Node("schedules")
        self.note = Node("explanatory_note")
        self.signature = Node("signature")
        self.section = "preamble"  # preamble | body | schedules | note
        self.part: Node | None = None
        self.chapter: Node | None = None
        self.schedule: Node | None = None
        self.crossheading: Node | None = None
        self.pending_heading: list[str] = []
        self.pending_heading_refs: list[str] = []
        self.last_provision: str | None = None
        self.stack: list[Frame] = []  # provision and below
        self.quote_depth = 0
        self.quote_frame_idx: int | None = None  # index in stack of a structured quote frame
        self.def_parent_idx: int | None = None
        self.expect_title: Node | None = None  # node waiting for its title line
        self.prev: dict | None = None

    # -- containers -----------------------------------------------------------------------

    def container(self) -> Node:
        if self.section == "schedules":
            return self.crossheading or self.part or self.schedule or self.schedules
        return self.chapter or self.part or self.body

    def citation_prefix(self) -> str:
        return f"Sch {self.schedule['number']} para " if self.section == "schedules" else "reg "

    def close_provision(self) -> None:
        self.stack.clear()
        self.quote_depth = 0
        self.quote_frame_idx = None
        self.def_parent_idx = None

    # -- main loop ------------------------------------------------------------------------

    def feed(self, lines: list[dict]) -> None:
        for i, line in enumerate(lines):
            self.prev = lines[i - 1] if i else None
            self.line(line)

    def line(self, l: dict) -> None:
        s = l["clean"].strip()
        bare = s.lstrip("[ ").rstrip("] ")
        if l["size"] > 10.6 or SCHEDULE_RE.match(re.sub(r"^(\[?[FMC]\d+)+", "", bare)):
            s = re.sub(r"^(\[?[FMC]\d+)+", lambda m: "[" if "[" in m.group(0) else "", s)
            bare = s.lstrip("[ ").rstrip("] ")

        if not bare:  # a lone "[" (amendment bracket on its own line)
            self.sink().add_text(l, "")
            return

        if self.section == "note":
            self.note.add_text(l)
            return

        # ---- headings; these also close a quote left open by a typo in the source
        if self.in_quote() and (
            (bare == "EXPLANATORY NOTE" and l["bold"] > 0.5)
            or (SCHEDULE_RE.match(bare) and l["x0"] > 200)
            or (PART_RE.match(bare) and l["size"] >= 13.5)
            or (CHAPTER_RE.match(bare) and 10.8 <= l["size"] <= 11.5)
        ):
            warn(l, "heading reached inside an open quote: quote closed")
            self.close_provision()
        if not self.in_quote():
            if bare == "EXPLANATORY NOTE" and l["bold"] > 0.5:
                self.close_provision()
                self.section = "note"
                self.note._lines += 1
                return
            if l["size"] >= 13.5 and bare.replace(" ", "") == "SCHEDULES":
                self.close_provision()
                self.section = "schedules"
                self.schedules._lines += 1
                return
            m = SCHEDULE_RE.match(bare)
            if m and l["x0"] > 200:
                self.close_provision()
                self.section = "schedules"
                self.schedule = Node("schedule", number=m.group(1), citation=f"Sch {m.group(1)}")
                if m.group(2):
                    self.schedule["made_under"] = m.group(2)
                self.schedule._refs += l["refs"]
                self.schedule._lines += 1
                self.schedules["children"].append(self.schedule)
                self.part = self.chapter = self.crossheading = None
                self.last_provision = None
                self.expect_title = self.schedule
                return
            m = PART_RE.match(bare)
            if m and l["size"] >= 13.5:
                self.close_provision()
                if self.section == "preamble":
                    self.section = "body"
                self.part = Node("part", number=m.group(1))
                self.part._refs += l["refs"]
                self.part._lines += 1
                (self.schedule if self.section == "schedules" else self.body)["children"].append(self.part)
                self.chapter = self.crossheading = None
                self.expect_title = self.part
                return
            m = CHAPTER_RE.match(bare)
            if m and 10.8 <= l["size"] <= 11.5:
                self.close_provision()
                self.chapter = Node("chapter", number=m.group(1))
                self.chapter._refs += l["refs"]
                self.chapter._lines += 1
                self.part["children"].append(self.chapter)
                self.expect_title = self.chapter
                return
            if self.expect_title is not None and (l["size"] >= 11.5 or (l["x0"] > 150 and l["bold"] < 0.5)):
                t = self.expect_title
                t["title"] = tidy(f"{t.get('title', '')} {s}")
                t._refs += l["refs"]
                t._lines += 1
                return
            if self.section == "preamble" and l["size"] > 10.6:
                self.preamble.add_text(l)
                return
            if self.section == "body" and l["x0"] > 300 and not self.label_of(l):
                # signature block at the end of the body
                self.signature.add_text(l)
                return
        self.expect_title = None

        # ---- quoted blocks
        label = self.label_of(l)
        if self.quote_depth and self.quote_frame_idx is None and label and not s.lstrip("[ ").startswith("“"):
            warn(l, "unclosed quote in the lines before (source typo): closed at this label")
            self.quote_depth = 0
        if self.section in ("body", "schedules") and (self.in_quote() or self.quote_opens(l)):
            if self.quoted_line(l):
                return

        # ---- cross-headings (bold, not a label)
        if l["bold"] > 0.5 and not label and not PROVISION_RE.match(bare) and self.section in ("body", "schedules"):
            if self.in_quote():
                self.pending_heading.append(s)
                self.pending_heading_refs += l["refs"]
                return
            # continuation of a two-line heading?
            if self.pending_heading:
                self.pending_heading.append(s)
                self.pending_heading_refs += l["refs"]
                return
            self.pending_heading = [s]
            self.pending_heading_refs = list(l["refs"])
            self.close_provision()
            if self.section == "schedules":
                self.crossheading = Node("crossheading")
                self.crossheading._lines -= 1  # counted when the heading is flushed
                (self.part or self.schedule)["children"].append(self.crossheading)
            return
        if self.pending_heading and not self.in_quote() and self.section == "schedules" and self.crossheading is not None \
                and "title" not in self.crossheading:
            self.crossheading["title"] = tidy(" ".join(self.pending_heading))
            self.crossheading._refs += self.pending_heading_refs
            self.crossheading._lines += len(self.pending_heading) + 1
            self.pending_heading, self.pending_heading_refs = [], []

        if self.section == "preamble":
            self.preamble.add_text(l)
            return

        # ---- a new regulation / schedule paragraph
        m = PROVISION_RE.match(bare)
        if m and not self.in_quote() and self.provision_follows(m.group(1)):
            self.start_provision(l, m.group(1), bare[m.end():])
            return

        # ---- labelled lines (a quote opened and closed on one line is inserted text, not a label)
        one_line_quote = s.lstrip("[ ").startswith("“") and self.quote_balance(l["clean"]) <= 0
        if label and not one_line_quote and not self.is_continuation(l, label):
            if self.place_label(l, label):
                return

        # ---- definitions ("“term” means ...")
        if self.is_definition_start(l):
            self.start_definition(l)
            return

        # ---- continuation text
        self.continuation(l)

    # -- helpers ---------------------------------------------------------------------------

    def in_quote(self) -> bool:
        return self.quote_depth > 0

    def label_of(self, l: dict) -> str | None:
        s = l["clean"].strip().lstrip("[ “")
        m = LABEL_RE.match(s)
        return m.group(1) if m else None

    def sink(self) -> Node:
        if self.stack:
            return self.stack[-1].node
        if self.section == "note":
            return self.note
        if self.section == "preamble":
            return self.preamble
        return self.container()

    def provision_follows(self, num: str) -> bool:
        if self.last_provision is None:
            return num_key(num)[0] <= 2
        a, b = num_key(self.last_provision), num_key(num)
        return b > a and b[0] - a[0] <= 3

    def take_heading(self, node: Node) -> None:
        if self.pending_heading:
            node["heading"] = tidy(" ".join(self.pending_heading))
            node._refs += self.pending_heading_refs
            node._lines += len(self.pending_heading)
            self.pending_heading, self.pending_heading_refs = [], []

    def start_provision(self, l: dict, num: str, rest: str) -> None:
        self.close_provision()
        self.last_provision = num
        in_sched = self.section == "schedules"
        node = Node("paragraph" if in_sched else "regulation", number=num,
                    citation=f"{self.citation_prefix()}{num}")
        if not in_sched:
            self.take_heading(node)
        self.container()["children"].append(node)
        node._refs += l["refs"]
        node._lines += 1
        frame = Frame(node, "prov", num, l["x0"], None, l["x0"] - 14)
        self.stack.append(frame)
        rest = rest.lstrip("—").strip()
        lab = LABEL_RE.match(rest.lstrip("[ "))
        if lab and lab.group(1) == "1":
            child = Node(SCHED_LEVEL_NAME["num"] if in_sched else LEVEL_NAME["num"], label="1",
                         citation=f"{node['citation']}(1)")
            node["children"].append(child)
            child._text.append(rest.lstrip("[ ")[lab.end():])
            self.stack.append(Frame(child, "num", "1", l["x0"], None, l["x0"] - 14))
        elif rest:
            node._text.append(rest)
        self.track_quotes(l["clean"])

    def is_continuation(self, l: dict, label: str) -> bool:
        """'(a) to (d).' or '(13A) of that Act' wrapped onto a new line: text, not a new item."""
        s = l["clean"].strip().lstrip("[ “")
        after = s[len(label) + 2:]
        if re.match(r"^(\(|\s*(to|or|and)\s+\(([0-9]+[A-Z]*|[a-z]{1,4})\)|\s*[,;:)\]”]|\.(?!\s*\.))", after):
            return True
        prev = (self.prev or {}).get("clean", "").rstrip()
        # "(13A) of the markets ..." continues a citation; "(c) of any ..." after "; and" is an item
        if re.match(r"^\s+of\s", after) and not re.search(r"([;:,.—\]]|\band|\bor)$", prev):
            return True
        if re.search(r"\b(paragraphs?|sub-paragraphs?|regulations?|sections?|subsections?|Articles?|points?|to)$", prev):
            return True
        # set at the open level's text column, not where a label would hang
        if self.stack and not l["clean"].lstrip().startswith(("[", "“")):
            f = self.stack[-1]
            if f.kind in ("alpha", "roman", "dbl") and f.x1 and f.x1 + 1 <= l["x0"] <= f.x1 + 8:
                return True
            if f.kind in ("num", "prov") and abs(l["x0"] - (f.cont_min + 2)) < 3:
                return True
        return False

    def place_label(self, l: dict, label: str) -> bool:
        in_sched = self.section == "schedules"
        floor = (self.quote_frame_idx + 1) if self.quote_frame_idx is not None else 1
        if len(self.stack) < floor:
            if not self.stack:
                warn(l, f"label ({label}) outside any provision")
            return False
        x1 = l["label_x1"]
        bracketed = l["clean"].lstrip().startswith(("[", "“")) and kinds(label) == ["num"]
        options = []  # (score, stack_index_to_keep, kind, as_child)
        # continue an open level
        for idx in range(len(self.stack) - 1, floor - 1, -1):
            f = self.stack[idx]
            if f.kind in ("prov", "def", "quote"):
                continue
            sc = successor(f.kind, f.label, label)
            if sc:
                geo = 0
                if x1 and f.x1 and not bracketed:
                    geo = 3 if abs(x1 - f.x1) < 4 else -3
                options.append((sc + geo, idx, f.kind, False))
        # open a child level under the deepest frame
        top = self.stack[-1]
        open_kinds = {f.kind for f in self.stack[floor:]}
        fresh_quote = top.kind == "quote"
        for k in kinds(label):
            if (label in FIRST.get(k, ()) or fresh_quote) and k not in open_kinds:
                sc = 2
                if x1 and top.x1 and not bracketed:
                    sc += 3 if x1 > top.x1 + 6 else -3
                if k == "alpha" and top.kind == "roman":
                    sc -= 2  # (a) under (i) is unusual; (a) after (i) more likely closes the roman list
                options.append((sc, len(self.stack) - 1, k, True))
        if not options:
            warn(l, f"label ({label}) fits no open level: stack={[(f.kind, f.label) for f in self.stack]}")
            return False
        options.sort(key=lambda o: -o[0])
        if len(options) > 1 and options[0][0] == options[1][0] and not fresh_quote:
            warn(l, f"ambiguous label ({label}): {options[:3]}")
        _, idx, kind, as_child = options[0]
        if as_child:
            del self.stack[idx + 1:]
        else:
            del self.stack[idx:]
        if self.def_parent_idx is not None and len(self.stack) <= self.def_parent_idx:
            self.def_parent_idx = None
        parent = self.stack[-1].node
        names = SCHED_LEVEL_NAME if in_sched and self.quote_frame_idx is None else LEVEL_NAME
        node = Node(names[kind], label=label)
        if parent.get("citation") and parent["type"] not in ("quoted",):
            node["citation"] = f"{parent['citation']}({label})"
        if self.pending_heading:
            self.take_heading(node)
        parent["children"].append(node)
        s = l["clean"].strip()
        lead = re.match(r"^[\[\s]*(“?)\(" + re.escape(label) + r"\)", s)
        node._text.append(lead.group(1) + s[lead.end():])  # a quote mark before the label is kept
        node._refs += l["refs"]
        node._lines += 1
        if kind == "num":
            # numbered paragraphs wrap back to the provision's margin; a bracketed "[(2)" is set
            # further right, so take the margin from the parent where there is one
            up = self.stack[-1]
            cont_min = up.cont_min if up.kind == "prov" else (l["x0"] - 14)
        else:
            cont_min = (x1 or l["x0"] + 10) + 1
        self.stack.append(Frame(node, kind, label, l["x0"], x1, cont_min))
        self.track_quotes(l["clean"])
        return True

    def is_definition_start(self, l: dict) -> bool:
        s = l["clean"].strip().lstrip("[ ")
        if not s.startswith("“") or not self.stack:
            return False
        if not re.match(r"^“[^”]{1,120}”", s):
            return False
        prev = (self.prev or {}).get("clean", "").rstrip()
        if not re.search(r"(—|;|:|\]|\.|;\s*and|;\s*or|—\s*\])$", prev):
            return False
        # definitions sit one step in from the list's parent label
        holder = self.def_holder()
        return holder is not None and l["x0"] <= holder.x0 + 30

    def def_holder(self) -> Frame | None:
        if self.def_parent_idx is not None and self.def_parent_idx < len(self.stack):
            return self.stack[self.def_parent_idx]
        floor = (self.quote_frame_idx + 1) if self.quote_frame_idx is not None else 0
        for f in reversed(self.stack[floor:]):
            if f.kind in ("prov", "num", "quote"):
                return f
        return None

    def start_definition(self, l: dict) -> None:
        holder = self.def_holder()
        idx = self.stack.index(holder)
        del self.stack[idx + 1:]
        self.def_parent_idx = idx
        s = l["clean"].strip()
        term = re.match(r"^[\[\s]*“([^”]+)”", s).group(1)
        node = Node("definition", term=tidy(term))
        if holder.node.get("citation"):
            node["citation"] = f"{holder.node['citation']} “{tidy(term)}”"
        holder.node["children"].append(node)
        node.add_text(l, s)
        col = min(l["x0"], holder.x0 + 12) if holder.kind in ("num", "prov") else l["x0"]
        self.stack.append(Frame(node, "def", None, col, None, col - 1))
        self.track_quotes(s)

    def continuation(self, l: dict) -> None:
        if not self.stack:
            self.container().add_text(l)
            return
        floor = (self.quote_frame_idx + 1) if self.quote_frame_idx is not None else 1
        idx = len(self.stack) - 1
        while idx >= floor and l["x0"] < self.stack[idx].cont_min - 3:
            idx -= 1
        if idx < len(self.stack) - 1:
            del self.stack[idx + 1:]
            if self.def_parent_idx is not None and self.def_parent_idx >= len(self.stack):
                self.def_parent_idx = None
        self.stack[-1].node.add_text(l)
        self.track_quotes(l["clean"])

    # -- quotes ---------------------------------------------------------------------------

    @staticmethod
    def quote_balance(text: str) -> int:
        return text.count("“") - text.count("”")

    def track_quotes(self, text: str) -> None:
        self.quote_depth = max(0, self.quote_depth + self.quote_balance(text))
        if self.quote_depth == 0 and self.quote_frame_idx is not None:
            del self.stack[self.quote_frame_idx:]
            self.quote_frame_idx = None

    def quote_opens(self, l: dict) -> bool:
        """A block quote starts at the beginning of a line and does not close on it."""
        s = l["clean"].strip().lstrip("[ ")
        if not s.startswith("“") or self.quote_balance(l["clean"]) <= 0:
            return False
        return bool(self.stack) or self.section == "schedules"

    def quoted_line(self, l: dict) -> bool:
        """Handle a line in or opening a quoted block. Returns False to let normal handling run."""
        if self.quote_frame_idx is None:
            if self.quote_depth > 0:
                # quote opened mid-line: plain text until it closes
                self.continuation(l)
                return True
            # open a structured quote under the deepest frame (or the schedule itself)
            parent = self.stack[-1].node if self.stack else self.container()
            q = Node("quoted")
            parent["children"].append(q)
            self.stack.append(Frame(q, "quote", None, l["x0"], None, 0))
            self.quote_frame_idx = len(self.stack) - 1
            if self.pending_heading:
                self.take_heading(q)
            # the quoted node stands for the opening mark: remove exactly that one from the line,
            # and count it as already open
            l = dict(l, clean=re.sub(r"^(\[?\s*)“", r"\1", l["clean"].strip(), count=1))
            self.quote_depth = 1
            # fall through: the opening line itself is labelled or plain
        s = l["clean"].strip().lstrip("[ ")
        label = self.label_of(l)
        m = PROVISION_RE.match(s)
        floor = self.quote_frame_idx
        if l["bold"] > 0.5 and not label and not m:
            q = self.stack[floor].node
            if len(self.stack) == floor + 1 and not q["children"]:
                # heading of the quoted section itself ("“ Acquiring control")
                q["heading"] = tidy(f"{q.get('heading', '')} {l['clean'].strip().lstrip('[ ')}")
                q._refs += l["refs"]
                q._lines += 1
            else:
                self.pending_heading.append(l["clean"].strip().lstrip("[ "))
                self.pending_heading_refs += l["refs"]
            self.track_quotes(l["clean"])
            return True
        if m and len(self.stack) >= floor + 1:
            # numbered item inside the quote ("“2. Lending ...", "21A. ...")
            del self.stack[floor + 1:]
            node = Node("quoted_provision", number=m.group(1))
            self.take_heading(node)
            self.stack[floor].node["children"].append(node)
            rest = s[m.end():].lstrip("—").strip()
            lab = LABEL_RE.match(rest)
            node._refs += l["refs"]
            node._lines += 1
            margin = min(l["x0"], self.stack[floor].x0) - 14  # "[4. ..." is set right of "“2. ..."
            self.stack.append(Frame(node, "prov", m.group(1), l["x0"], None, margin))
            if lab and lab.group(1) == "1":
                child = Node(LEVEL_NAME["num"], label="1")
                node["children"].append(child)
                child._text.append(rest[lab.end():])
                self.stack.append(Frame(child, "num", "1", l["x0"], None, l["x0"] - 14))
            else:
                node._text.append(rest)
            self.track_quotes(l["clean"])
            return True
        if label and not self.is_continuation(l, label):
            if self.place_label(l, label):
                return True
        if self.is_definition_start(l):
            self.start_definition(l)
            return True
        # plain text in the quote: attach to the deepest frame inside the quote
        idx = len(self.stack) - 1
        while idx > floor and l["x0"] < self.stack[idx].cont_min - 3:
            idx -= 1
        del self.stack[idx + 1:]
        self.stack[-1].node.add_text(l)
        self.track_quotes(l["clean"])
        return True


# --------------------------------------------------------------------------- checks


def walk(node, path=()):
    yield node, path
    for c in node.get("children", []):
        yield from walk(c, path + (node,))


def check(doc: dict) -> None:
    regs = [n for n, _ in walk({"children": doc["body"]}) if n.get("type") == "regulation"]
    nums = [r["number"] for r in regs]
    for a, b in zip(nums, nums[1:]):
        if not num_key(b) > num_key(a):
            warn(None, f"regulation order: {a} then {b}")
    # sibling labels in sequence
    for n, path in walk({"children": doc["body"] + doc["schedules"]}):
        kids = [c for c in n.get("children", []) if "label" in c]
        for a, b in zip(kids, kids[1:]):
            ka = [k for k in kinds(a["label"])]
            if not any(successor(k, a["label"], b["label"]) for k in ka):
                warn(None, f"sibling order in {n.get('citation', n.get('type'))}: ({a['label']}) then ({b['label']})")
    print(f"regulations: {len(regs)} ({nums[0]} .. {nums[-1]})", file=sys.stderr)


def main() -> None:
    cache = os.environ.get("MLRS_LINES_CACHE")  # optional pickle of read_lines(), to iterate faster
    if cache and Path(cache).exists():
        lines, outstanding = pickle.loads(Path(cache).read_bytes())
    else:
        lines, outstanding = read_lines()
    body = [l for l in lines if l["kind"] == "body"]
    p = Parser()
    p.feed(body)
    p.doc["preamble"] = p.preamble
    p.doc["body"] = p.body["children"]
    p.doc["signature"] = p.signature
    p.doc["schedules"] = p.schedules["children"]
    p.doc["explanatory_note"] = p.note
    counted = p.preamble.finish() + p.body.finish() + p.signature.finish() + p.schedules.finish() + p.note.finish()
    p.doc["body"] = p.body.get("children", [])
    p.doc["schedules"] = p.schedules.get("children", [])
    p.doc["preamble"] = p.preamble.get("text", "")
    p.doc["signature"] = p.signature.get("text", "")
    p.doc["explanatory_note"] = p.note.get("text", "")
    p.doc["outstanding_changes"] = re.sub(r"\s+", " ", outstanding).strip()
    check(p.doc)
    assign_ids(p.doc)
    OUT.write_text(json.dumps(p.doc, ensure_ascii=False, indent=1) + "\n")
    print(f"body lines in: {len(body)}, lines placed: {counted}", file=sys.stderr)
    print(f"warnings: {len(warnings)}", file=sys.stderr)
    for w in warnings:
        print("  " + w, file=sys.stderr)


if __name__ == "__main__":
    main()
