"""Check the JMLSG Part I text extraction (run extract.py first).

  python3 sources/jmlsg_part1/test_extract.py        exit code 1 if any check fails

1. PDF reading: on every page, the characters pdfplumber reads are the same as those an independent
   reader (pdfium) reads.
2. Nothing lost or duplicated: on every page, the characters in jmlsg_part1.txt (less the
   extractor's own markup: "[margin] ", "[^n]", "[^n]: ", " | ") are exactly the characters on the page.
3. Word breaks: between every two characters, the output has a word break exactly where pdfium
   does. Not compared: either side of a bullet (pdfium glues a bullet to the next word) or of a
   footnote reference (pdfium is inconsistent there: "Sanctions1 ,", "account 19 ."), and the
   places listed in PDFIUM_ERRORS.
4. Order: paragraph numbers in the chapters (1.1 ... 8.34) run in order, so lines were not read out
   of order. A paragraph number is a number at the start of a line followed by a capital letter or
   an opening quote; that leaves out cross-references that happen to start a line ("5.3.51 and
   5.3.52"). Annexes have their own numbering and are skipped.
5. Margin notes (for review, not a failure): notes that do not start like a citation (Regulation
   35(1), SYSC 6.3.9 R, POCA s 330, ...) are listed, as they could be body text taken for a note.
   On 2026-12-17 all 34 listed were real notes: document titles, and the later lines of notes
   that are split around a body line.
"""

import difflib

import re
import sys
from collections import Counter
from pathlib import Path

import pdfplumber
import pypdfium2 as pdfium

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from extract import CELL, MARGIN, OUT_TEXT, PAGE_MARK, PDF  # noqa: E402

BULLETS = "➢▪•"
# word breaks pdfium gets wrong, as (page, the word as printed)
PDFIUM_ERRORS = {(4, "publicly")}


def by_page(path: Path) -> dict[int, list[str]]:
    out: dict[int, list[str]] = {}
    page = None
    marker = re.compile("^" + re.escape(PAGE_MARK).replace(r"\{\}", r"(\d+)") + "$")
    for line in path.read_text().splitlines():
        m = marker.match(line)
        if m:
            page = int(m.group(1))
            out.setdefault(page, [])
        elif page is not None:
            out[page].append(line)
    return out


def plain(line: str) -> str:
    """A line without the margin-note prefix, the colon after a footnote's number, or ' | '."""
    if line.startswith(MARGIN):
        line = line[len(MARGIN):]
    line = re.sub(r"^\[\^(\d+[A-Z]?)\]: ", r"[^\1] ", line)
    return line.replace(CELL, " ")


def unmark(line: str) -> str:
    """A line of the text as printed: without the extractor's markup."""
    return re.sub(r"\[\^(\d+[A-Z]?)\]", r"\1", plain(line))


def chars(s: str) -> Counter:
    return Counter(ch for ch in s if ch.strip())


def ours_seq(lines: list[str]) -> list[tuple[str, bool, bool]]:
    """Our page as (character, word break before it, exempt), with the markup taken out; a footnote
    reference's digits and a bullet are exempt."""
    out, brk = [], True
    for line in lines:
        for part in re.split(r"(\[\^\d+[A-Z]?\])", plain(line)):
            ref = part.startswith("[^")
            for ch in (part[2:-1] if ref else part):
                if ch.isspace():
                    brk = True
                    continue
                out.append((ch, brk, ref or ch in BULLETS))
                brk = False
        brk = True
    return out


def pdfium_seq(raw: str) -> list[tuple[str, bool]]:
    """pdfium's page as (character, word break before it); U+FFFE is a hyphen at a line end."""
    out, brk = [], True
    for ch in raw:
        if ch.isspace():
            brk = True
        elif ch == "\ufffe":
            out.append(("-", brk))
            brk = True
        else:
            out.append((ch, brk))
            brk = False
    return out


def break_mismatches(ours: list, theirs: list) -> list[str]:
    """Where the two disagree about a word break, between characters both read in the same order."""
    sm = difflib.SequenceMatcher(None, [c for c, _, _ in ours], [c for c, _ in theirs], autojunk=False)
    found = []
    for a, b, n in sm.get_matching_blocks():
        for d in range(1, n):
            k = a + d
            if ours[k][1] != theirs[b + d][1] and not (ours[k][2] or ours[k - 1][2]):
                lo = k - 1
                while lo > 0 and not ours[lo][1]:
                    lo -= 1
                hi = k + 1
                while hi < len(ours) and not ours[hi][1]:
                    hi += 1
                found.append("".join(c for c, _, _ in ours[lo:hi]))
    return found


