"""Extract the text of the MLRs 2017 from the legislation.gov.uk consolidated PDF.

  python3 sources/mlrs/extract.py

Reads "MLRs 2017.pdf" in this folder and writes extracted/mlrs.txt (at the top of the repository):
the Regulations' operative text and headings, as printed, line by line. Each page starts with a
line "===== page N =====". The last page is legislation.gov.uk's list of changes not yet applied
in this consolidation (for example, a regulation still to be inserted); it is kept as printed.

Lines are sorted by font size, which legislation.gov.uk uses consistently:
  10.4pt and over   operative text and headings     -> mlrs.txt
  8.5 to 10.4pt     annotations                     -> dropped
  under 8.5pt       running header and page number  -> dropped
The superscript markers that point to the annotations (about 6pt, or up to 8.4pt beside a large
heading; e.g. "F182", "M3") are dropped too. The square brackets that mark amended wording are
printed text and stay: "[FATF call for action country]"; a repealed passage shows as dots: "...".

test_extract.py checks that no text is lost or misplaced.
"""

import re
import sys
from collections import Counter
from pathlib import Path

import pdfplumber

HERE = Path(__file__).resolve().parent
PDF = HERE / "MLRs 2017.pdf"
OUT_TEXT = HERE.parent.parent / "extracted" / "mlrs.txt"
BODY_MIN = 10.4
FURNITURE_MAX = 8.5
SUPERSCRIPT_MAX = 7.0
PAGE_MARK = "===== page {} ====="
MARKER = re.compile(r"[FMCIEX]\d+")


def is_sup(w: dict) -> bool:
    """A superscript annotation marker: small type, or a marker-shaped word set smaller than 8.5pt."""
    return w["size"] < SUPERSCRIPT_MAX or (w["size"] < FURNITURE_MAX and bool(MARKER.fullmatch(w["text"])))


def _line_text(words: list[dict]) -> str:
    """Join a line's words, leaving out annotation markers: a space where the PDF has a gap (before or
    after a marker that is left out), but none after an opening bracket: "designated M1 for" ->
    "designated for", "[F1 “art" -> "[“art"."""
    out, prev, gap_seen = "", None, False
    for w in words:
        if prev is not None and w["x0"] - prev["x1"] > 1.0:
            gap_seen = True
        prev = w
        if is_sup(w):
            continue
        if gap_seen and out and not out.endswith("["):
            out += " "
        out += w["text"]
        gap_seen = False
    return out


def markers(words: list[dict]) -> str:
    """The annotation markers on a line, which _line_text leaves out."""
    return " ".join(w["text"] for w in words if is_sup(w))


def _rows(words: list[dict]) -> list[list[dict]]:
    """Group words into printed lines: full-size words by their baseline; then each superscript marker
    (which sits higher) joins the line it overlaps most, or makes a line of its own."""
    rows: list[list[dict]] = []
    for w in sorted((w for w in words if not is_sup(w)), key=lambda w: (w["bottom"], w["x0"])):
        if rows and abs(rows[-1][0]["bottom"] - w["bottom"]) < 2.5:
            rows[-1].append(w)
        else:
            rows.append([w])
    for w in (w for w in words if is_sup(w)):
        def overlap(r):
            return min(w["bottom"], max(x["bottom"] for x in r)) - max(w["top"], min(x["top"] for x in r))
        best = max(rows, key=overlap, default=None)
        if best is not None and overlap(best) > 0:
            best.append(w)
        else:
            rows.append([w])
    return rows


def read_pages(pdf_path: Path = PDF) -> list[list[dict]]:
    """Every page as a list of lines: {page, top, x0, size, kind, text, markers}; kind is body, note or
    furniture. The last page (legislation.gov.uk's list of outstanding changes) is all kind 'outstanding'."""
    pages = []
    with pdfplumber.open(pdf_path) as pdf:
        n = len(pdf.pages)
        for i, page in enumerate(pdf.pages, 1):
            words = page.extract_words(extra_attrs=["size"], x_tolerance=1.5, keep_blank_chars=False)
            rows = _rows(words)
            lines = []
            for r in sorted(rows, key=lambda r: min(w["top"] for w in r)):
                r.sort(key=lambda w: w["x0"])
                sizes = Counter()
                for w in r:
                    if not is_sup(w):
                        sizes[round(w["size"], 1)] += len(w["text"])
                size = sizes.most_common(1)[0][0] if sizes else BODY_MIN  # a line of markers only
                if i == n:
                    kind = "outstanding"
                elif size >= BODY_MIN:
                    kind = "body"
                elif size > FURNITURE_MAX:
                    kind = "note"
                else:
                    kind = "furniture"
                lines.append({"page": i, "top": round(min(w["top"] for w in r), 1), "x0": round(r[0]["x0"], 1),
                              "size": size, "kind": kind, "text": _line_text(r), "markers": markers(r)})
            pages.append(lines)
    return pages


def write(pages: list[list[dict]]) -> Path:
    text = []
    for k, lines in enumerate(pages, 1):
        text.append(PAGE_MARK.format(k))
        text += [l["text"] for l in lines if l["kind"] in ("body", "outstanding") and l["text"]]
    OUT_TEXT.parent.mkdir(exist_ok=True)
    OUT_TEXT.write_text("\n".join(text) + "\n")
    return OUT_TEXT


def main() -> None:
    pages = read_pages()
    t = write(pages)
    kinds = Counter(l["kind"] for lines in pages for l in lines)
    print(f"{len(pages)} pages; lines: {dict(kinds)}", file=sys.stderr)
    print(f"wrote {t.name}", file=sys.stderr)


if __name__ == "__main__":
    main()
