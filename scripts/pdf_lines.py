"""Read the legislation.gov.uk MLRs PDF into a list of body lines with layout features.

Each line carries:
  page, top          position
  text               text as printed, including superscript annotation markers (e.g. "[F184(f) ...")
  clean              text with superscript markers removed
  refs               superscript annotation markers on the line, in order (e.g. ["F184"])
  size               dominant font size (superscripts ignored)
  bold               share of bold characters
  x0                 left edge of the first non-bracket, non-superscript character
  label, label_x1    leading "(x)" label, if any, and the right edge of its closing ")"
  kind               "body" (>= 10.5pt), "note" (9-10pt annotations) or "furniture" (8pt header/footer)
"""

import re
from collections import Counter
from pathlib import Path

import pdfplumber

ROOT = Path(__file__).resolve().parent.parent
PDF = ROOT / "MLRs 2017.pdf"

SUPERSCRIPT_MAX = 7.0
BODY_MIN_SIZE = 10.4
FURNITURE_MAX_SIZE = 8.5
LABEL_RE = re.compile(r"^\(([0-9]+[A-Z]*|[a-z]{1,4}|[ivxl]+[a-z]?)\)")


def _features(line: dict, page_no: int) -> dict:
    chars = [c for c in line["chars"] if c["text"].strip()]
    normal = [c for c in chars if c["size"] >= SUPERSCRIPT_MAX]

    sizes = Counter(round(c["size"], 1) for c in normal)
    size = sizes.most_common(1)[0][0] if sizes else BODY_MIN_SIZE
    bold = sum("Bold" in c["fontname"] for c in normal) / len(normal) if normal else 0.0

    # Superscript runs, e.g. "F184", "M97"
    refs, run = [], ""
    for c in chars:
        if c["size"] < SUPERSCRIPT_MAX:
            run += c["text"]
        elif run:
            refs.append(run)
            run = ""
    if run:
        refs.append(run)

    clean = line["text"]
    for r in refs:
        clean = clean.replace(r, "", 1)

    # First "real" character (skip amendment brackets and superscripts)
    first = next((c for c in normal if c["text"] not in "[]"), None)
    x0 = first["x0"] if first else line["x0"]

    # Leading label, located in the character stream so we get the closing ")" position
    label, label_x1 = None, None
    stripped = clean.lstrip("[ ")
    m = LABEL_RE.match(stripped)
    if m:
        label = m.group(1)
        seq = [c for c in normal if c["text"] != "["]
        depth_text = ""
        for c in seq:
            depth_text += c["text"]
            if c["text"] == ")":
                label_x1 = c["x1"]
                break
            if len(depth_text) > 8:
                break

    return {
        "page": page_no,
        "top": round(line["top"], 1),
        "text": line["text"],
        "clean": clean,
        "refs": refs,
        "size": size,
        "bold": round(bold, 2),
        "x0": round(x0, 1),
        "label": label,
        "label_x1": round(label_x1, 1) if label_x1 else None,
        "kind": "furniture" if size <= FURNITURE_MAX_SIZE else "body" if size >= BODY_MIN_SIZE else "note",
    }


def _repair_hanging_labels(lines: list[dict]) -> list[dict]:
    """Fix a layout quirk in inserted provisions.

    Where an inserted provision begins "[F347(d) text", the PDF sets "[ text" on one line and the
    marker + label "F347(d)" slightly lower, so it is read as the start of the next line. Move the
    label (and its markers) back to the front of the line it belongs to.

    The same happens without the space ("[acquired an interest ..." followed by
    "F287(ii)continued to hold ..."): there the label line starts with a bare annotation marker,
    with no "[" of its own, which an inserted provision always has.
    """
    out: list[dict] = []
    i = 0
    while i < len(lines):
        cur = lines[i]
        nxt = lines[i + 1] if i + 1 < len(lines) else None
        if (
            nxt
            and cur["kind"] == "body"
            and nxt["kind"] == "body"
            and cur["page"] == nxt["page"]
            and nxt["label"]
            and (
                cur["clean"] == "["
                or cur["clean"].startswith("[ ")
                or (cur["clean"].startswith("[") and not cur["label"] and re.match(r"^[FMC]\d+\(", nxt["text"]))
            )
        ):
            m = LABEL_RE.match(nxt["clean"].lstrip("[ "))
            label_txt = m.group(0)
            rest_clean = nxt["clean"].lstrip("[ ")[len(label_txt):].strip()
            merged = dict(cur)
            merged["clean"] = "[" + label_txt + " " + cur["clean"][1:].strip()
            merged["text"] = "[" + "".join(nxt["refs"][:1]) + label_txt + " " + cur["clean"][1:].strip()
            merged["refs"] = nxt["refs"][:1] + cur["refs"]
            merged["label"], merged["label_x1"] = nxt["label"], nxt["label_x1"]
            merged["x0"] = nxt["x0"]
            merged["clean"] = merged["clean"].rstrip()
            out.append(merged)
            if rest_clean:
                rest = dict(nxt)
                rest["clean"] = rest_clean
                rest["text"] = rest_clean
                rest["refs"] = nxt["refs"][1:]
                rest["label"] = rest["label_x1"] = None
                # the rest of the label line continues at the text column of the bracketed line
                rest["x0"] = cur["x0"] if cur["clean"].strip() != "[" else (
                    132.0 if merged["label_x1"] and merged["label_x1"] < 135 else rest["x0"])
                out.append(rest)
            i += 2
            continue
        out.append(cur)
        i += 1
    return out


def read_lines(pdf_path: Path = PDF) -> tuple[list[dict], str]:
    """Return (lines, outstanding_changes_text). The final 'outstanding changes' page is returned apart."""
    lines: list[dict] = []
    with pdfplumber.open(pdf_path) as pdf:
        n = len(pdf.pages)
        outstanding = pdf.pages[-1].extract_text() or ""
        for i, page in enumerate(pdf.pages[:-1], 1):
            for line in page.extract_text_lines():
                lines.append(_features(line, i))
    return _repair_hanging_labels(lines), outstanding
