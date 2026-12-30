"""만든 연구보고서 한글 파일을 우리 렌더러와 따로 읽는 시험 도구 (ADR 0138)."""

import io
import zipfile

import defusedxml.ElementTree as DET

from rra.adapters.rendering.final_report_hwpx import FinalReportHwpxRenderer
from rra.domain.models.final_report import Chapter, FinalReport, Section
from rra.domain.rules.report_layout import number

HP = "{http://www.hancom.co.kr/hwpml/2011/paragraph}"
HC = "{http://www.hancom.co.kr/hwpml/2011/core}"
HH = "{http://www.hancom.co.kr/hwpml/2011/head}"


class File:
    """만든 파일을 우리 코드와 따로 읽는다."""

    def __init__(self, data: bytes):
        self.zip = zipfile.ZipFile(io.BytesIO(data))
        self.names = self.zip.namelist()
        self.header = DET.fromstring(self.zip.read("Contents/header.xml"))
        count = sum(n.startswith("Contents/section") for n in self.names)
        self.sections = [
            DET.fromstring(self.zip.read(f"Contents/section{i}.xml")) for i in range(count)
        ]
        self.paras = {p.get("id"): p for p in self.header.iter(f"{HH}paraPr")}
        self.chars = {c.get("id"): c for c in self.header.iter(f"{HH}charPr")}
        self.styles = {s.get("id"): s for s in self.header.iter(f"{HH}style")}

    def all(self, tag: str) -> list:
        return [e for s in self.sections for e in s.iter(f"{HP}{tag}")]

    def find(self, text: str):
        """글이 같은 단락 (차례의 줄은 뺀다)."""
        for p in self.all("p"):
            nested = p.find(f".//{HP}p") is not None  # 표·그림을 담은 단락이 아니라 그 안의 단락
            if words(p) == text and not nested and p.find(f".//{HP}tab") is None:
                return p
        raise AssertionError(f"없음: {text}")

    def outline(self, p) -> int:
        heading = self.paras[p.get("paraPrIDRef")].find(f"{HH}heading")
        return int(heading.get("level")) + 1 if heading.get("type") == "OUTLINE" else 0

    def char(self, p):
        run = next(r for r in p.findall(f"{HP}run") if r.find(f"{HP}t") is not None)
        return self.chars[run.get("charPrIDRef")]

    def font(self, char) -> str:
        face = char.find(f"{HH}fontRef").get("hangul")
        group = self.header.find(f".//{HH}fontface[@lang='HANGUL']")
        return next(f.get("face") for f in group if f.get("id") == face)

    def spacing(self, p) -> str:
        return next(self.paras[p.get("paraPrIDRef")].iter(f"{HH}lineSpacing")).get("value")


def words(node) -> str:
    out = []
    for t in node.iter(f"{HP}t"):
        out.append("".join(t.itertext()))
    return "".join(out)


def toc_rows(section) -> list[tuple[str, str]]:
    return [
        (t.text or "", t.find(f"{HP}tab").tail or "")
        for t in section.iter(f"{HP}t")
        if t.find(f"{HP}tab") is not None
    ]


def report_of(*blocks, **more) -> FinalReport:
    chapter = Chapter(id="c1", title="서론", sections=[Section(id="s1", blocks=list(blocks))])
    return FinalReport(chapters=[chapter], **more)


def render(cfg, report, images=None):
    out = FinalReportHwpxRenderer().render(report, cfg, number(report, cfg), images or {})
    return File(out.data), {n.code: n for n in out.notices}
