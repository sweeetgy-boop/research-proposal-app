"""연구보고서의 설정 — `config/final_report.yaml` (ADR 0137).

`layout` 은 수행기준 제28조·별지 제8호에서 옮긴 **값**이다. 렌더러와 화면이 같은 것을 읽고, 코드에는
 크기·글꼴·차례를 적지 않는다. 구성을 더하거나 차례를 바꾸는 것은 `components` 의 줄이다.
"""

from __future__ import annotations

import re
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

PageNumbers = Literal["none", "roman", "arabic"]
# 구성 하나를 무엇으로 채우는가 (렌더러가 아는 짜임). 새 구성은 대개 fields(이름·값 줄)다.
ComponentBody = Literal[
    "cover", "inner_cover", "submission", "summary", "toc", "table_list", "figure_list",
    "chapters", "references", "practical", "participation", "appendices", "colophon",
    "bibliographic", "fields",
]  # fmt: skip
Weight = Literal["normal", "bold"]
Position = Literal["left", "center", "right"]
Color = Annotated[str, StringConstraints(pattern=r"^#[0-9A-Fa-f]{6}$")]


class _Config(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class PageSettings(_Config):
    width_mm: float = 210
    height_mm: float = 297
    top_mm: float = 25
    bottom_mm: float = 20
    left_mm: float = 25
    right_mm: float = 25
    header_mm: float = 15
    footer_mm: float = 15
    gutter_mm: float = 10

    @property
    def text_width_mm(self) -> float:
        return self.width_mm - self.left_mm - self.right_mm - self.gutter_mm

    @property
    def text_height_mm(self) -> float:
        return self.height_mm - self.top_mm - self.bottom_mm - self.header_mm - self.footer_mm


class TextStyle(_Config):
    size_pt: float = Field(default=11, gt=0, le=200)
    weight: Weight = "normal"
    align: Position = "left"


class HeadingStyle(TextStyle):
    """제목 한 단계. `number` 의 {chapter}·{n1}·{n2}·{n} 은 앱이 센 수로 바뀐다.
    {n} 은 `sequence` 의 꼴(1 → 가·①)로 적는다."""

    number: str
    sequence: Literal["digit", "hangul", "circled"] = "digit"
    indent_spaces: int = Field(default=0, ge=0, le=20)


class CaptionSettings(_Config):
    """표·그림의 번호와 제목. {word} 표·그림 · {chapter} 장 · {n} 장 안의 차례 · {number} 번호 ·
    {title} 제목"""

    number: str = "{chapter}.{n}"
    appendix_number: str = "부록 {chapter}.{n}"
    inline: str = "{word} {number}"  # 본문 속
    caption: str = "< {word} {number} >  {title}"  # 표 위·그림 아래
    list_line: str = "{word} {number}  {title}"  # 표목차·그림목차
    source_line: str = "자료 : {source}"  # 옮긴 표·그림 아래의 출처
    table_word: str = "표"
    figure_word: str = "그림"
    style: TextStyle = TextStyle(align="center")
    table_position: Literal["above", "below"] = "above"
    figure_position: Literal["above", "below"] = "below"


class ComponentField(_Config):
    """이름과 값 한 줄. `source` 는 값이 오는 자리 — `front.<key>` 또는 `summary.<key>`.
    비어 있으면 사용자가 적은 `front.bibliographic[key]` 만 쓴다."""

    key: str
    label: str
    source: str = ""
    line: str = "{label} : {value}"  # 한 줄로 적는 구성(제출문·발행인 등)의 꼴
    align: Position | None = None  # 그 줄의 정렬. 비면 구성의 text_style
    same_number: bool = False  # 서지자료에서 앞 칸과 같은 번호를 쓴다(한글·영문 짝)


class Component(_Config):
    key: str
    title: str = ""
    body: ComponentBody
    page_numbers: PageNumbers = "none"
    restart_numbers: bool = False  # 쪽 번호를 1 부터
    in_toc: bool = False
    title_style: TextStyle = TextStyle(size_pt=20, weight="bold", align="center")
    item_style: TextStyle = TextStyle(size_pt=11, weight="bold")  # 항 제목
    text_style: TextStyle = TextStyle()
    fields: tuple[ComponentField, ...] = ()  # submission·summary·colophon·fields
    item_number: str = "{label}"  # 항 제목의 꼴 — {n} 은 차례
    columns: tuple[str, ...] = ()  # 표로 적는 구성(연구참여 내역서)의 열 이름
    notes: tuple[str, ...] = ()  # 늘 적는 글(제출문의 문장, 발행인 등의 주의사항)

    @model_validator(mode="after")
    def _columns(self) -> Component:
        if self.body == "participation" and len(self.columns) != 3:
            raise ValueError("연구참여 내역서의 열 이름은 셋이어야 합니다.")
        return self


class CoverGeometry(_Config):
    """겉표지·속표지의 자리(mm) — 별지 제8호 견본의 치수. 종이의 왼쪽 위에서 잰다.
    색 띠는 위에서 `band_height_mm` 까지이고 그 아래가 부서명·제목·로고 자리다."""

    band_height_mm: float = Field(gt=0)
    label_left_mm: float = Field(ge=0)  # 분야 꼬리표
    label_top_mm: float = Field(ge=0)
    label_width_mm: float = Field(gt=0)
    label_height_mm: float = Field(gt=0)
    number_left_mm: float = Field(ge=0)  # 발간등록번호 상자
    number_top_mm: float = Field(ge=0)
    number_width_mm: float = Field(gt=0)
    number_row_mm: float = Field(gt=0)  # 이름·등록번호·분류번호·Final Report 한 줄씩
    vertical_left_mm: float = Field(ge=0)  # 세로 영문
    vertical_top_mm: float = Field(ge=0)
    vertical_width_mm: float = Field(gt=0)
    vertical_height_mm: float = Field(gt=0)
    circles_left_mm: float = Field(ge=0)  # 아랫줄 왼쪽 원
    circles_bottom_mm: float = Field(ge=0)  # 원 아래에서 띠 끝까지
    circle_gap_mm: float = Field(ge=0)
    right_mm: float = Field(ge=0)  # 생산년도·부서명·제목·로고의 오른쪽 여백
    text_width_mm: float = Field(gt=0)  # 생산년도·부서명·제목 칸의 폭
    year_bottom_mm: float = Field(ge=0)  # 생산년도 아래에서 띠 끝까지
    department_top_mm: float = Field(ge=0)  # 띠 끝에서 부서명까지
    logo_width_mm: float = Field(gt=0)
    logo_height_mm: float = Field(gt=0)
    logo_bottom_mm: float = Field(ge=0)


class SpineSettings(_Config):
    """책등(겉표지의 옆면) — 발간번호와 과제명을 세로로. 겉표지 다음 쪽에 띠로 그린다."""

    enabled: bool = True
    font: str = ""  # 비면 표지 글꼴
    width_mm: float = Field(gt=0)
    number_top_mm: float = Field(ge=0)
    number_height_mm: float = Field(gt=0)
    title_top_mm: float = Field(ge=0)
    title_height_mm: float = Field(gt=0)
    logo_top_mm: float = Field(ge=0)
    logo_width_mm: float = Field(gt=0)
    logo_height_mm: float = Field(gt=0)
    number_style: TextStyle = TextStyle(size_pt=10)
    title_style: TextStyle = TextStyle(size_pt=14)


class CoverSettings(_Config):
    font: str = ""  # 비면 본문 글꼴. 글꼴 파일은 넣지 않는다(이름만)
    title_font: str = ""  # 보고서 제목. 비면 표지 글꼴
    colors: dict[str, Color] = Field(default_factory=dict)  # 분야 → "#RRGGBB"
    band_text_color: Color = "#FFFFFF"  # 색 띠 위의 글·선
    label_color: Color = "#000000"  # 분야 꼬리표의 바탕
    logo_line_color: Color = "#A6A6A6"  # 로고 자리의 점선
    line_spacing_percent: int = Field(default=120, ge=80, le=400)
    field_labels: dict[str, str] = Field(default_factory=dict)  # 분야 → 왼쪽 위 꼬리표
    kind_labels: dict[str, str] = Field(default_factory=dict)  # final → Final Report
    vertical_text: dict[str, str] = Field(default_factory=dict)  # 분야 → 세로 영문
    label_style: TextStyle = TextStyle(size_pt=17, weight="bold")
    number_box_style: TextStyle = TextStyle(size_pt=10, align="center")
    vertical_style: TextStyle = TextStyle(size_pt=50, weight="bold")
    year_style: TextStyle = TextStyle(size_pt=24, weight="bold", align="right")
    department_style: TextStyle = TextStyle(size_pt=24, weight="bold", align="right")
    title_style: TextStyle = TextStyle(size_pt=32, weight="bold", align="right")
    circles: int = Field(default=3, ge=0, le=10)
    circle_mm: float = Field(default=50, gt=0)
    circle_color: Color = "#FFFFFF"  # 원의 바탕
    label_padding_mm: float = Field(default=0, ge=0)  # 꼬리표 상자의 왼쪽에서 글까지
    title_min_pt: float = Field(default=14, gt=0)  # 긴 제목은 여기까지만 줄인다
    text_room: float = Field(default=1.1, ge=1, le=2)  # 글상자에 두는 높이 여유(배)
    title_label: str = "제목"  # 빈칸·넘친 글을 알릴 때의 이름
    year_label: str = "생산년도"
    department_label: str = "부서명"
    notes_label: str = "표지에 적은 글"
    spine_label: str = "책등의 {label}"
    number_title: str = "발간등록번호"
    registration_label: str = "등록번호"
    classification_label: str = "분류번호"
    geometry: CoverGeometry
    spine: SpineSettings


class TableSettings(_Config):
    max_columns: int = Field(default=60, ge=2, le=1000)  # 넘으면 표 대신 글로 적는다
    min_column_mm: float = Field(default=2.4, gt=0)
    head_color: Color = "#F2F2F2"  # 머리 칸의 바탕


class SpacingSettings(_Config):
    heading_before: float = Field(default=0.5, ge=0, le=5)  # 제목 앞뒤 — 글자 크기의 몇 배
    heading_after: float = Field(default=0.25, ge=0, le=5)
    toc_indent_mm: float = Field(default=4, ge=0, le=30)  # 목차에서 한 단계마다
    reference_hang: float = Field(default=2, ge=0, le=10)  # 참고문헌 둘째 줄 — 글자 수


class ReportLayout(_Config):
    page: PageSettings = PageSettings()
    font: str = "휴먼명조"
    line_spacing_percent: int = Field(default=180, ge=100, le=400)
    body: TextStyle = TextStyle()
    chapter: HeadingStyle
    sections: tuple[HeadingStyle, ...] = Field(min_length=1, max_length=5)  # level 1 부터
    captions: CaptionSettings = CaptionSettings()
    tables: TableSettings = TableSettings()
    figure_height_ratio: float = Field(default=0.8, gt=0, le=1)  # 그림 높이의 상한(쪽 본문의 몇 배)
    spacing: SpacingSettings = SpacingSettings()
    appendix: HeadingStyle  # "부록 1 : "
    reference_number: str = "{n}."
    page_number: str = "- {page} -"
    cover: CoverSettings
    components: tuple[Component, ...] = Field(min_length=1)
    bibliographic: tuple[ComponentField, ...] = ()
    bibliographic_label: str = "({n}) {label}"
    # 서지자료 표의 줄마다 칸 key. 여기 없는 칸은 끝에 한 줄씩
    bibliographic_rows: tuple[tuple[str, ...], ...] = ()

    @model_validator(mode="after")
    def _check(self) -> ReportLayout:
        for name, keys in (
            ("구성", [c.key for c in self.components]),
            ("서지자료 칸", [f.key for f in self.bibliographic]),
            ("서지자료 줄", [k for row in self.bibliographic_rows for k in row]),
        ):
            if len(keys) != len(set(keys)):
                raise ValueError(f"{name} key 가 겹칩니다.")
        known = {f.key for f in self.bibliographic}
        if any(not row or not known.issuperset(row) for row in self.bibliographic_rows):
            raise ValueError("서지자료 줄에 없는 칸이 있습니다.")
        if sum(c.body == "chapters" for c in self.components) != 1:
            raise ValueError("본문(chapters) 구성은 꼭 하나여야 합니다.")
        return self

    def component(self, key: str) -> Component | None:
        return next((c for c in self.components if c.key == key), None)


class OutlineSettings(_Config):
    intro_title: str = "서론"
    intro_sections: tuple[str, ...] = ("연구목적 및 배경", "연구내용 및 범위", "연구수행 방법")
    conclusion_title: str = "결론"
    conclusion_section: str = "요약 및 결론"  # 결론에 쓸 자료가 없을 때 두는 절
    appendix_title: str = "부록"  # 자료의 부록에 이름이 없을 때
    # 자료의 장 이름 — 이것이면 새 보고서의 서론·결론으로 모은다
    intro_titles: tuple[str, ...] = ()
    conclusion_titles: tuple[str, ...] = ()
    # 서론의 절마다, 자료의 절 제목에 이 말이 있으면 그 절로 (intro_sections 와 같은 차례)
    intro_hints: tuple[tuple[str, ...], ...] = ()
    max_chapters: int = Field(default=20, ge=2, le=100)
    max_sections: int = Field(default=60, ge=1, le=500)  # 장 하나
    max_title_chars: int = Field(default=120, ge=10, le=500)
    unit_blocks: int = Field(default=40, ge=5, le=500)  # 제목 없이 길게 이어진 글을 나누는 크기
    prompt_chars: int = Field(default=60_000, ge=2000)  # 목차를 짤 때 AI 에 보이는 자료 목록
    # 빈칸을 뺀 제목이 이것이면 새 보고서에 옮길 내용이 아니다(앞붙이·목차)
    skip_titles: tuple[str, ...] = ()
    reference_titles: tuple[str, ...] = ("참고문헌",)
    appendix_titles: tuple[str, ...] = ("부록",)


class WritingSettings(_Config):
    chunk_chars: int = Field(default=7000, ge=500)  # 호출 하나에 보내는 자료 글
    max_calls_per_section: int = Field(default=12, ge=1)  # 절 하나의 묶음 수. 넘으면 자르고 알린다
    max_calls: int = Field(default=400, ge=1)  # 보고서 한 번 쓰는 데
    stop_after_silent: int = Field(default=2, ge=1)  # AI 가 잇달아 답하지 않으면 멈출 장·문단의 수
    concurrency: int = Field(default=3, ge=1, le=16)  # 장 안에서 동시에 쓰는 묶음
    max_paragraphs: int = Field(default=12, ge=1)  # 답 하나의 문단 수
    max_summary_sentences: int = Field(default=15, ge=1)  # 요약문 한 칸의 문장 수
    swap_passages: int = Field(default=4, ge=1)  # 고른 숫자로 문장 하나를 바꿀 때 보는 조각 수
    max_paragraph_chars: int = Field(default=1500, ge=100)
    # 문장의 낱말 가운데 근거 글에 있는 비율 — 앞의 것보다 적으면 버리고(지어낸 문장), 뒤의 것보다
    # 적으면 표시한다. 쉬운 말을 한자어로 옮기면 겹치는 말이 크게 준다
    mark_shared_words: float = Field(default=0.3, ge=0, le=1)
    # 값이 같아도 숫자나 단위를 원문과 다른 글자로 적었으면("2리터" ↔ "2,000mL") 표시한다
    same_value_mark: bool = True
    max_jobs: int = Field(default=2, ge=1, le=8)  # 동시에 쓰는 보고서 수
    max_waiting: int = Field(default=10, ge=0)  # 차례를 기다리는 보고서 수. 넘으면 받지 않는다
    quote_chars: int = Field(default=25, ge=10, le=200)  # 원문과 이만큼 이어서 같으면 인용
    quote_open: str = "“"
    quote_close: str = "”"


class CompareSettings(_Config):
    """쓴 문장을 원문과 한 번 더 견주는 AI — 규칙이 확실하다고 한 표시는 지우지 못한다."""

    enabled: bool = True
    batch_chars: int = Field(default=9000, ge=500)  # 한 번에 보내는 원문과 문장
    batch_sentences: int = Field(default=20, ge=1, le=200)
    max_calls_per_chapter: int = Field(default=12, ge=1)  # 넘으면 남은 문장은 규칙만으로 본다
    # 이만큼 잇달아 답이 없으면 그 작업의 남은 견주기를 건너뛰고 알린다
    stop_after_silent: int = Field(default=2, ge=1)
    # 요약문에서도 AI 가 같다고 한 의심을 지운다. false 면 모두 보인다(확실한 표시는 늘 남는다)
    clears_summary_doubts: bool = True


class FrontLabel(_Config):
    """자료에서 앞붙이 값을 찾는 이름표. `key` 는 `Front` 의 글 칸이다."""

    key: str
    label: str  # 화면 이름
    names: tuple[str, ...] = Field(min_length=1)  # 자료에 적히는 이름 ("발간등록번호")
    max_chars: int = Field(default=200, ge=1, le=2000)


class RoleLabel(_Config):
    """사람을 찾는 이름표 — "연구책임자 : …". `to` researchers | advisors"""

    role: str
    names: tuple[str, ...] = Field(min_length=1)
    to: Literal["researchers", "advisors"] = "researchers"


class ReferenceLabels(_Config):
    """참고문헌 줄에 넣을 값을 자료에서 찾는 이름표."""

    organization: tuple[str, ...] = ()
    date: tuple[str, ...] = ()


class NumberSettings(_Config):
    enabled: bool = True
    max_conflicts: int = Field(default=200, ge=1)
    # 값만 같은 수가 그 항목의 것인지 AI 에 묻는다. 끄거나 답이 없으면 표시가 남는다
    target_enabled: bool = True
    target_batch: int = Field(default=20, ge=1, le=100)
    max_target_calls: int = Field(default=8, ge=1)


class FinalReportSettings(_Config):
    enabled: bool = False
    staff_only: bool = True  # 공용 계정은 여러 사람이 함께 써서 원본을 "주인만" 볼 수 없다
    organization: str = ""
    about: str = ""  # 화면의 안내 문장
    title_label: str = "연구과제명"  # 자료에서 찾은 제목을 보일 때의 이름
    formats: tuple[Literal["hwpx", "hwp", "pdf", "docx"], ...] = ("hwpx", "hwp", "pdf", "docx")
    max_sources: int = Field(default=10, ge=1, le=50)
    max_file_bytes: int = Field(default=60 * 1024 * 1024, ge=1024)
    max_total_bytes: int = Field(default=150 * 1024 * 1024, ge=1024)
    outline: OutlineSettings = OutlineSettings()
    writing: WritingSettings = WritingSettings()
    compare: CompareSettings = CompareSettings()
    numbers: NumberSettings = NumberSettings()
    front_labels: tuple[FrontLabel, ...] = ()
    role_labels: tuple[RoleLabel, ...] = ()
    reference_labels: ReferenceLabels = ReferenceLabels()
    # 설정 파일이 없으면 꺼진 채로 앱이 뜬다. 켜려면 꼭 있어야 한다
    layout: ReportLayout = Field(default=None)  # type: ignore[assignment]

    @model_validator(mode="after")
    def _keys(self) -> FinalReportSettings:
        if self.enabled and self.layout is None:
            raise ValueError("켜려면 구성(layout)이 있어야 합니다.")
        bad = [f.key for f in self.front_labels if not re.fullmatch(r"[a-z][a-z0-9_]*", f.key)]
        if bad:
            raise ValueError("앞붙이 이름표의 key 모양이 올바르지 않습니다.")
        return self
