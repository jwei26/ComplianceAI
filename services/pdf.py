from __future__ import annotations

import re
import fitz  # PyMuPDF


def extract_pdf_text(path: str) -> list[dict]:
    """Extract text from each page of a PDF. Returns [{page: int, text: str}]."""
    doc = fitz.open(path)
    pages = []
    for i, page in enumerate(doc):
        text = page.get_text()
        pages.append({"page": i + 1, "text": text})
    doc.close()
    return pages


def extract_pdf_full_text(path: str) -> str:
    """Extract all text from a PDF as a single string."""
    pages = extract_pdf_text(path)
    return "\n\n".join(p["text"] for p in pages)


def extract_policy_code_from_filename(filename: str) -> str:
    """Extract policy code like 'GG.1508' or 'AA.1207a' from filename.
    Preserves letter suffixes (a/b/c) to distinguish sub-policies."""
    match = re.match(r'([A-Z]{2,3}\.\d+[a-z]?)', filename)
    if match:
        return match.group(1)
    # Fallback: use filename without extension
    return filename.rsplit('.', 1)[0][:20]
