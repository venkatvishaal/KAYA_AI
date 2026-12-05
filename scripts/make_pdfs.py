"""Render data/<project>/src/**/*.md into PDFs next to src/ (data/<project>/<sub>/<name>.pdf).

Markup: '# ' title, '## ' heading, '---page---' page break, everything else plain text.
Usage: python scripts/make_pdfs.py alpha
"""
import sys
from pathlib import Path

from fpdf import FPDF

ROOT = Path(__file__).resolve().parent.parent


def render(md: Path, out: Path) -> int:
    text = md.read_text(encoding="utf-8")
    text.encode("latin-1")  # core PDF fonts are latin-1 only; fail loudly on other characters
    pdf = FPDF(format="A4")
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()
    for line in text.splitlines():
        if line.strip() == "---page---":
            pdf.add_page()
            continue
        if line.startswith("# "):
            pdf.set_font("Helvetica", "B", 14)
            pdf.multi_cell(0, 8, line[2:], new_x="LMARGIN", new_y="NEXT")
        elif line.startswith("## "):
            pdf.set_font("Helvetica", "B", 11)
            pdf.multi_cell(0, 7, line[3:], new_x="LMARGIN", new_y="NEXT")
        else:
            pdf.set_font("Helvetica", "", 10)
            pdf.multi_cell(0, 5, line or " ", new_x="LMARGIN", new_y="NEXT")
    out.parent.mkdir(parents=True, exist_ok=True)
    pdf.output(str(out))
    return pdf.page_no()


def main(project: str) -> int:
    src = ROOT / "data" / project / "src"
    count = 0
    for md in sorted(src.rglob("*.md")):
        out = ROOT / "data" / project / md.relative_to(src).with_suffix(".pdf")
        pages = render(md, out)
        print(f"{out.relative_to(ROOT)}  ({pages} pages)")
        count += 1
    return 0 if count else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else "alpha"))
