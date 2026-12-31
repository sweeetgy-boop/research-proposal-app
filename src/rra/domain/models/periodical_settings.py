"""정기 보고서의 설정 — `config/periodicals.yaml` (ADR 0147).

갈래·분야·자료원·도해 틀을 더하거나 끄는 것은 설정의 줄이다. 견본의 크기·색·글꼴은 여기 두지 않는다
(쪽 틀이 갖는다).
"""

from __future__ import annotations

from datetime import date
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from rra.domain.models.periodical import Key, Strip
from rra.domain.models.periodical_diagram import DiagramKind

Color = Annotated[str, Field(pattern=r"^#[0-9A-Fa-f]{6}$")]


class _Config(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class LaneSpec(_Config):
    id: Key
    label: str = Field(min_length=1, max_length=30)
    abroad: bool = False  # 해외 자료 — 마지막 쪽에 "해외 기관의 수치" 를 밝힌다
    share: float = Field(default=0, ge=0, le=1)  # 기본 선택에서 먼저 채우는 몫
    max_picks: int = Field(default=0, ge=0, le=100)  # 기본 선택의 상한. 0 이면 없다
    reprinted: bool = False  # 같은 글이 제목만 조금 달리 여러 기관에서 나오는 갈래


class Palette(_Config):
    """색 한 묶음 — 쪽·도해·한글 파일의 표가 함께 쓴다. 대비(작은 글 4.5:1, 큰 글 3:1)는
    `rules/periodical_colors.weak_pairs` 가 본다. `accent`·`second` 는 큰 숫자와 도형에만 쓰고, 그
    색으로 작은 글을 쓸 때는 `_text` 를 쓴다."""

    id: Key
    label: str = Field(min_length=1, max_length=30)
    paper: Color  # 쪽 바탕
    box: Color  # 흰 상자
    dark: Color  # 어두운 상자
    ink: Color  # 제목
    body: Color  # 글
    muted: Color  # 옅은 글(쪽 머리·설명)
    accent: Color  # 강조 — 큰 숫자·도형
    accent_text: Color
    second: Color  # 보조 — 도형·큰 번호
    second_text: Color  # 출처 번호·작은 제목
    line: Color  # 가는 선
    soft: Color  # 도해의 옅은 모양
    on_dark: Color  # 어두운 상자 위의 글
    dark_accent: Color  # 어두운 상자 위의 강조
    # 분야 쪽에서 강조하지 않는 막대 — 값을 글로도 적으므로 대비를 따지지 않는다. 비면 soft
    calm: Color | Literal[""] = ""


class ConditionSpec(_Config):
    """수에 붙는 조건 말 하나. 자료의 수에 `before`·`attached`·`after` 의 말이 붙어 있으면 그 수의
    조건이고, 그 수를 쓴 문장에도 이 말들이나 `accept*` 가 그 수와 같은 절에 있어야 한다.

    "ㄹ 계획" 처럼 ㄹ 로 시작하는 말은 "줄일 계획"·"할 계획" 을 모두 가리킨다."""

    id: Key
    label: str = Field(min_length=1, max_length=20)
    before: tuple[str, ...] = ()  # 수 앞 `reach` 글자 안의 말 "최대"
    attached: tuple[str, ...] = ()  # 수 바로 뒤의 말 "이상"
    after: tuple[str, ...] = ()  # 수 뒤 `reach` 글자 안의 말 "개통 예정"
    accept: tuple[str, ...] = ()  # 글에서는 이 말도 된다 — 같은 절의 어디든
    accept_before: tuple[str, ...] = ()  # 〃 — 수 앞 `reach` 글자 안
    accept_attached: tuple[str, ...] = ()  # 〃 — 수 바로 뒤 "120km까지"
    reach: int = Field(default=10, ge=1, le=60)
    limit: bool = False  # 바로 그 수를 가리켜야 하는 말 — "최대 규모의 시험에서 120km" 는 아니다
    ahead: bool = False  # 앞으로의 일 — 끝난 일로 적으면 빠진 것이다
    opening: bool = False  # 문장을 여는 말이면 쉼표를 넘어 걸린다 "In field trials, …"
    whole: bool = False  # 문장 끝의 말이 문장 전체에 걸린다 "…했다고 밝혔다"

    @property
    def words(self) -> tuple[str, ...]:
        return (
            *self.before,
            *self.attached,
            *self.after,
            *self.accept,
            *self.accept_before,
            *self.accept_attached,
        )


class FieldSpec(_Config):
    id: Key
    label: str = Field(min_length=1, max_length=30)
    about: str = Field(default="", max_length=300)  # 무엇을 담는가 — 화면의 도움말
    keywords: tuple[str, ...] = ()  # 검색어와 분야 가르기에 쓴다 (우리말·영문)


class FieldPagesSettings(_Config):
    """분야마다 한 쪽씩 싣는 모양(ADR 0149). 켜면 담당자가 초안을 이 모양으로 바꿀 수 있다 — 이미
    만든 호는 저절로 바뀌지 않는다."""

    enabled: bool = False
    for_new: bool = False  # 새로 만드는 호도 이 모양으로 — 분야 쪽을 AI 가 쓰게 되면 켠다
    fields: tuple[Key, ...] = Field(default=(), max_length=9)  # `fields` 의 id. 차례가 쪽의 차례
    tags: tuple[Key, ...] = ()  # `fields` 의 id 가운데 쪽 대신 꼬리표로 다는 것
    others: int = Field(default=4, ge=0, le=10)  # 그 밖의 소식
    # 연구 칸·쪽 아래 출처·시사점이 있는 모양으로 바꿀 수 있다 (ADR 0150)
    research: bool = False
    feet_named: int = Field(default=12, ge=0, le=60)  # 쪽 아래 출처가 이보다 많으면 매체와 날짜만
    # 아래는 연구 칸이 있는 모양(research)을 AI 가 쓸 때
    picks: int = Field(default=3, ge=1, le=10)  # 기본 선택에서 분야마다 먼저 채우는 건수
    sources: int = Field(default=36, ge=6, le=100)  # 월간 한 호의 소식 출처(monthly.sources 대신)
    summary_chars: int = Field(default=34, ge=10, le=120)  # 한 문장 요약
    title_chars: int = Field(default=26, ge=10, le=80)  # 대표 소식의 제목
    body_chars: int = Field(default=170, ge=40, le=600)  # 대표 소식의 글 — 다섯에서 일곱 줄
    note_chars: int = Field(default=50, ge=10, le=200)  # 큰 숫자의 설명
    other_chars: int = Field(default=60, ge=20, le=300)  # 그 밖의 소식 하나의 글


class SourceSpec(_Config):
    """자료원 하나. `adapter` 는 조립이 아는 이름, `options` 는 그 어댑터만 읽는다(키는 두지
    않는다)."""

    id: Key
    label: str = Field(min_length=1, max_length=60)
    lanes: tuple[Key, ...] = Field(min_length=1)
    adapter: str = Field(default="", max_length=40)
    enabled: bool = True
    note: str = ""  # 이용 조건·끈 까닭 (사람이 읽는 글)
    options: dict[str, Any] = Field(default_factory=dict)


class FindSettings(_Config):
    default_picks: int = Field(default=8, ge=1, le=100)  # 사람이 고르기 전의 기본 선택
    max_items_per_lane: int = Field(default=40, ge=1, le=300)
    seconds_per_source: float = Field(default=90, gt=0, le=600)
    same_title_days: int = Field(default=3, ge=0, le=31)  # 제목이 같으면 이 안의 것을 한 소식으로
    summary_batch: int = Field(default=8, ge=1, le=50)
    summarize: int = Field(default=30, ge=1, le=300)  # 규칙 점수로 추려 요약하는 건수
    ahead: tuple[str, ...] = ()  # 제목에 이 말이 있으면 먼저 본다
    behind: tuple[str, ...] = ()  # 제목에 이 말이 있으면 행정 공고 — 다른 것이 없을 때만 고른다
    # 제목 하나에만 이런 말이 있으면 뒤에 바뀐 다른 소식이다
    turned_words: tuple[str, ...] = ()
    held_words: tuple[str, ...] = ()


class _KindSettings(_Config):
    palette: str = ""  # 기본 색 묶음. 비면 palettes 의 첫째
    default_image: str = "periodicals/cover3d.jpg"  # 기본 표지 — 설정 폴더 기준
    strip: Strip = Strip()  # 머리 띠의 기본 자리
    # 표지 제목의 글자 수. 0 이면 text.cover_title_chars — 표지의 글자 크기가 호의 종류마다 다르다
    cover_title_chars: int = Field(default=0, ge=0, le=40)


class SentenceRange(_Config):
    min: int = Field(default=4, ge=1, le=20)
    max: int = Field(default=6, ge=1, le=20)

    @model_validator(mode="after")
    def _in_order(self) -> SentenceRange:
        if self.min > self.max:
            raise ValueError("min 은 max 보다 클 수 없습니다")
        return self


class WeeklySettings(_KindSettings):
    highlights: int = Field(default=3, ge=1, le=10)
    news: int = Field(default=5, ge=1, le=30)  # 분야별 소식의 건수 — 넘치면 더 내린다
    lead_sentences: SentenceRange = SentenceRange()  # 핵심 기사 본문의 문장 수
    # 핵심 기사 본문이 쪽에 찍힌 줄 수의 상한. 넘으면 뒤 문장부터 덜어 낸다. 0 이면 쪽을 넘칠 때만
    lead_lines: int = Field(default=0, ge=0, le=60)


class MonthlySettings(_KindSettings):
    enabled: bool = False
    default_image: str = "periodicals/depot3d.jpg"
    highlights: int = Field(default=5, ge=1, le=10)
    topics: int = Field(default=3, ge=1, le=10)  # 심층 주제 후보
    stages: int = Field(default=4, ge=1, le=8)
    cases: int = Field(default=3, ge=1, le=6)
    diagrams: int = Field(default=2, ge=1, le=4)
    notes: int = Field(default=2, ge=0, le=6)
    proposals: int = Field(default=3, ge=1, le=10)
    week_lines: int = Field(default=3, ge=1, le=10)  # 흐름표 한 주의 줄
    week_lines_least: int = Field(default=2, ge=1, le=10)  # 소식이 있으면 한 주에 이만큼은
    strong_lines: int = Field(default=2, ge=0, le=10)  # 흐름표에서 굵게 찍는 줄 — 온 달에
    title_chars: int = Field(default=24, ge=10, le=60)  # 핵심의 제목 — 한 줄
    highlight_chars: int = Field(default=68, ge=30, le=300)  # 핵심의 본문 — 두 줄
    news_chars: int = Field(default=80, ge=30, le=300)  # 분야별 소식의 본문 — 두 줄
    basis_chars: int = Field(default=80, ge=30, le=300)  # 과제 제안의 근거 — 두 줄
    # 한 호의 출처 — 넘으면 글을 쓰기 전에 추린다. 마지막 쪽에 "읽기 전에" 와 함께 드는 수
    sources: int = Field(default=20, ge=5, le=60)
    # 나라의 계획·법 — 이 말이 든 소식을 큰 소식으로 본다
    big_words: tuple[str, ...] = ()
    # 새로 찾는 주마다 요약하는 건수. 0 이면 find.summarize
    summarize: int = Field(default=0, ge=0, le=300)
    # 저장된 요약의 문장과 이만큼 같으면 그대로 붙인 것으로 보고 알린다
    copied_ratio: float = Field(default=0.9, ge=0.5, le=1)
    news_per_field: int = Field(default=2, ge=1, le=10)  # 분야별 소식 — 분야마다
    deep_items: int = Field(default=8, ge=1, le=40)  # 심층 주제를 쓸 때 보이는 소식
    deep_chars: int = Field(default=5000, ge=500, le=40_000)  # 그때 소식 하나의 글
    # 자료에 이런 말이 있으면 한계나 반대되는 결과를 한 번 더 부탁한다
    limit_words: tuple[str, ...] = ()


class EntrySettings(_Config):
    """담당자가 직접 넣는 자료."""

    max_text_chars: int = Field(default=20_000, ge=100, le=100_000)
    max_items: int = Field(default=60, ge=1, le=300)  # 한 호에


class TextSettings(_Config):
    sentence_chars: int = Field(default=120, ge=20, le=400)
    highlight_chars: int = Field(default=100, ge=40, le=600)  # 한눈에 한 건의 본문
    news_chars: int = Field(default=130, ge=40, le=600)  # 분야별 소식 한 건의 본문
    copied_chars: int = Field(default=30, ge=10, le=200)  # 본문과 이만큼 그대로 겹치면 베낀 것
    word_chars: int = Field(default=6, ge=1, le=20)  # 큰 숫자 대신 쓰는 낱말
    cover_title_chars: int = Field(default=10, ge=3, le=40)
    cover_subtitle_chars: int = Field(default=30, ge=5, le=100)


class AiSettings(_Config):
    """AI 에게 보이는 자료의 양."""

    summary_chars: int = Field(default=2500, ge=200, le=20_000)  # 요약할 때 소식 하나의 글
    lead_chars: int = Field(default=8000, ge=500, le=40_000)  # 핵심 기사를 쓸 때 소식 하나의 글
    brief_chars: int = Field(default=1200, ge=0, le=20_000)  # 짧은 소식을 쓸 때 소식 하나의 글
    facts: int = Field(default=30, ge=1, le=200)  # 소식 하나에서 보이는 수
    prompt_chars: int = Field(default=60_000, ge=5_000, le=110_000)  # 한 번에 보내는 자료 모두
    spares: int = Field(default=2, ge=0, le=5)  # 검사에서 빠질 것에 대비해 더 받는 후보


class CoverSettings(_Config):
    topics: int = Field(default=3, ge=1, le=10)
    per_round: int = Field(default=2, ge=1, le=4)
    max_images: int = Field(default=6, ge=1, le=50)
    # 화풍 기준으로 함께 보내는 그림
    style_images: tuple[str, ...] = (
        "periodicals/cover3d.jpg",
        "periodicals/depot3d.jpg",
    )
    banned_names: tuple[str, ...] = ()  # 표지 장면에 나오면 안 되는 회사와 상표


class DiagramSpec(_Config):
    label: str = Field(min_length=1, max_length=30)
    min_parts: int = Field(default=2, ge=1, le=20)  # 단계·줄·막대의 수
    max_parts: int = Field(default=5, ge=1, le=20)
    label_chars: int = Field(default=12, ge=1, le=100)
    note_chars: int = Field(default=30, ge=1, le=200)


Weekday = Literal["mon", "tue", "wed", "thu", "fri", "sat", "sun"]


HOUR = r"^([01]\d|2[0-3]):[0-5]\d$"


class ScheduleSlot(_Config):
    """기간이 끝난 뒤 처음 오는 그 요일·시각(한국 시간)에 초안을 만든다."""

    enabled: bool = False
    weekday: Weekday = "mon"
    at: str = Field(default="01:00", pattern=HOUR)


class ScheduleWindow(_Config):
    """이 사이에만 시작한다(한국 시간). 밖에서 불리면 차례를 쓰지 않고 다음에 열릴 때 한다."""

    opens: str = Field(default="01:00", pattern=HOUR)
    closes: str = Field(default="03:30", pattern=HOUR)


class ScheduleSettings(_Config):
    """예약 실행 — 초안까지만 만든다. 그림·확정은 사람이 한다."""

    weekly: ScheduleSlot = ScheduleSlot()
    monthly: ScheduleSlot = ScheduleSlot(weekday="wed")
    window: ScheduleWindow = ScheduleWindow()
    max_cost_usd: float = Field(default=1.0, gt=0, le=100, allow_inf_nan=False)  # 한 호에 모두
    # 한 호가 이만큼을 넘으면 만드는 화면이 알린다. 막지 않는다
    notice_cost_usd: float = Field(default=1.0, gt=0, le=100, allow_inf_nan=False)
    catch_up_days: int = Field(default=6, ge=0, le=31)  # 놓친 차례를 늦게라도 하는 날수
    starts_on: date | None = None  # 이 날보다 앞선 차례는 놓친 것으로 치지 않는다
    source_retries: int = Field(default=2, ge=0, le=5)  # 연결하지 못한 자료원을 다시 묻는 횟수
    retry_minutes: float = Field(default=5, ge=0, le=30)
    limit_minutes: float = Field(default=60, gt=0, le=240)  # 한 차례의 시간 상한
    # 초안 알림을 직원도 켜고 받는가. 끄면 관리자에게만 가고, 전에 켠 기록은 지우지 않는다
    staff_notices: bool = False

    @model_validator(mode="after")
    def _starts_in_the_window(self) -> ScheduleSettings:
        opens, closes = self.window.opens, self.window.closes
        if not all(opens <= slot.at < closes for slot in (self.weekly, self.monthly)):
            raise ValueError("schedule: at 은 window 의 opens 와 closes 사이여야 합니다")
        return self


class Wording(_Config):
    """종이와 화면에 찍히는 정해진 말. {period} 는 "이번 주"·"이달"."""

    nothing_found: str = "{period} 확인된 자료 없음"
    not_reached: str = "{period} 자료를 확인하지 못함"  # 물은 자료원이 모두 실패했다
    not_picked: str = "{period} 고른 소식 없음"
    empty_week: str = "확인된 소식 없음"  # 월간 흐름표에서 소식이 없는 주
    unlisted_week: str = "고른 소식 없음"  # 〃 소식은 있는데 싣지 않은 주
    skipped_week: str = "이 주의 자료는 모으지 않음"  # 〃 확정한 주간호가 없어 빼기로 한 주
    waiting_week: str = "아직 확정되지 않은 주"  # 〃 담당자가 아직 정하지 않은 주
    made_from: str = "확정한 주간호({numbers})의 소식을 모아 다시 썼습니다."
    skipped_weeks: str = "자료를 모으지 않은 주: {names}."
    searched_weeks: str = "{names}는 주간호가 없어 자료를 새로 찾았습니다."
    waiting_weeks: str = "아직 확정되지 않은 주: {names}."
    meaning: str = "우리 연구원에 주는 의미"
    proposal_checked: str = "‘{heading}’은 AI 제안을 담당자가 확인한 것입니다."
    proposal_unchecked: str = "‘{heading}’은 AI 제안입니다. 담당자 확인 전입니다."
    cover_note: str = "표지 그림은 내용을 표현한 삽화로, 실제 장비나 열차가 아닙니다."
    notes_heading: str = "읽기 전에"
    period_note: str = "{range}에 공개된 자료를 모았습니다."
    as_of_note: str = "{as_of}으로 만들었습니다. 그 뒤에 나온 자료는 들어 있지 않습니다."
    not_searched: str = "이번 호에서 찾지 않은 갈래: {names}."
    older_studies: str = "연구를 소개한 칸에는 그 앞에 나온 논문·특허·국가 과제도 있습니다."
    empty_lanes: str = "확인된 자료가 없는 갈래: {names}."
    unused_lanes: str = "자료는 찾았으나 싣지 않은 갈래: {names}."
    empty_fields: str = "실은 소식이 없는 분야: {names}."
    outside: str = "{number}{eun} 조사 기간 밖({date})에 나온 자료입니다."
    unsure_date: str = "{number}{eun} 발행일을 {date}까지만 확인했습니다."
    abroad: str = "해외 기관의 수치는 해당 기관이 밝힌 값입니다."
    proposal_note: str = (
        "과제 제안은 공개 자료를 바탕으로 한 의견입니다. 추진 전에 담당 부서의 자료 보유 여부와 "
        "기존 과제와의 중복을 확인해야 합니다."
    )
    # 분야 한 쪽 — {period} 는 "이번 주"·"이달", {names} 는 자료원
    field_not_asked: str = "{period} 이 분야의 자료를 찾지 않음"
    field_unwritten: str = "이 분야의 글을 아직 쓰지 않음"
    field_searched: str = "찾아본 자료원: {names}."
    field_failed: str = "연결하지 못한 자료원: {names}."
    no_limits: str = "한계나 반대되는 결과를 자료에서 찾지 못했습니다."


class PeriodicalCompareSettings(_Config):
    """글을 자료와 한 번 더 견주는 AI — 수와 조건 말로는 알 수 없는 뜻을 본다."""

    enabled: bool = False
    batch_chars: int = Field(default=60_000, ge=5_000)  # 한 번에 보내는 자료와 글
    batch_sentences: int = Field(default=40, ge=2, le=200)
    max_calls: int = Field(default=4, ge=1, le=20)  # 넘은 글은 "견주지 못함" 이다
    source_chars: int = Field(default=8_000, ge=1_000)  # 자료 하나의 글 — 넘치면 문단을 고른다


class StudySettings(_Config):
    """연구 칸의 후보 (ADR 0152)."""

    sources: tuple[Literal["openalex", "scienceon", "ntis", "kipris"], ...] = (
        "openalex",
        "scienceon",
        "ntis",
        "kipris",
    )
    per_side: int = Field(default=2, ge=1, le=2)  # 월간 한 칸에 해외·국내마다 싣는 수
    weekly: int = Field(default=3, ge=2, le=4)  # 주간 한 칸에 싣는 수
    offered: int = Field(default=5, ge=3, le=8)  # 해외·국내마다 담당자에게 보이는 후보
    judged: int = Field(default=8, ge=3, le=20)  # 해외·국내마다 AI 가 관련성을 보는 후보
    per_source: int = Field(default=40, ge=5, le=100)  # 자료원 하나에서 받는 수
    seconds: float = Field(default=60, gt=0, le=300)  # 자리 하나에서 자료원을 기다리는 시간
    abstract_chars: int = Field(default=2500, ge=300, le=8000)  # AI 에게 보이는 초록
    title_chars: int = Field(default=24, ge=10, le=60)
    body_chars: int = Field(default=120, ge=40, le=400)
    implied_title_chars: int = Field(default=30, ge=10, le=60)
    implied_reading_chars: int = Field(default=90, ge=40, le=200)
    implied: int = Field(default=5, ge=2, le=8)  # 시사점 후보


class PeriodicalSettings(_Config):
    enabled: bool = False
    staff_sees_draft: bool = False  # 직원이 확정 전 초안의 쪽을 읽는가
    masthead: str = Field(default="철도 연구동향", max_length=40)
    department: str = Field(default="", max_length=60)
    lanes: tuple[LaneSpec, ...] = ()
    fields: tuple[FieldSpec, ...] = ()
    studies: StudySettings = Field(default_factory=StudySettings)
    field_pages: FieldPagesSettings = FieldPagesSettings()
    # 정식 이름 → 쓰지 않는 줄임말
    proper_names: dict[str, tuple[str, ...]] = Field(default_factory=dict)
    home_names: dict[str, str] = Field(default_factory=dict)  # 영어 자료의 국내 도시 → 우리말 이름
    sources: tuple[SourceSpec, ...] = ()
    find: FindSettings = FindSettings()
    weekly: WeeklySettings = WeeklySettings()
    monthly: MonthlySettings = MonthlySettings()
    text: TextSettings = TextSettings()
    compare: PeriodicalCompareSettings = PeriodicalCompareSettings()
    ai: AiSettings = AiSettings()
    cover: CoverSettings = CoverSettings()
    entry: EntrySettings = EntrySettings()
    schedule: ScheduleSettings = ScheduleSettings()
    diagrams: dict[DiagramKind, DiagramSpec] = Field(default_factory=dict)
    palettes: tuple[Palette, ...] = ()
    conditions: tuple[ConditionSpec, ...] = ()
    wording: Wording = Wording()

    @property
    def first_lanes(self) -> frozenset[str]:
        """먼저 싣는 갈래 — 몫이 있는 갈래."""
        return frozenset(x.id for x in self.lanes if x.share)

    def cover_title_chars(self, kind: str) -> int:
        own = self.weekly if kind == "weekly" else self.monthly
        return own.cover_title_chars or self.text.cover_title_chars

    @model_validator(mode="after")
    def _consistent(self) -> PeriodicalSettings:
        for name, rows in (
            ("갈래", self.lanes),
            ("분야", self.fields),
            ("자료원", self.sources),
            ("색 묶음", self.palettes),
            ("조건", self.conditions),
        ):
            ids = [r.id for r in rows]
            if len(set(ids)) != len(ids):
                raise ValueError(f"{name}의 id 가 겹칩니다.")
        lanes = {lane.id for lane in self.lanes}
        if unknown := {x for s in self.sources for x in s.lanes} - lanes:
            raise ValueError(f"자료원에 모르는 갈래가 있습니다: {sorted(unknown)}")
        own, known = self.field_pages, {f.id for f in self.fields}
        named = [*own.fields, *own.tags]
        if len(set(named)) != len(named) or set(named) - known:
            raise ValueError("분야 쪽의 분야와 꼬리표는 fields 에 있는 것을 한 번씩 적습니다.")
        if own.enabled and not own.fields:
            raise ValueError("분야 쪽의 분야가 하나 이상 있어야 합니다.")
        palettes = {"", *(p.id for p in self.palettes)}
        if {self.weekly.palette, self.monthly.palette} - palettes:
            raise ValueError("기본 색 묶음이 palettes 에 없습니다.")
        if self.enabled and not (self.lanes and self.fields and self.diagrams and self.palettes):
            raise ValueError("갈래·분야·도해 틀·색 묶음이 하나 이상 있어야 합니다.")
        return self
