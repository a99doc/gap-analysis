"""Extract a firm policy PDF into structured JSON and clean text, for gap analysis against the MLRs.

  python3 scripts/extract_policy.py [PDF ...]      (default: every PDF in test_data/)

writes, next to each PDF:
  <name>.json   sections > subsections > numbered paragraphs > lettered or bulleted items, plus tables
  <name>.txt    the same content as plain text in reading order (page furniture removed)

Layout rules (the styles of the generated test policies, scripts/make_test_edd_policy.py):
  * 14pt bold: section heading ("5. When ...", "Appendix A: ...", "Contents"); anything before the
    first one is the cover
  * 11pt bold: subsection heading ("5.2 ...", or unnumbered, e.g. "Customer risk factors")
  * 9.5pt: a line starting "5.3.1 " at the left margin opens a numbered paragraph (its wrapped lines
    are indented); "(a) " or "- " one indent in opens an item (wrapped lines indented further); other
    left-margin text is an unnumbered paragraph, a new one after a paragraph gap
  * ruled tables are read cell by cell; a table continued on the next page (same header row repeated)
    is merged into one
  * lines in the bottom margin (footer) are dropped

Ids follow the way a policy is cited: "5.3.1", "6.1.1(a)", table rows by section and first cell, e.g.
"3 (High-risk third country)", "8 (Correspondent relationship)", "Appendix A (4)"; unnumbered parts by
position, e.g. "Contents ¶2", "Appendix B / Customer risk factors [3]".

Check: every word printed on the pages (outside the footer) must appear in the JSON exactly as often as
in the PDF, except the header rows that tables repeat on continuation pages. The script stops without
writing if this fails.
"""

import json
import re
import sys
from collections import Counter
from pathlib import Path

import pdfplumber

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DIR = ROOT / "test_data"

H1_SIZE, H2_SIZE, BODY_SIZE = 14.0, 11.0, 9.5
FOOTER_MARGIN = 40  # points above the bottom edge
PARA_GAP = 15  # a gap between left-margin lines above this starts a new paragraph (leading is 13.5)
NUM_RE = re.compile(r"^(\d+(?:\.\d+)+)\s+(.*)$")
SECTION_RE = re.compile(r"^(\d+)\.\s+(.*)$")
APPENDIX_RE = re.compile(r"^(Appendix [A-Z]+):\s*(.*)$")
ITEM_RE = re.compile(r"^(\(([a-z]{1,3})\)|-)\s+(.*)$")


def near(a: float, b: float, tol: float = 0.3) -> bool:
    return abs(a - b) <= tol


def line_style(line: dict) -> tuple[float, bool]:
    chars = [c for c in line["chars"] if c["text"].strip()]
    size = Counter(round(c["size"], 1) for c in chars).most_common(1)[0][0]
    bold = sum("Bold" in c["fontname"] for c in chars) > len(chars) / 2
    return size, bold


