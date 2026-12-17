"""Extract the text of JMLSG Guidance Part I from its PDF.

  python3 sources/jmlsg_part1/extract.py

Reads "JMLSG Part 1.pdf" in this folder and writes extracted/jmlsg_part1.txt (at the top of the
repository): the guidance as printed, line by line, with its margin notes and footnotes. Each page
starts with a line "===== page N =====".

How the page is read
  * Body text is 11pt. Paragraph numbers ("5.5.24") sit in a column left of the text; a line that
    starts a paragraph reads "5.5.24 The nature and scope ...".
  * Margin notes are the small (8 to 10pt), upright text in the left margin, beside numbered
    paragraphs, that cites the law or document behind a paragraph ("Regulation 35(1), (5)",
    "SYSC 6.3.9 R"). Each printed line of a margin note is written on its own line,
    "[margin] Regulation 35(1), (5)", just before the body line it sits beside.
  * Footnotes are the small text at the foot of a page that starts with its number; they stay at the
    foot of their page. In the body a footnote reference reads "[^26]". The footnote itself starts
    "[^26]: ", and its further lines are indented four spaces (no other line is indented).
  * Parts of a line separated by a wide gap (table cells, a contents entry and its paragraph range)
    are joined with " | "; a paragraph number, bullet or list label and its text, with a space.
  * Word breaks: the PDF has no space characters, and the gaps between letters overlap with the gaps
    between words. A gap ends a word if it is wider than 3pt, or wider than 1pt and pdfium (an
    independent PDF reader) also puts a space there.

test_extract.py checks that no text is lost or misplaced.
"""

import difflib
import re
import sys
from collections import Counter
from pathlib import Path

import pdfplumber
import pypdfium2 as pdfium

HERE = Path(__file__).resolve().parent
PDF = HERE / "JMLSG Part 1.pdf"
OUT_TEXT = HERE.parent.parent / "extracted" / "jmlsg_part1.txt"
FOOTNOTE = "[^{}]: "
FOOTNOTE_MORE = "    "
PAGE_MARK = "===== page {} ====="
MARGIN = "[margin] "
CELL = " | "
GAP_MIN = 1.0          # pt; a narrower gap never ends a word
GAP_MAX = 3.0          # pt; a wider gap always does
SEGMENT_GAP = 12.0     # pt; a wider gap may separate parts of a line (see segments_of)
WIDE_GAP = 30.0        # pt; a wider gap always does
FOOT_X = 78.0         # pt; footnotes start at the left edge, x = 72 to 75
SUP_MAX = 8.5          # pt; superscript footnote references are 6 to 8pt
SMALL_MAX = 10.2       # pt; margin notes and footnotes are 8 to 10pt, body text 11pt
FN_NO = re.compile(r"\d+[A-Z]?")   # a footnote number: 22, 22A
PARA_NO = re.compile(r"^\d+(\.\d+)*[A-Z]*\.?$")
AFTER_SUP_SPACE = re.compile(r"[\w“‘(\[]")   # after a superscript, a word takes a space; punctuation does not
LEADER = re.compile(r"^(➢|▪|•|o|-|–|\*|\(?[a-z]{1,3}\)|\(?[ivx]+\)|\(?\d{1,2}\))$")


def is_sup(w: dict) -> bool:
    """A superscript: a footnote number or an ordinal ending ('th') set small."""
    return w["size"] < SUP_MAX and bool(FN_NO.fullmatch(w["text"]) or w["text"] in ("st", "nd", "rd", "th"))


def small(w: dict) -> bool:
    return w["size"] <= SMALL_MAX


def styled(w: dict) -> bool:
    f = w["fontname"]
    return "Bold" in f or "Italic" in f or f.endswith(("-It", ",Italic"))


def pdfium_spaces(chars: list[dict], text: str) -> dict[int, bool]:
    """For each character (by its index in chars), whether pdfium's text has a space or line break before it."""
    ours = [(k, c["text"]) for k, c in enumerate(chars) if c["text"].strip()]
    theirs, space = [], False
    for ch in text:
        if ch.isspace():
            space = True
            continue
        theirs.append(("-" if ch == "\ufffe" else ch, space))  # U+FFFE: pdfium's line-end hyphen
        space = False
    sm = difflib.SequenceMatcher(None, [t for _, t in ours], [t for t, _ in theirs], autojunk=False)
    flags = {}
    for a, b, n in sm.get_matching_blocks():
        for d in range(n):
            flags[ours[a + d][0]] = theirs[b + d][1]
    return flags