def main() -> None:
    failures = 0
    text = by_page(OUT_TEXT)
    doc = pdfium.PdfDocument(str(PDF))
    bad1 = bad2 = bad3 = 0
    with pdfplumber.open(PDF) as pdf:
        if any(c["text"] == "|" for p in pdf.pages for c in p.chars):
            print("  2. the PDF itself contains '|': the ' | ' markup is ambiguous")
            failures += 1
        for i, page in enumerate(pdf.pages, 1):
            ours = "\n".join(unmark(l) for l in text.get(i, []))
            a = chars("".join(c["text"] for c in page.chars))
            raw = doc[i - 1].get_textpage().get_text_range()
            b = chars(raw.replace("\ufffe", "-"))  # pdfium's line-end hyphen
            if a != b:
                bad1 += 1
                print(f"  1. page {i}: pdfplumber only {dict(a - b)}, pdfium only {dict(b - a)}")
            c = chars(ours)
            if a != c:
                bad2 += 1
                print(f"  2. page {i}: missing from the output {dict(a - c)}, extra {dict(c - a)}")
            mism = [w for w in break_mismatches(ours_seq(text.get(i, [])), pdfium_seq(raw))
                    if (i, w) not in PDFIUM_ERRORS]
            if mism:
                bad3 += 1
                print(f"  3. page {i}: word breaks differ in {mism}")
    print(f"1. PDF reading, pdfplumber vs pdfium: {bad1} pages differ")
    print(f"2. nothing lost or duplicated: {bad2} pages differ")
    print(f"3. word breaks match pdfium: {bad3} pages differ")
    failures += bad1 + bad2 + bad3

    # 4. paragraph numbers in the chapters, in order
    nums, in_annex = [], False
    for i in sorted(text):
        for l in text[i]:
            if re.fullmatch(r"CHAPTER \d+", l):
                in_annex = False
            elif re.fullmatch(r"(ANNEX|Annex) \d+ ?- ?[IVX]+(/\d+)?", l):
                in_annex = True
            m = re.match(r"^(\d+)\.(\d+)([A-Z]*)(?:\.(\d+)([A-Z]*))? (?=[A-Z“‘])", l)
            if m and not in_annex:
                nums.append((i, m.group(0).strip(), (int(m.group(1)), int(m.group(2)), m.group(3),
                                                     int(m.group(4) or 0), m.group(5) or "")))
    out_of_order = [(a[1], b[1], f"p{b[0]}") for a, b in zip(nums, nums[1:]) if b[2] <= a[2]]
    print(f"4. order: {len(nums)} paragraph numbers ({nums[0][1]} .. {nums[-1][1]}); "
          f"{len(out_of_order)} out of order" + (f": {out_of_order[:15]}" if out_of_order else ""))
    failures += len(out_of_order)

    # 5. margin notes read as citations: join each note's lines (consecutive margin lines) first
    notes_found, cur = [], []
    for i in sorted(text):
        for l in text[i] + [""]:
            if l.startswith(MARGIN):
                cur.append(l[len(MARGIN):])
            elif cur:
                notes_found.append((i, " ".join(cur)))
                cur = []
    cite = re.compile(
        r"^(Regulations?|Regs?\.?|ML Regs?|MLR|SYSC|POCA|Proceeds|TA(CT)?\b|Terrorism|Counter|FSMA|Schedule|Sch\.?|"
        r"Art(icle)?s?|Part|Chapter|Section|ss?\.?|Directive|Funds|FATF|FCA|DEPP|COBS|PERG|FCG|FG\d|SUP|EG|"
        r"Criminal|Data|GDPR|DPA|UK GDPR|Companies|Sanctions|SAMLA|Policing|Crime|Serious|Insertion|Amendment|"
        r"Deletion|See|Revisions|HMT|HM Treasury|Home Office|NCA|The |[0-9(])")
    odd = [(i, n) for i, n in notes_found if not cite.match(n)]
    print(f"5. margin notes (for review): {len(notes_found)} notes; {len(odd)} do not start like a citation"
          + "".join(f"\n    p{i}: {n[:90]}" for i, n in odd))

    print("PASS" if not failures else f"FAIL ({failures})")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