class Extractor:
    def __init__(self, path: Path):
        self.path = path
        self.root = {"children": []}
        self.cover = {"type": "cover", "id": "Cover", "page": 1, "children": []}
        self.root["children"].append(self.cover)
        self.section = self.cover      # current section (or the cover)
        self.container = self.cover    # current section or subsection
        self.para = None               # current numbered or unnumbered paragraph
        self.item = None               # current item
        self.last = None               # node the next continuation line belongs to
        self.last_top = None
        self.last_table = None         # to merge a table continued on the next page
        self.repeated_header_words: Counter = Counter()
        self.counters: Counter = Counter()

    # ---- building
    def add(self, parent: dict, node: dict) -> dict:
        parent.setdefault("children", []).append(node)
        node["page"] = self.page_no
        return node

    def unique(self, base: str) -> str:
        self.counters[base] += 1
        return base if self.counters[base] == 1 else f"{base}#{self.counters[base]}"

    def append_text(self, node: dict, text: str) -> None:
        node["text"] = f"{node['text']} {text}" if node.get("text") else text
        if self.page_no != node["page"]:
            node["page_end"] = self.page_no

    def heading1(self, text: str) -> None:
        m, a = SECTION_RE.match(text), APPENDIX_RE.match(text)
        if m:
            node = {"type": "section", "id": m[1], "number": m[1], "title": m[2]}
        elif a:
            node = {"type": "section", "id": a[1], "number": a[1], "title": a[2]}
        else:
            node = {"type": "section", "id": text, "title": text}
        node["id"] = self.unique(node["id"])
        self.section = self.container = self.add(self.root, node)
        self.para = self.item = self.last = self.last_table = None

    def heading2(self, text: str) -> None:
        m = NUM_RE.match(text)
        if m:
            node = {"type": "subsection", "id": m[1], "number": m[1], "title": m[2]}
        else:
            node = {"type": "subsection", "id": f"{self.section['id']} / {text}", "title": text}
        node["id"] = self.unique(node["id"])
        self.container = self.add(self.section, node)
        self.para = self.item = self.last = self.last_table = None

    def numbered(self, number: str, text: str) -> None:
        node = {"type": "paragraph", "id": self.unique(number), "number": number, "text": text}
        self.para = self.last = self.add(self.container, node)
        self.item = self.last_table = None

    def unnumbered(self, text: str) -> None:
        n = sum(1 for c in self.container.get("children", []) if c["type"] == "paragraph" and "number" not in c)
        node = {"type": "paragraph", "id": self.unique(f"{self.container['id']} ¶{n + 1}"), "text": text}
        self.para = self.last = self.add(self.container, node)
        self.item = self.last_table = None

    def new_item(self, mark: str, label: str | None, text: str) -> None:
        parent = self.para or self.container
        if label:
            node = {"type": "item", "id": self.unique(f"{parent['id']}({label})"), "label": label, "text": text}
        else:
            n = sum(1 for c in parent.get("children", []) if c["type"] == "item")
            node = {"type": "item", "id": self.unique(f"{parent['id']} [{n + 1}]"), "label": "-", "text": text}
        self.item = self.last = self.add(parent, node)
        self.last_table = None

    def table(self, rows: list[list[str]], header: bool) -> None:
        prev = self.last_table
        if prev and header and prev.get("header") == rows[0]:
            # continued from the previous page: drop the repeated header row
            self.repeated_header_words.update(w for c in rows[0] for w in c.split())
            body, node = rows[1:], prev
            node["page_end"] = self.page_no
        else:
            n = sum(1 for c in self.container.get("children", []) if c["type"] == "table")
            node = {"type": "table", "id": self.unique(f"{self.container['id']} table{n + 1}")}
            if header:
                node["header"] = rows[0]
            body = rows[1:] if header else rows
            node = self.add(self.container, node)
            node["rows"] = []
        for r in body:
            node["rows"].append({"id": self.unique(f"{self.container['id']} ({r[0]})"), "page": self.page_no,
                                 "cells": r})
        self.last_table = node
        self.para = self.item = self.last = None

    # ---- reading
    def run(self) -> dict:
        with pdfplumber.open(self.path) as pdf:
            self.pages = len(pdf.pages)
            for self.page_no, page in enumerate(pdf.pages, 1):
                self.read_page(page)
        return self.root

    def read_page(self, page) -> None:
        bottom = page.height - FOOTER_MARGIN
        tables = page.find_tables()
        events = []
        for t in tables:
            rows = [[re.sub(r"\s+", " ", c or "").strip() for c in r] for r in t.extract()]
            first_row_chars = page.crop(t.rows[0].bbox).chars
            header = bool(first_row_chars) and all("Bold" in c["fontname"] for c in first_row_chars if c["text"].strip())
            events.append((t.bbox[1], "table", (rows, header)))
        for line in page.extract_text_lines():
            if line["top"] >= bottom:
                continue
            if any(t.bbox[1] - 1 <= line["top"] <= t.bbox[3] + 1 for t in tables):
                continue
            events.append((line["top"], "line", line))
        self.last_top = None
        for top, kind, payload in sorted(events, key=lambda e: e[0]):
            if kind == "table":
                self.table(*payload)
                self.last_top = None
            else:
                self.read_line(payload)

    def read_line(self, line: dict) -> None:
        text = line["text"].strip()
        size, bold = line_style(line)
        x, top = line["x0"], line["top"]
        gap = None if self.last_top is None else top - self.last_top
        self.last_top = top
        in_cover = self.section is self.cover

        if in_cover and not near(size, H1_SIZE):
            # cover: consecutive lines of the same style form one paragraph (wrapped title)
            prev = self.cover["children"][-1] if self.cover.get("children") else None
            if prev and prev.get("_style") == (size, bold) and gap is not None and gap < size * 1.35:
                self.append_text(prev, text)
            else:
                n = sum(1 for c in self.cover["children"] if c["type"] == "paragraph")
                self.add(self.cover, {"type": "paragraph", "id": f"Cover ¶{n + 1}", "text": text,
                                      "_style": (size, bold)})
            return
        if bold and near(size, H1_SIZE):
            return self.heading1(text)
        if bold and near(size, H2_SIZE):
            return self.heading2(text)
        if not near(size, BODY_SIZE):
            sys.exit(f"{self.path.name} p{self.page_no}: unexpected {size}pt line: {text!r}")

        margin = self.section_margin
        m_num, m_item = NUM_RE.match(text), ITEM_RE.match(text)
        if near(x, margin, 1) and m_num and line["chars"][0]["fontname"].endswith("Bold"):
            return self.numbered(m_num[1], m_num[2])
        if near(x, margin + 34, 1.5) and m_item:
            return self.new_item(m_item[1], m_item[2], m_item[3])
        if x > margin + 1 and self.last is not None:
            return self.append_text(self.last, text)
        if near(x, margin, 1):
            if self.last is not None and self.last["type"] == "paragraph" and "number" not in self.last \
                    and gap is not None and gap < PARA_GAP:
                return self.append_text(self.last, text)
            return self.unnumbered(text)
        sys.exit(f"{self.path.name} p{self.page_no}: cannot place line at x={x:.1f}: {text!r}")

    section_margin = 62.7


