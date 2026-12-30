"""크로미움 없이 도는 인쇄 (ADR 0147) — 가짜 모드와 시험. 글 없는 빈 PDF 를 쪽 수만큼 만든다."""

from __future__ import annotations

from rra.application.ports.periodical_print import Printed, PrintFailed

_PAGE = 'class="p'


class FakePeriodicalPrinter:
    """`overflows` 를 주면 그대로 돌려준다 — 넘침 안내의 시험."""

    def __init__(self, printed: Printed | None = None):
        self._printed = printed

    async def pdf(self, html: str) -> Printed:
        if self._printed is not None:
            return self._printed
        count = html.count(f"<section {_PAGE}")
        if not count:
            raise PrintFailed("찍을 쪽이 없습니다.")
        return Printed(_blank(count))


def _blank(pages: int) -> bytes:
    """A4 빈 쪽 `pages` 장 — 라이브러리 없이 적는다."""
    kids = " ".join(f"{n + 3} 0 R" for n in range(pages))
    objects = ["<</Type/Catalog/Pages 2 0 R>>", f"<</Type/Pages/Count {pages}/Kids[{kids}]>>"]
    objects += ["<</Type/Page/Parent 2 0 R/MediaBox[0 0 594.96 841.92]>>"] * pages
    out, at = b"%PDF-1.4\n", []
    for n, body in enumerate(objects, 1):
        at.append(len(out))
        out += f"{n} 0 obj{body}endobj\n".encode()
    table = "".join(f"{x:010d} 00000 n \n" for x in at)
    tail = f"trailer<</Size {len(at) + 1}/Root 1 0 R>>\nstartxref\n{len(out)}\n%%EOF\n"
    return out + f"xref\n0 {len(at) + 1}\n0000000000 65535 f \n{table}{tail}".encode()
