"""특허 문서 정리본 렌더러 (ADR 0104, `adapters/rendering/patent_draft.py`).

첫 줄은 "변리사 검토용 초안 — 출원 서류로 바로 쓰지 마십시오", 발명자·기여도 칸은 어떤 값이 와도
빈칸,
값은 XML escape 로만 들어가고 결과는 defusedxml 로 다시 파싱된다(보안 F), 세 문서 모두 같은 첫 줄.
글은 지어낸 것이다.
"""

from __future__ import annotations

import io
import re
import zipfile

import pytest

from rra.adapters.rendering.patent_draft import PatentDraftRenderer
from rra.application.ports.patent_renderer import PatentRendererPort
from rra.domain.models.patents import REVIEW_BANNER, DisclosureContent, PriorArtContent, SpecContent
from rra.domain.rules import patents as r


def texts(data: bytes) -> list[str]:
    z = zipfile.ZipFile(io.BytesIO(data))
    xml = "".join(
        z.read(n).decode()
        for n in sorted(z.namelist())
        if re.fullmatch(r"Contents/section\d+\.xml", n)
    )
    return re.findall(r"<hp:t>([^<]*)</hp:t>", xml)


def test_renderer_satisfies_the_port():
    assert isinstance(PatentDraftRenderer(), PatentRendererPort)


@pytest.mark.parametrize(
    ("spec", "values"),
    [
        (r.PRIOR_ART_FORM, r.prior_art_hwpx(PriorArtContent())),
        (r.DISCLOSURE_FORM, r.disclosure_hwpx(DisclosureContent())),
        (r.SPEC_FORM, r.spec_hwpx(SpecContent())),
    ],
)
def test_first_line_is_the_review_banner_for_all_three(spec, values):
    out = texts(PatentDraftRenderer().render(spec, values, banner=REVIEW_BANNER, notices=["안내"]))
    assert out[0] == REVIEW_BANNER
    assert out[1] == spec.name and out[2] == "안내"
    joined = " ".join(out)
    assert "출원번호 :" not in joined and "서명" not in joined and "제출" not in joined


def test_inventors_and_contribution_stay_blank_and_text_is_escaped():
    values = {
        k: ("" if kind == "blank" else ("글" if kind == "text" else []))
        for k, _, kind, _, _ in r.DISCLOSURE_ITEMS
    }
    values["tech_field"] = ['<hp:t>끼워 넣기</hp:t> & "따옴표"', "둘째\u0001 문장"]
    values["inventors"] = "가상 발명자"
    values["contribution"] = "100%"
    data = PatentDraftRenderer().render(r.DISCLOSURE_FORM, values, banner=REVIEW_BANNER)
    out = texts(data)
    joined = " ".join(out)
    assert "가상 발명자" not in joined and "100%" not in joined
    shown = [t for t in out if t]  # 빈 단락은 글이 없다
    i = shown.index("【발명자】")
    assert shown[i + 1] == "【기여도】" and shown[-1] == "【기여도】"  # 둘 다 이름 뒤에 글이 없다
    assert '○ &lt;hp:t&gt;끼워 넣기&lt;/hp:t&gt; &amp; "따옴표"' in out
    assert "○ 둘째 문장" in out  # 제어 문자는 지운다


def test_tables_are_drawn():
    values = r.prior_art_hwpx(
        PriorArtContent(
            patents=[
                {
                    "ref": "a",
                    "title": "가상 배수 장치",
                    "applicant": "가상기술 주식회사",
                    "gist": "요지",
                }
            ]
        )
    )
    out = texts(PatentDraftRenderer().render(r.PRIOR_ART_FORM, values, banner=REVIEW_BANNER))
    assert "가상 배수 장치" in out and "명칭" in out and r.NO_COMPARISON in out