def walk(node):
    yield node
    for c in node.get("children", []):
        yield from walk(c)


def printed_words(node: dict) -> list[str]:
    """The words of a node as printed on the page (numbers and labels included)."""
    out = []
    t = node.get("type")
    if t in ("section", "subsection"):
        if t == "section" and node.get("number", "").startswith("Appendix"):
            out += f"{node['number']}: {node['title']}".split()
        elif t == "section" and node.get("number"):
            out += f"{node['number']}. {node['title']}".split()
        else:
            out += ([node["number"]] if node.get("number") else []) + node["title"].split()
    elif t == "paragraph":
        out += ([node["number"]] if node.get("number") else []) + node["text"].split()
    elif t == "item":
        out += [f"({node['label']})" if node["label"] != "-" else "-"] + node["text"].split()
    elif t == "table":
        for c in node.get("header", []):
            out += c.split()
        for r in node["rows"]:
            for c in r["cells"]:
                out += c.split()
    return out


def render_text(doc: dict) -> str:
    out: list[str] = []

    def emit(node, depth=0):
        t = node.get("type")
        if t == "section":
            head = (f"{node['number']}: {node['title']}" if node.get("number", "").startswith("Appendix")
                    else f"{node['number']}. {node['title']}" if node.get("number") else node["title"])
            out.append(f"\n{head}\n")
        elif t == "subsection":
            out.append(f"\n{(node['number'] + ' ') if node.get('number') else ''}{node['title']}\n")
        elif t == "paragraph":
            out.append(f"{(node['number'] + ' ') if node.get('number') else ''}{node['text']}")
        elif t == "item":
            mark = f"({node['label']})" if node["label"] != "-" else "-"
            out.append(f"    {mark} {node['text']}")
        elif t == "table":
            if node.get("header"):
                out.append(" | ".join(node["header"]))
            out.extend(" | ".join(r["cells"]) for r in node["rows"])
            out.append("")
        for c in node.get("children", []):
            emit(c, depth + 1)

    for s in doc["sections"]:
        emit(s)
    return re.sub(r"\n{3,}", "\n\n", "\n".join(out)).strip() + "\n"


def extract(path: Path) -> None:
    ex = Extractor(path)
    root = ex.run()
    for n in walk(root):
        n.pop("_style", None)

    # verification: every printed word accounted for, once
    pdf_words: Counter = Counter()
    with pdfplumber.open(path) as pdf:
        for page in pdf.pages:
            bottom = page.height - FOOTER_MARGIN
            pdf_words.update(w["text"] for w in page.extract_words() if w["top"] < bottom)
    json_words: Counter = Counter()
    for n in walk(root):
        json_words.update(printed_words(n))
    expected = pdf_words - ex.repeated_header_words
    missing, extra = expected - json_words, json_words - expected
    if missing or extra:
        sys.exit(f"{path.name}: word check failed\n  missing: {dict(missing)}\n  extra: {dict(extra)}")

    ids = [n["id"] for n in walk(root) if "id" in n] + [r["id"] for n in walk(root) for r in n.get("rows", [])]
    dups = [i for i, k in Counter(ids).items() if k > 1]
    if dups:
        sys.exit(f"{path.name}: duplicate ids {dups}")

    with pdfplumber.open(path) as pdf:
        footer = sorted({l["text"].strip() for p in pdf.pages for l in p.extract_text_lines()
                         if l["top"] >= p.height - FOOTER_MARGIN})
    doc = {
        "document": path.name,
        "pages": ex.pages,
        "extracted_by": "scripts/extract_policy.py",
        "page_furniture_removed": footer,
        "sections": root["children"],
    }
    out_json, out_txt = path.with_suffix(".json"), path.with_suffix(".txt")
    out_json.write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n")
    out_txt.write_text(render_text(doc))
    counts = Counter(n["type"] for n in walk(root) if "type" in n)
    rows = sum(len(n.get("rows", [])) for n in walk(root))
    print(f"{path.name}: {ex.pages} pages; {counts['section']} sections, {counts['subsection']} subsections, "
          f"{counts['paragraph']} paragraphs, {counts['item']} items, {counts['table']} tables ({rows} rows); "
          f"word check passed ({sum(expected.values())} words"
          f"{', ' + str(sum(ex.repeated_header_words.values())) + ' in repeated table headers' if ex.repeated_header_words else ''})")
    print(f"  wrote {out_json.relative_to(ROOT)}, {out_txt.relative_to(ROOT)}")


def main() -> None:
    paths = [Path(a).resolve() for a in sys.argv[1:]] or sorted(DEFAULT_DIR.glob("*.pdf"))
    if not paths:
        sys.exit("no PDFs found")
    for p in paths:
        extract(p)


if __name__ == "__main__":
    main()
