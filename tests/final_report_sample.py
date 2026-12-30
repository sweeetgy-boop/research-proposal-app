"""지어낸 연구보고서 (ADR 0138) — 과제·기관·사람·수치 모두 실제가 아니다.

`sample()` 가 60쪽쯤 된다. 견본 파일 만들기:
`python -m tests.final_report_sample <저장할 파일.hwpx>`.
"""

from __future__ import annotations

import hashlib
import io
import sys
from pathlib import Path

import yaml
from PIL import Image, ImageDraw

from rra.domain.models.final_report import (
    Advisor,
    Appendix,
    Block,
    Chapter,
    FigureBlock,
    FinalReport,
    Front,
    Paragraph,
    Participation,
    Ref,
    Reference,
    ReportCell,
    ReportSummary,
    Researcher,
    Section,
    TableBlock,
)
from rra.domain.models.final_report_settings import FinalReportSettings, ReportLayout

CONFIG = Path(__file__).parents[1] / "config" / "final_report.yaml"
_TOPICS = ("점검 기록", "기준 정비", "교육 과정", "장비 배치", "이력 관리", "현장 조사",
           "비용 분석")  # fmt: skip
_LINES = (
    "가상역 구간의 {t} 업무는 해마다 같은 차례로 되풀이되며, 담당자가 바뀌어도 앞의 기록을 이어 "
    "볼 수 있어야 한다. 이 절에서는 지어낸 예시 자료로 그 흐름을 정리한다.",
    "먼저 {t}의 범위를 정하고, 다음으로 기록하는 항목과 주기를 견주었다. 항목이 많을수록 "
    "자세하지만 적는 데 걸리는 시간이 늘어나므로, 현장에서 실제로 쓰는 항목만 남기는 편이 낫다.",
    "조사한 세 곳의 예시에서 {t} 방식은 서로 달랐다. 한 곳은 종이에 적고, 한 곳은 표 계산 파일을 "
    "쓰며, 나머지 한 곳은 화면에서 바로 적는다. 방식이 다르면 자료를 모아 견주기 어렵다.",
)


def layout() -> ReportLayout:
    raw = yaml.safe_load(CONFIG.read_text("utf-8"))
    return FinalReportSettings.model_validate(raw).layout


def picture(n: int, size: tuple[int, int] = (900, 480), kind: str = "PNG") -> bytes:
    image = Image.new("RGB", size, "#FFFFFF")
    draw = ImageDraw.Draw(image)
    for i in range(6):
        high = 60 + (n * 37 + i * 53) % 300
        draw.rectangle((90 + i * 130, 420 - high, 170 + i * 130, 420), fill="#5B7FB5")
    draw.line((60, 420, 860, 420), fill="#000000", width=3)
    out = io.BytesIO()
    image.save(out, kind)
    return out.getvalue()


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _cell(text: str, **more: object) -> ReportCell:
    return ReportCell(text=text, **more)  # type: ignore[arg-type]


def _table(key: str, topic: str, rows: int) -> TableBlock:
    head = [
        [_cell("구분", header=True, rowspan=2), _cell("예시 구간", header=True, colspan=2),
         _cell("비고", header=True, rowspan=2)],
        [_cell("앞", header=True), _cell("뒤", header=True)],
    ]  # fmt: skip
    body = [
        [_cell(f"항목 {r}", align="left"), _cell(f"{r * 3}건"), _cell(f"{r * 2}건"),
         _cell("예시 값\n(지어냄)")]
        for r in range(1, rows + 1)
    ]  # fmt: skip
    return TableBlock(
        id=key, title=f"{topic} 예시", rows=head + body, notes=["주 : 지어낸 값이다."],
        refs=[Ref(source="src1", block="b1", page=12)],
    )  # fmt: skip


