"""찍은 PDF 의 글을 쪽마다 읽는다 — 출처가 그 쪽 아래에 찍혔는지 보는 데 쓴다."""

from __future__ import annotations


def pages_of(pdf: bytes) -> list[str]:
    """쪽마다 빈칸을 뺀 글."""
    import pymupdf

    with pymupdf.open(stream=pdf, filetype="pdf") as doc:
        return ["".join(page.get_text().split()) for page in doc]