def words_of(page, pdfium_text: str) -> list[dict]:
    """The page's words: pdfplumber splits at every gap over 1pt; pieces are joined again where they sit
    side by side on one line, at most 3pt apart, and pdfium sees no space between them (or, where
    pdfium's text cannot be matched, at most 1.5pt apart)."""
    index = {id(c): k for k, c in enumerate(page.chars)}
    spaces = pdfium_spaces(page.chars, pdfium_text)
    pieces = page.extract_words(x_tolerance=GAP_MIN, extra_attrs=["fontname", "size"], return_chars=True)

    def joins(a: dict, b: dict) -> float | None:
        """The gap from a to b if b continues a's word, else None. Pieces of one word can differ a little
        in size and baseline (two embedded copies of a font); a superscript joins only a number."""
        mixed = (a["size"] < SUP_MAX) != (b["size"] < SUP_MAX)
        if (mixed and not (a["text"].isdigit() and b["text"].isdigit())) or abs(a["size"] - b["size"]) > 1.5:
            return None
        if abs(a["bottom"] - b["bottom"]) >= 0.25 * max(a["size"], b["size"]):
            return None
        gap = b["x0"] - a["x1"]
        space = spaces.get(index.get(id(b["chars"][0]), -1))
        if -1 <= gap <= GAP_MAX and (space is False or (space is None and gap <= 1.5)):
            return gap
        return None

    # each piece's successor: the nearest piece that continues it, if no nearer piece claims that one
    links = []
    for i, a in enumerate(pieces):
        for j, b in enumerate(pieces):
            if i != j and (gap := joins(a, b)) is not None:
                links.append((abs(gap), i, j))
    nxt, has_prev = {}, set()
    for _, i, j in sorted(links):
        if i not in nxt and j not in has_prev:
            nxt[i] = j
            has_prev.add(j)

    out = []
    for i, w in enumerate(pieces):
        if i in has_prev:
            continue
        word = {k: w[k] for k in ("text", "x0", "x1", "top", "bottom", "fontname", "size")}
        seen = {i}
        while i in nxt and nxt[i] not in seen:
            i = nxt[i]
            seen.add(i)
            word["text"] += pieces[i]["text"]
            word["x1"] = pieces[i]["x1"]
        out.append(word)
    return out


def rows_of(words: list[dict]) -> list[list[dict]]:
    """Group words into printed lines by baseline. A superscript joins the line holding the word it
    follows, or else the line it overlaps most."""
    rows: list[list[dict]] = []
    for w in sorted((w for w in words if not is_sup(w)), key=lambda w: (w["bottom"], w["x0"])):
        if rows and w["bottom"] - rows[-1][-1]["bottom"] < 2.5:  # within 2.5pt of the line's lowest word so far
            rows[-1].append(w)
        else:
            rows.append([w])
    for w in (w for w in words if is_sup(w)):
        def overlap(r):
            return min(w["bottom"], max(x["bottom"] for x in r)) - max(w["top"], min(x["top"] for x in r))
        def follows(r):
            return any(-1 <= w["x0"] - x["x1"] <= GAP_MAX for x in r)
        near = [r for r in rows if overlap(r) > 0]
        if near:
            max(near, key=lambda r: (follows(r), overlap(r))).append(w)
        else:
            rows.append([w])
    for r in rows:
        r.sort(key=lambda w: w["x0"])
    return sorted(rows, key=lambda r: min(w["top"] for w in r))


