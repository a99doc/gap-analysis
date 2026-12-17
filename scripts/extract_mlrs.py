"""Extract the MLRs 2017 (legislation.gov.uk consolidated PDF) to clean text.

Lines are classified by font size, which legislation.gov.uk uses consistently:
  >= 10.5pt  operative text and headings        -> MLRs_2017.txt
  9-10pt     annotations (Textual Amendments,   -> MLRs_2017_annotations.txt
             Marginal Citations, Modifications)
  8pt        running page header, page numbers  -> dropped

Inline amendment markers in the body (e.g. "[F1 ...]", "F3...", "M2") are retained so the
text can be traced to its annotation.

Outputs (in source/):
  MLRs_2017_raw.txt          verbatim per-page extraction (for debugging)
  MLRs_2017.txt              body text
  MLRs_2017_annotations.txt  annotation text, plus the final "outstanding changes" page
"""

import sys
from collections import Counter
from pathlib import Path

import pdfplumber

ROOT = Path(__file__).resolve().parent.parent
PDF = ROOT / "MLRs 2017.pdf"
OUT = ROOT / "source"

BODY_MIN_SIZE = 10.4
FURNITURE_MAX_SIZE = 8.5


def line_size(line: dict) -> float:
    """Dominant font size of a line, weighted by character count.

    Superscript amendment markers (F12, M3) are set at ~6.3pt and are ignored; a line made only
    of markers and punctuation is treated as body text.
    """
    sizes = Counter(
        round(ch["size"], 1) for ch in line["chars"] if ch["text"].strip() and ch["size"] >= 7
    )
    return sizes.most_common(1)[0][0] if sizes else BODY_MIN_SIZE


def main() -> None:
    OUT.mkdir(exist_ok=True)
    raw_pages, body, notes, outstanding = [], [], [], ""
    size_counts: Counter = Counter()

    with pdfplumber.open(PDF) as pdf:
        n = len(pdf.pages)
        for i, page in enumerate(pdf.pages, 1):
            raw_pages.append(f"\n===== PAGE {i} =====\n{page.extract_text() or ''}")
            if i == n:
                # Final page: legislation.gov.uk's list of changes not yet applied
                outstanding = page.extract_text() or ""
                continue
            for line in page.extract_text_lines():
                size = line_size(line)
                size_counts[size] += 1
                text = line["text"]
                if size <= FURNITURE_MAX_SIZE:
                    continue
                if size >= BODY_MIN_SIZE:
                    body.append(text)
                else:
                    if text.strip() in {
                        "Textual Amendments",
                        "Marginal Citations",
                        "Modifications etc. (not altering text)",
                        "Commencement Information",
                        "Editorial Information",
                    }:
                        notes.append("")
                    notes.append(text)

    (OUT / "MLRs_2017_raw.txt").write_text("".join(raw_pages))
    (OUT / "MLRs_2017.txt").write_text("\n".join(body).strip() + "\n")
    (OUT / "MLRs_2017_annotations.txt").write_text(
        "\n".join(notes).strip()
        + "\n\n===== OUTSTANDING CHANGES (not yet applied in this consolidation) =====\n"
        + outstanding
        + "\n"
    )
    print(f"body lines: {len(body)}, annotation lines: {len(notes)}", file=sys.stderr)
    print(f"line counts by font size: {sorted(size_counts.items())}", file=sys.stderr)


if __name__ == "__main__":
    main()