def sample(chapters: int = 5) -> tuple[FinalReport, dict[str, bytes]]:
    images: dict[str, bytes] = {}
    made: list[Chapter] = []
    for c in range(1, chapters + 1):
        sections: list[Section] = []
        for s in range(1, 5):
            topic = _TOPICS[(c + s) % len(_TOPICS)]
            key = f"c{c}s{s}"
            data = picture(c * 10 + s)
            images[sha(data)] = data
            blocks: list[Block] = [
                Paragraph(id=f"{key}p1", text=f"{_LINES[0].format(t=topic)} "
                          f"{{{{표:{key}t}}}}과 {{{{그림:{key}f}}}}에 옮겼다.", bold=[topic]),
                Paragraph(id=f"{key}p2", text=_LINES[1].format(t=topic)),
                _table(f"{key}t", topic, 3 + (c + s) % 4 * (12 if s == 4 else 1)),
                Paragraph(id=f"{key}p3", text=_LINES[2].format(t=topic)),
                FigureBlock(id=f"{key}f", title=f"{topic} 흐름", image=sha(data), width_mm=130,
                            height_mm=69.3),
                Paragraph(id=f"{key}p4", quote=True, refs=[Ref(source="src2", block="b", page=7)],
                          text="예시 자료는 “기록은 다음 사람이 읽을 수 있어야 한다”고 적었다."),
            ]  # fmt: skip
            sections.append(Section(id=key, title=f"{topic}의 현황", blocks=blocks))
            for level, name in ((2, "살펴본 범위"), (3, "항목"), (4, "주기"), (5, "예외")):
                text = _LINES[level % 3].format(t=topic)
                sections.append(
                    Section(
                        id=f"{key}l{level}",
                        title=f"{topic} {name}",
                        level=level,
                        blocks=[Paragraph(id=f"{key}l{level}p", text=text)],
                    )
                )
        title = "서론" if c == 1 else "결론" if c == chapters else f"{_TOPICS[c % 7]} 분석"
        made.append(Chapter(id=f"c{c}", title=title, sections=sections, status="written"))
    summary = {
        k: [Paragraph(id=f"sum-{k}", text=_LINES[i % 3].format(t="점검 기록"))]
        for i, k in enumerate(("title", "period", "purpose", "content", "result"))
    }
    summary["title"][0] = Paragraph(id="sum-title", text="가상역 점검 기록을 잇는 방법")
    summary["period"][0] = Paragraph(id="sum-period", text="2030. 1. ~ 2030. 12. (12개월)")
    front = Front(
        title="가상역 점검 기록을 잇는 방법에 관한 예시 연구",
        title_en="A Made-up Sample Report", period="2030. 1. ~ 2030. 12.", year="2030. 12.",
        department="예시연구처",
        registration_no="00-0000000-000000-01", publisher="예시기관장",
        publish_date="2030. 12. 31.",
        organization="예시기관",
        submit_date="2030년 12월 31일",
        researchers=[Researcher(role="연구과제책임자", rank="연구원", affiliation="예시연구처",
                                name="가나다"),
                     Researcher(role="참여연구원", affiliation="예시연구처", name="라마바")],
        advisors=[Advisor(organization="예시대학교", name="사아자")],
        participation=[Participation(name="가나다", part="연구 총괄")],
        bibliographic={"keywords": "점검, 기록, 예시"},
    )  # fmt: skip
    data = picture(99, (400, 1200), "JPEG")
    images[sha(data)] = data
    appendix = Appendix(id="a1", title="조사 양식", blocks=[
        Paragraph(id="a1p", text="{{표:a1t}} 은 조사에 쓴 양식이다."),
        _table("a1t", "조사 양식", 40),
        FigureBlock(id="a1f", title="조사 차례", image=sha(data), width_mm=100, height_mm=300),
    ])  # fmt: skip
    report = FinalReport(
        front=front, summary=ReportSummary(**summary), chapters=made, appendices=[appendix],
        references=[
            Reference(id="r1", text="Sample, A Made-up Handbook, 2029", source_id="src2",
                      lang="en"),
            Reference(id="r2", text="지어낸 자료집, 예시기관, 2028", source_id="src1"),
        ],
        practical=[Paragraph(id="pr1", text="예시 기록 양식을 가상역에 먼저 써 본다.")],
    )  # fmt: skip
    return report, images


if __name__ == "__main__":
    from rra.adapters.rendering.final_report_hwpx import FinalReportHwpxRenderer
    from rra.domain.rules.report_layout import number

    shaped = layout()
    paper, pictures = sample()
    result = FinalReportHwpxRenderer().render(paper, shaped, number(paper, shaped), pictures)
    Path(sys.argv[1]).write_bytes(result.data)
    for line in result.notices:
        print(line.code, line.message)
