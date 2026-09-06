"""
Resume text extraction and structure detection.

Fixes three things that previously caused false "missing section" findings:

* DOCX tables are extracted. A skills matrix laid out in a table used to
  vanish entirely, after which the analyzer reported those skills as missing.
* Standard sections are detected from headings, so "not detected" can be
  stated precisely instead of the model guessing at document structure.
* No silent truncation. If a resume is long enough to need trimming for the
  prompt, the head AND tail are preserved and the trim is reported to the
  user rather than swallowed.
"""

from __future__ import annotations

import re
from io import BytesIO

import docx
import fitz  # PyMuPDF

# Generous ceiling (~6k tokens). Real resumes sit far below this; anything
# larger is trimmed from the middle, never from the end, and always reported.
MAX_ANALYSIS_CHARS = 24_000

# Canonical section -> heading patterns actually seen on developer resumes.
SECTION_PATTERNS: dict[str, str] = {
    "summary": r"(professional\s+)?(summary|profile|objective|about\s*me)",
    "experience": r"(work\s+|professional\s+|employment\s+)?(experience|history)|employment",
    "education": r"education(al\s+background)?|academic(s|\s+background)?|qualifications",
    "skills": r"(technical\s+|core\s+|key\s+)?(skills|competencies|proficiencies)|tech(nologies)?\s*(stack)?",
    "projects": r"(personal\s+|academic\s+|selected\s+)?projects?(\s+work)?|portfolio",
    "certifications": r"certification[s]?|licen[cs]e[s]?|courses?|training",
}

_SECTION_RES = {
    key: re.compile(rf"^\s*{pattern}\s*:?\s*$", re.I) for key, pattern in SECTION_PATTERNS.items()
}

_BULLET_PREFIX = re.compile(r"^\s*[-•▪◦*·–—]\s+")


def parse_pdf(file_bytes: bytes) -> str:
    doc = fitz.open(stream=file_bytes, filetype="pdf")
    try:
        pages = [page.get_text() for page in doc]
    finally:
        doc.close()
    return "\n".join(pages).strip()


def _iter_docx_blocks(document: "docx.document.Document"):
    """Yield paragraph text and table cell text.

    python-docx exposes tables separately from paragraphs; iterating only
    ``document.paragraphs`` silently drops every table, which is where many
    resumes put their skills and contact details.
    """
    for paragraph in document.paragraphs:
        if paragraph.text.strip():
            yield paragraph.text.strip()

    for table in document.tables:
        for row in table.rows:
            cells: list[str] = []
            for cell in row.cells:
                cell_text = " ".join(p.text.strip() for p in cell.paragraphs if p.text.strip())
                if cell_text and cell_text not in cells:  # merged cells repeat
                    cells.append(cell_text)
            if cells:
                yield " | ".join(cells)


def parse_docx(file_bytes: bytes) -> str:
    document = docx.Document(BytesIO(file_bytes))
    return "\n".join(_iter_docx_blocks(document)).strip()


def detect_sections(text: str) -> dict[str, dict]:
    """Find standard resume sections by heading line.

    Returns ``{canonical_key: {"heading": <line>, "line": <index>}}``. A key
    that is absent means the heading was not *recognised* — the content may
    still exist under a non-standard heading, which is why callers report
    "not detected" rather than "missing".
    """
    found: dict[str, dict] = {}
    lines = text.splitlines()

    for index, raw_line in enumerate(lines):
        line = raw_line.strip()
        if not line or len(line) > 60 or _BULLET_PREFIX.match(line):
            continue
        # Headings rarely end in sentence punctuation.
        if line.endswith((".", ",", ";")):
            continue

        cleaned = re.sub(r"^[^\w]+|[^\w]+$", "", line)
        for key, pattern in _SECTION_RES.items():
            if key in found:
                continue
            if pattern.match(cleaned):
                found[key] = {"heading": line, "line": index}
                break

    return found


def prepare_for_analysis(text: str) -> tuple[str, str | None]:
    """Return (text_for_prompt, truncation_note).

    Under the ceiling the complete text is returned. Over it, the head and the
    tail are both kept with an explicit marker in between, so trailing sections
    (commonly Education and Certifications) can never disappear and then be
    reported as absent. The note is surfaced to the user.
    """
    if len(text) <= MAX_ANALYSIS_CHARS:
        return text, None

    head_chars = int(MAX_ANALYSIS_CHARS * 0.6)
    tail_chars = MAX_ANALYSIS_CHARS - head_chars
    omitted = len(text) - MAX_ANALYSIS_CHARS
    marker = (
        f"\n\n[... {omitted} characters from the middle of this resume were omitted to fit "
        f"the analysis window. The beginning and the end of the document are both included "
        f"above and below. Do not treat the omitted span as absent content. ...]\n\n"
    )
    note = (
        f"This resume is unusually long ({len(text):,} characters). {omitted:,} characters "
        "from the middle were omitted from the AI analysis; the start and end were both "
        "analyzed, and all deterministic scores used the complete text."
    )
    return text[:head_chars] + marker + text[-tail_chars:], note


def parse_resume(file_bytes: bytes, content_type: str) -> dict:
    """Extract text and structure from an uploaded resume."""
    if content_type == "application/pdf":
        text = parse_pdf(file_bytes)
        source = "pdf"
    else:
        text = parse_docx(file_bytes)
        source = "docx"

    sections = detect_sections(text)
    return {
        "text": text,
        "source": source,
        "char_count": len(text),
        "word_count": len(text.split()),
        "sections": sections,
    }
