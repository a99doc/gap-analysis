"""Check the MLRs text extraction (run extract.py first).

  python3 sources/mlrs/test_extract.py        exit code 1 if any check fails

1. PDF reading: on every page, the characters pdfplumber reads are the same as those an independent
   reader (pdfium) reads; a difference would mean text dropped, added or misread.
2. Nothing lost or duplicated: on every page, the characters in mlrs.txt, plus what was dropped on
   purpose (header lines, annotations, annotation markers), are exactly the characters on the page.
3. Sorting, so that only annotations and page furniture are dropped: header-sized lines are only at
   the top or bottom of a page (running header, page number); annotation-sized lines sit in an
   annotation block (after a heading such as "Textual Amendments", or an entry such as "F12 ...").
4. Order: regulation numbers in mlrs.txt run in order (1, 2, ... 110, with inserted ones such as 8A
   in between, and 30ZA before 30A), so pages and lines were not read out of order.
"""

import re
import sys
from collections import Counter
from pathlib import Path

import pdfplumber
import pypdfium2 as pdfium

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from extract import OUT_TEXT, PAGE_MARK, PDF, read_pages  # noqa: E402

NOTE_HEADINGS = {"Textual Amendments", "Marginal Citations", "Modifications etc. (not altering text)",
                 "Commencement Information", "Editorial Information", "Extent Information"}
STATUS_LABELS = {"PROSPECTIVE"}  # legislation.gov.uk's label for provisions not yet in force


def chars(s: str) -> Counter:
    return Counter(ch for ch in s if ch.strip())


def by_page(path: Path) -> dict[int, str]:
    out: dict[int, list[str]] = {}
    page = None
    marker = re.compile("^" + re.escape(PAGE_MARK).replace(r"\{\}", r"(\d+)") + "$")
    for line in path.read_text().splitlines():
        m = marker.match(line)
        if line.startswith("====="):  # lines the extractor adds
            if m:
                page = int(m.group(1))
                out.setdefault(page, [])
            continue
        if m:
            page = int(m.group(1))
            out.setdefault(page, [])
        elif page is not None:
            out[page].append(line)
    return {p: "\n".join(ls) for p, ls in out.items()}


def main() -> None:
    failures = 0
    pages = read_pages()
    text = by_page(OUT_TEXT)

    # 1 and 2
    doc = pdfium.PdfDocument(str(PDF))
    bad1, bad2 = 0, 0
    with pdfplumber.open(PDF) as pdf:
        for i, page in enumerate(pdf.pages, 1):
            a = chars("".join(c["text"] for c in page.chars))
            b = chars(doc[i - 1].get_textpage().get_text_range().replace("\ufffe", "-"))  # pdfium's line-end hyphen
            if a != b:
                bad1 += 1
                print(f"  1. page {i}: pdfplumber only {dict(a - b)}, pdfium only {dict(b - a)}")
            dropped = "".join(l["text"] for l in pages[i - 1] if l["kind"] in ("furniture", "note"))
            dropped += "".join(l["markers"] for l in pages[i - 1])
            c = chars(text.get(i, "") + dropped)
            if a != c:
                bad2 += 1
                print(f"  2. page {i}: missing from the output {dict(a - c)}, extra {dict(c - a)}")
    print(f"1. PDF reading, pdfplumber vs pdfium: {bad1} pages differ")
    print(f"2. nothing lost or duplicated: {bad2} pages differ")
    failures += bad1 + bad2

    # 3
    bad3, prev = 0, None
    for lines in pages:
        for l in lines:
            s = l["text"].strip()
            if l["kind"] == "furniture" and 100 <= l["top"] <= 750:
                bad3 += 1
                print(f"  3. p{l['page']} header-sized text mid-page: {s[:80]!r}")
            if l["kind"] == "note" and s not in STATUS_LABELS and not (
                    s in NOTE_HEADINGS or re.match(r"^[FMCIEX]\d+\s", s) or (prev and prev["kind"] == "note")):
                bad3 += 1
                print(f"  3. p{l['page']} annotation-sized text outside an annotation block: {s[:80]!r}")
            if l["kind"] != "furniture":  # an annotation block can run on past the next page's header
                prev = l
    labels = sorted({l["text"] for lines in pages for l in lines if l["kind"] == "note" and l["text"].strip() in STATUS_LABELS})
    print(f"3. sorting: {bad3} suspect lines" + (f" (status labels, not text of the Regulations: {labels})" if labels else ""))
    failures += bad3

    # 4
    body = OUT_TEXT.read_text()
    body = body[:body.index("\nSCHEDULE 1")] if "\nSCHEDULE 1" in body else body
    nums = [m.group(1) for m in re.finditer(r"^\[?(?:F\d+ )?(\d+[A-Z]*)\.(?:—\(1\)|\s+[A-Z“‘])", body, re.M)]

    def key(n: str) -> tuple:
        # inserted provisions: 30ZA, 30ZB ... come before 30A, 30B ...
        m = re.match(r"(\d+)([A-Z]*)", n)
        letters = m.group(2)
        if not letters:
            return int(m.group(1)), (0, "")
        return int(m.group(1)), (1, letters[1:]) if letters.startswith("Z") and len(letters) > 1 else (2, letters)
    out_of_order = [(a, b) for a, b in zip(nums, nums[1:]) if key(b) <= key(a)]
    print(f"4. order: {len(nums)} regulation numbers ({nums[0]} .. {nums[-1]}); {len(out_of_order)} out of order"
          + (f": {out_of_order[:10]}" if out_of_order else ""))
    failures += len(out_of_order)

    print("PASS" if not failures else f"FAIL ({failures})")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
