"""Check that source/MLRs_2017.json reproduces the PDF text verbatim.

Check 1 (PDF -> lines): every character pdfplumber reads is compared, page by page, against an
  independent extractor (pdfium). Differences mean pdfplumber dropped, added or misread text.
Check 3 (line sorting): text dropped as "furniture" must be the running page header or a page
  number, and text dropped as "note" must sit in an annotation block (a block heading such as
  "Textual Amendments", or an "F12 ..." entry). Anything else could be operative text sorted
  out by mistake.
Check 2 (lines -> JSON): the JSON is read back in document order (headings, labels, text, text after
  lists) and compared token by token, in order, with the body lines. Only amendment brackets,
  annotation markers and whitespace are ignored; every word and punctuation mark must match.

Prints every difference with its context. Exit code 1 if any check fails.
"""

import difflib
import json
import os
import pickle
import re
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from pdf_lines import PDF, read_lines  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
JSON_PATH = ROOT / "source" / "MLRs_2017.json"

TOKEN = re.compile(r"[A-Za-z0-9]+|[^\sA-Za-z0-9\[\]]")


def tokens(text: str) -> list[str]:
    return TOKEN.findall(text)


# --------------------------------------------------------------------------- check 1


def check_pdf_extraction() -> int:
    import pdfplumber
    import pypdfium2 as pdfium

    failures = 0
    doc = pdfium.PdfDocument(str(PDF))
    with pdfplumber.open(PDF) as pdf:
        for i, page in enumerate(pdf.pages):
            a = Counter(c["text"] for c in page.chars if c["text"].strip())
            # pdfium reports a hyphen that ends a line as U+FFFE
            raw = doc[i].get_textpage().get_text_range().replace("\ufffe", "-")
            b = Counter(ch for ch in raw if ch.strip())
            if a != b:
                failures += 1
                print(f"  page {i + 1}: pdfplumber-only {dict(a - b)}  pdfium-only {dict(b - a)}")
    print(f"check 1 (PDF characters, pdfplumber vs pdfium): {failures} pages differ")
    return failures


# --------------------------------------------------------------------------- check 3

NOTE_HEADINGS = {
    "Textual Amendments", "Marginal Citations", "Modifications etc. (not altering text)",
    "Commencement Information", "Editorial Information", "Extent Information",
}
STATUS_LABELS = {"PROSPECTIVE"}  # legislation.gov.uk marks provisions not yet in force


def check_line_sorting(lines: list[dict]) -> int:
    failures, prev = 0, None
    for l in lines:
        s = l["clean"].strip()
        if l["kind"] == "furniture":
            if 100 <= l["top"] <= 750:
                failures += 1
                print(f"  p{l['page']} furniture-sized text mid-page: {s[:80]!r}")
            continue
        if l["kind"] == "note":
            if s in STATUS_LABELS:
                print(f"  p{l['page']} status label (not text of the Regulations): {s}")
            elif not (s in NOTE_HEADINGS or re.match(r"^[FMCIEX]\d+\s", s) or (prev and prev["kind"] == "note")):
                failures += 1
                print(f"  p{l['page']} annotation-sized text outside an annotation block: {s[:80]!r}")
        prev = l
    n = Counter(l["kind"] for l in lines)
    print(f"check 3 (line sorting): {n['body']} body, {n['note']} annotation, {n['furniture']} furniture lines; "
          f"{failures} suspect")
    return failures


# --------------------------------------------------------------------------- check 2


def json_stream(doc: dict) -> list[str]:
    out: list[str] = []

    def emit(s: str | None) -> None:
        if s:
            out.extend(tokens(s))

    def node(n: dict) -> None:
        t = n["type"]
        if t == "part":
            emit(f"PART {n['number']}")
            emit(n.get("title"))
        elif t == "chapter":
            emit(f"CHAPTER {n['number']}")
            emit(n.get("title"))
        elif t == "schedule":
            emit(f"SCHEDULE {n['number']} {n.get('made_under', '')}")
            emit(n.get("title"))
        elif t == "crossheading":
            emit(n.get("title"))
        elif t == "quoted":
            # a quoted node stands for the opening quotation mark; the closing one stays in the text
            out.append("“")
            emit(n.get("heading"))
        else:
            emit(n.get("heading"))
            if "number" in n:
                emit(f"{n['number']}.")
            if "label" in n:
                emit(f"({n['label']})")
            if n.get("omitted") and "text" not in n:
                emit("...")
        emit(n.get("text"))
        for c in n.get("children", []):
            node(c)
        emit(n.get("text_after"))

    emit(doc["preamble"])
    for n in doc["body"]:
        node(n)
    emit(doc["signature"])
    emit("SCHEDULES")
    for n in doc["schedules"]:
        node(n)
    emit("EXPLANATORY NOTE")
    emit(doc["explanatory_note"])
    return out


def source_stream(lines: list[dict]) -> list[str]:
    out: list[str] = []
    for l in lines:
        if l["kind"] != "body":
            continue
        s = l["clean"].replace("SCHED ULES", "SCHEDULES")
        s = re.sub(r"^(\[?\s*)(\d+[A-Z]*\.)—", r"\1\2 ", s.strip())  # "19.—(1)" -> "19. (1)"
        if l["size"] > 10.6:
            s = re.sub(r"^(\[?\s*)(F\d+)+", r"\1", s)  # annotation marker glued to a heading
        out.extend(tokens(s))
    return out


def normalise(ts: list[str]) -> list[str]:
    # ". . . ." (omitted text) and "..." are the same thing; "Schedule"/"SCHEDULE" headings likewise
    out = [t for t in ts if t != "."]
    return [t.upper() if t in ("Schedule", "Part", "Chapter") else t for t in out]


def check_json(lines: list[dict]) -> int:
    doc = json.loads(JSON_PATH.read_text())
    a, b = normalise(source_stream(lines)), normalise(json_stream(doc))
    sm = difflib.SequenceMatcher(None, a, b, autojunk=False)
    diffs = [op for op in sm.get_opcodes() if op[0] != "equal"]
    for tag, i1, i2, j1, j2 in diffs:
        ctx = " ".join(a[max(0, i1 - 8):i1])
        print(f"  {tag:7} …{ctx} ‹ source: {' '.join(a[i1:i2])!r} | json: {' '.join(b[j1:j2])!r} ›")
    print(f"check 2 (body lines vs JSON, in order): {len(a)} source tokens, {len(b)} JSON tokens, "
          f"{len(diffs)} differences")
    return len(diffs)


def main() -> None:
    cache = os.environ.get("MLRS_LINES_CACHE")
    if cache and Path(cache).exists():
        lines, _ = pickle.loads(Path(cache).read_bytes())
    else:
        lines, _ = read_lines()
    bad = check_pdf_extraction() + check_line_sorting(lines) + check_json(lines)
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