def segments_of(row: list[dict]) -> list[list[dict]]:
    """Parts of a printed line: split where small type meets body type, and at a wide gap. A gap is
    wide if it is over 30pt, or over 12pt and well over the line's other gaps: a justified line can be
    stretched to 14pt between every word, but a gap between table cells stands out from the rest.
    Small type within body type ("(*)") is a new part only across a gap wider than a word break.
    A sentence ends with a double space, so a gap after one counts half."""
    gaps = [b["x0"] - a["x1"] for a, b in zip(row, row[1:]) if not (is_sup(a) or is_sup(b))]

    def wide(gap: float) -> bool:
        if gap > WIDE_GAP:
            return True
        if gap <= SEGMENT_GAP:
            return False
        others = sorted(gaps)
        others.remove(min(others, key=lambda g: abs(g - gap)))
        return not others or gap > 2.5 * others[len(others) // 2]

    segs: list[list[dict]] = [[row[0]]]
    for w in row[1:]:
        last = segs[-1][-1]
        gap = w["x0"] - last["x1"]
        class_change = not is_sup(w) and not is_sup(last) and small(w) != small(last) and gap > 6
        if last["text"].endswith((".", "?", "!", ":", ";")):
            gap /= 2
        if class_change or wide(gap):
            segs.append([w])
        else:
            segs[-1].append(w)
    return segs


def seg_text(seg: list[dict], footnote_start: bool = False) -> str:
    s = ""
    for k, w in enumerate(seg):
        t = w["text"]
        if is_sup(w) and FN_NO.fullmatch(t):
            t = f"[^{t}]"
            s += (" " if s and footnote_start and k == 0 else "") + t
            continue
        after_sup = k and is_sup(seg[k - 1])
        if s and not is_sup(w) and (not after_sup or AFTER_SUP_SPACE.match(t)):
            s += " "
        s += t
    return s


def join(segs: list[list[dict]]) -> str:
    """A printed line as text: its parts joined by ' | ', except a number, bullet or label and its text."""
    parts = [seg_text(s) for s in segs]
    out = parts[0]
    for prev, part in zip(parts, parts[1:]):
        lead = (PARA_NO.match(prev) or LEADER.match(prev)) and " " not in prev
        out += (" " if lead else CELL) + part
    return out


def read_pages(pdf_path: Path = PDF) -> list[dict]:
    """Every page as {page, lines: [{kind, top, text}], footnotes: [text]}; kind is body or margin."""
    out = []
    doc = pdfium.PdfDocument(str(pdf_path))
    with pdfplumber.open(pdf_path) as pdf:
        for i, page in enumerate(pdf.pages, 1):
            words = words_of(page, doc[i - 1].get_textpage().get_text_range())
            rows = rows_of(words)

            # footnotes: from the first line that starts with a number at the left edge, if every line
            # from there to the foot of the page is small type
            foot_at = None
            for k, r in enumerate(rows):
                first = r[0]
                if (FN_NO.fullmatch(first["text"]) and small(first) and first["x0"] < FOOT_X
                        and all(small(w) for rr in rows[k:] for w in rr)):
                    foot_at = k
                    break
            body_rows = rows[:foot_at] if foot_at is not None else rows
            foot_rows = rows[foot_at:] if foot_at is not None else []

            # margin notes: on a page with numbered paragraphs, the small upright parts of lines that
            # end left of the paragraph-number column (whose right-most start is a short number's)
            firsts = [next((w for w in r if not small(w)), None) for r in body_rows]
            para_x = [w["x0"] for w in firsts
                      if w and 120 < w["x0"] < 200 and PARA_NO.match(w["text"]) and "." in w["text"]]
            limit = max(para_x) - 2 if para_x else None
            lines = []
            for r in body_rows:
                segs = segments_of(r)
                margin = [s for s in segs if limit is not None and s[0]["x0"] < 140 and s[-1]["x1"] < limit
                          and all(is_sup(w) or (SUP_MAX - 1 <= w["size"] <= SMALL_MAX and not styled(w)) for w in s)
                          and not all(is_sup(w) for w in s)]
                body = [s for s in segs if s not in margin]
                top = min(w["top"] for w in r)
                lines += [{"kind": "margin", "top": top, "text": seg_text(s)} for s in margin]
                if body:
                    lines.append({"kind": "body", "top": top, "text": join(body)})

            footnotes = []
            for r in foot_rows:
                text = join(segments_of(r))
                if FN_NO.fullmatch(r[0]["text"]) and r[0]["x0"] < FOOT_X:
                    m = re.match(r"^(?:\[\^)?(\d+[A-Z]?)\]?\s*", text)
                    text = FOOTNOTE.format(m.group(1)) + text[m.end():]
                else:
                    text = FOOTNOTE_MORE + text
                footnotes.append(text)
            out.append({"page": i, "lines": lines, "footnotes": footnotes})
    return out


def write(pages: list[dict]) -> Path:
    text = []
    for p in pages:
        text.append(PAGE_MARK.format(p["page"]))
        text += [(MARGIN if l["kind"] == "margin" else "") + l["text"] for l in p["lines"]]
        text += p["footnotes"]
    OUT_TEXT.parent.mkdir(exist_ok=True)
    OUT_TEXT.write_text("\n".join(text) + "\n")
    return OUT_TEXT


def main() -> None:
    pages = read_pages()
    t = write(pages)
    kinds = Counter(l["kind"] for p in pages for l in p["lines"])
    print(f"{len(pages)} pages; lines: {dict(kinds)}, footnote lines: {sum(len(p['footnotes']) for p in pages)}",
          file=sys.stderr)
    print(f"wrote {t.name}", file=sys.stderr)


if __name__ == "__main__":
    main()
