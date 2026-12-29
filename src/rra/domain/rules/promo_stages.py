"""연구과제 홍보문의 단계 규칙 (ADR 0106 덧붙임 — 시작·중간·종료) — 순수 함수.

1. 기본 단계(`default_stage`): 과제 단계 제안·검토·계획 → 시작, 수행 → 중간, 완료 → 종료. 사람이
   바꿀 수 있다(기본 선택일 뿐이다).
2. 특허 안내(`patent_notice` — 세 값, 2026-12-21 소유자 결정):
   - 출원 완료 표시가 있음 → **단계와 관계없이**(시작·중간·종료) `filed_notice`(안내 한 줄 "출원
   이후 추가된 개선 내용은 공개 전 확인"
     만 — 기술 세부 제외·낱말 검사 없음. 특허 문서 유무와 관계없이: 표시를 켰다는 것은 특허가
     있다는 뜻)
   - 표시 없음 AND (과제에 특허 문서가 있음 OR 예상 성과에서 특허 후보를 고름) → `caution`
     ("출원 전 기술 세부 내용 공개 주의" + 방법 칸 제외·방법 낱말 문장 버림)
     — 시작·중간에서만
   - 그 밖 → `none`(표시가 없으면 종료 단계는 늘 `none`). 안내 한 줄은 화면에만(한글 파일에는 넣지
   않는다).
3. 공개 확인(`needs_confirm`): 시작·중간, 그리고 과제 폴더 문서로 만든 종료 홍보문은 작성자가
   "홍보해도 되는 과제임"을 확인해야 한글 파일을 내려받는다(공시 요약문은 이미 공개된 글이라 확인
   없음).
4. 단계별 문장 규칙 — 모든 AI 문장·칸이 공통 검증(`promo.drop_reason`) 다음에 지난다:
   - 시작(`start_problem`): 결과·성과·완료 표현(지난 일·완료 꼴, 성과·결실·성공적 …)은 버린다.
     서술 문장(본문·내레이션)은 끝맺음이 계획·목표 꼴("~할 계획이다/예정이다/~을 목표로 한다/
     ~하고자 한다/~을 추진한다" …)이 아니면 버린다. 제목·부제·장면·자막 같은 짧은 칸은 명사형도
     된다.
   - 중간(`interim_problem`): "최종 성과"처럼 읽히는 표현(최종 성과·최종 결과·완료했다·완성했다·
     마무리했다·성공적으로 마쳤다·모두 달성 …)은 **자료에 있어도** 버린다(중간 홍보다).
   - 특허 출원 전 주의: 방법 칸에만 나오는 낱말(`method_only_terms`)이 든 문장은 버린다.
5. 자료(`material_items`): 서식 항목 key 로 정한 표(`PLAN_FIELDS`·`PROPOSAL_FIELDS`·`REPORT_FIELDS`)
   에서 그 단계에 쓰는 칸만 읽는다. 사람 이름이 드는 칸(참여연구원·제안자·책임자 …)은 표에 없다.
   방법 칸(`role == "method"`)은 특허 출원 전 주의일 때 AI 에게 주지 않는다.
6. 보고서의 중간·완료(`report_phase`): 별지 제6호서식(「연구완료 (중간) 보고서」)은 두 보고서가 같은
   서식을 쓰고 서식 안에 둘을 가르는 칸이 없다 — 사용자가 과제 폴더에서 고른
   값(`content.report_phase`,
   `domain/rules/report_phase`)을 먼저 쓰고, 고른 값이 없는 기존 문서만 제목 규칙("중간"만 → 중간,
   "완료"·"최종"만 → 완료). 그래도 모르면 홍보문 화면이 묻는다(`ASK_PHASE`).
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal

from rra.domain.models.form import FormSection, FormSpec
from rra.domain.models.promo import PROMO_STAGES, STAGE_LABELS, PromoStage
from rra.domain.rules import forms as form_rules
from rra.domain.rules import invented_claims
from rra.domain.rules import report_phase as report_rules
from rra.domain.rules.planned_lines import without_planned

# ── 1. 기본 단계 ─────────────────────────────────────────
_DEFAULT_BY_PROJECT: dict[str, PromoStage] = {
    "proposal": "start",
    "review": "start",
    "plan": "start",
    "running": "interim",
    "done": "final",
}
UNKNOWN_STAGE = "홍보 단계는 시작·중간·종료 가운데 하나입니다."


class StageInputError(ValueError):
    """규칙에 맞지 않는 단계 입력 — 문구는 화면에 그대로 보인다(422)."""


def default_stage(project_stage: object) -> PromoStage:
    """과제 단계 → 기본 홍보 단계. 모르는 과제 단계는 시작(가장 조심스러운 쪽 — 결과를 쓰지
    않는다)."""
    return _DEFAULT_BY_PROJECT.get(str(project_stage or ""), "start")


def clean_stage(value: object) -> PromoStage:
    if value not in PROMO_STAGES:
        raise StageInputError(UNKNOWN_STAGE)
    return value  # type: ignore[return-value]


def stage_label(stage: str) -> str:
    return STAGE_LABELS.get(stage, STAGE_LABELS["final"])


def stage_line(stage: str) -> str:
    """화면 맨 위·한글 파일 첫 줄."""
    return f"홍보 단계: {stage_label(stage)}"


# ── 2. 특허 출원 전 주의 ─────────────────────────────────
CAUTION_TITLE = "출원 전 기술 세부 내용 공개 주의"
CAUTION_TEXT = (
    "특허 출원 전에는 기술 방법의 세부를 홍보문에 넣지 마십시오. 이 홍보문은 목표·기대효과 위주로 "
    "썼고, 기술 방법 칸의 내용은 AI 에게 주지 않았습니다."
)
CAUTION_STAGES: frozenset[str] = frozenset({"start", "interim"})
FILED_NOTICE = "출원 이후 추가된 개선 내용은 공개 전 확인"
PatentNotice = Literal["none", "caution", "filed_notice"]
PATENT_NOTICES: tuple[PatentNotice, ...] = ("none", "caution", "filed_notice")


def notice_line(notice: PatentNotice) -> str:
    """특허 안내 → 화면의 한 줄(없으면 빈 글)."""
    if notice == "caution":
        return f"{CAUTION_TITLE} — {CAUTION_TEXT}"
    return FILED_NOTICE if notice == "filed_notice" else ""


def patent_notice(
    stage: str, has_patent_docs: bool, filed: bool, chose_patent: bool
) -> PatentNotice:
    """출원 완료 표시 → 단계와 관계없이 filed_notice(시작·중간·종료 모두 안내 한 줄). 표시가 없으면
    시작·중간에서만 (특허 문서 OR 예상 성과 특허) → caution, 그 밖(종료 포함) none."""
    if filed:
        return "filed_notice"
    if stage not in CAUTION_STAGES:
        return "none"
    return "caution" if (has_patent_docs or chose_patent) else "none"


def needs_patent_caution(
    stage: str, has_patent_docs: bool, filed: bool, chose_patent: bool
) -> bool:
    """출원 전 주의(기술 세부 제외)를 거는가 — `patent_notice(...) == "caution"`."""
    return patent_notice(stage, has_patent_docs, filed, chose_patent) == "caution"


# ── 3. 공개 확인 ─────────────────────────────────────────
CONFIRM_LABEL = "홍보해도 되는 과제임을 확인했습니다"
CONFIRM_NEEDED = "홍보해도 되는 과제인지 확인해 주십시오."


def needs_confirm(stage: str, basis: str) -> bool:
    """시작·중간, 그리고 과제 폴더 문서로 만든 종료 홍보문. 공시 요약문(이미 공개된 글)은
    확인 없음."""
    return stage in CAUTION_STAGES or basis == "project"


# ── 4. 단계별 문장 규칙 ──────────────────────────────────
DROP_RESULT = "result_claim"  # 시작: 결과·성과·완료 표현
DROP_NOT_PLAN = "not_plan"  # 시작: 끝맺음이 계획·목표 꼴이 아닌 서술 문장
DROP_FINAL = "final_claim"  # 중간: "최종 성과"처럼 읽히는 표현
DROP_METHOD = "method_detail"  # 특허 출원 전 주의: 방법 칸에만 나오는 낱말
STAGE_DROP_REASONS: tuple[str, ...] = (DROP_RESULT, DROP_NOT_PLAN, DROP_FINAL, DROP_METHOD)

# 지난 일·완료 꼴 — "했다·됐다·높였다·줄었다·이뤘다 …"(끝이든 가운데든). "하였·되었"은 "였·었"이
# 잡는다
_PAST = re.compile(
    r"(?:었|았|였|했|됐|냈|켰|췄|뤘|웠|렸|졌|왔|쳤|봤|줬|섰|놨)"
    r"(?:다|고|으며|습니다|으나|지만|던|는데|기에|음|어요|죠)"
)
# 결과를 꾸미는 꼴 — "개발된 기술", "구축한 시스템"(지난 일), "입증된 효과"
_DONE_ADNOMINAL = re.compile(
    r"(?:개발|구축|완성|완료|달성|입증|검증|확보|적용|도입|개선|향상|절감|단축|상용화|실용화|성공)"
    r"\s*(?:된|한)(?=\s|$|[,.])"
)
# 바뀐 결과를 꾸미는 꼴 — "빨라진 점검", "높아진 정확도", "줄어든 시간", "늘어난 구간"
_CHANGED = re.compile(r"[가-힣](?:라|아|어|워|해|와)진(?=\s|$|[,.])|줄어든|늘어난|낮아진")
# 결과 낱말 — 뒤에 계획·목표 말이 오면("완료를 목표로", "달성할 계획") 결과가 아니다
_RESULT_WORD = re.compile(
    r"(?:성공|완료|완성|달성|입증|결실)"
    r"(?![을를이가은는의]?\s*(?:목표|계획|예정|추진|방침|위해|위한|위하))"
    r"(?!\s*(?:할|하고자|하기|하는|하려|하도록|될|되도록|키로|시킬|시키))"
)
# 늘 결과로 읽히는 말 — "성과(확산 제외)", "성공적", "성공리", "결실", "효과를 거두"
_RESULT_ALWAYS = re.compile(r"성과(?!\s*확산)|성공\s*적|성공리|결실|이뤄냈|이루어냈|해냈")
# 끝난 일 — "이미"(낱말로만 — "이미지"는 아님), "마친·마치고·끝난·끝나·끝낸·끝내" 같은 관형·연결
# 꼴(검토 반영 — 원문에 있어도 버린다). 조건절 "끝나면·끝내면·마치면"은 앞으로의 일이라 결과가
# 아니다
_FINISHED = re.compile(
    r"(?<![가-힣])이미(?![가-힣])|마친|마치고|마치어|끝난|끝나(?!면)|끝낸|끝내(?!면)|끝마친"
    r"|마무리\s*(?:한|된|하고|되어)"
)
# 짧은 칸의 결과 명사형 끝 — 동사 어간 + 함·됨("판독 시스템 구축함", "효과를 확인함", "개발
# 완료됨").
# "결함·포함·위함" 같은 명사·의존 꼴은 아니다(검토 반영 — 목록으로 좁힘)
RESULT_NOUN_VERBS: tuple[str, ...] = tuple(
    "구축 개발 확인 완료 완성 달성 검증 적용 마련 도입 입증 확보 개선 향상 절감 단축 수행 설치 "
    "제작 구현 시행 보급 정립 성공 종료 실시".split()
)
_DONE_NOUN_END = re.compile(
    rf"(?:{'|'.join(RESULT_NOUN_VERBS)})\s*(?:함|됨|하였음|되었음)\s*[.!。]?\s*$"
)
# 계획·목표 끝맺음 (서술 문장의 끝)
_PLAN_END = re.compile(
    r"(?:"
    r"(?:계획|예정|방침|목표|구상)\s*(?:이다|입니다|이며|이고|임|다)"
    r"|목표로\s*(?:한다|합니다)"
    r"|고자\s*(?:한다|합니다)"
    r"|추진\s*(?:한다|합니다|할\s*계획이다)"
    r"|(?:착수|나선)\s*(?:한다|합니다|다)"
    r"|나섭니다"
    r"|기대\s*(?:된다|됩니다|한다|합니다)"
    r")\s*[.!。]?\s*$"
)


# 계획서의 배경 문장 끝맺음 — "~하고 있다"·"~되고 있습니다"·"~늘고 있음"·"~한 실정이다"
_BACKGROUND_END = re.compile(r"(?:고\s*있(?:다|습니다|음)|실정(?:이다|입니다))\s*[.!。]?\s*$")
_SENTENCE_SPLIT = re.compile(r"(?<=[.!?。])\s+")


def _sentence_key(text: str) -> str:
    return invented_claims.squash(str(text or "")).rstrip(".!。")


def source_sentences(texts: Iterable[str]) -> frozenset[str]:
    """계획서(자료) 문장 — 공백을 없애고 끝 문장부호를 뗀 꼴. 시작 홍보의 배경 문장 완화에 쓴다."""
    out: set[str] = set()
    for text in texts:
        for part in _SENTENCE_SPLIT.split(str(text or "")):
            key = _sentence_key(part)
            if key:
                out.add(key)
    return frozenset(out)


# 계획서의 목표·연구내용 칸에 그대로 있는 현재형 계획 서술("~을 개발한다/구축한다/수행한다")과
# 필요성 칸에
# 그대로 있는 "~이 필요하다/필요합니다" — 계획서는 앞으로 할 일을 적는 문서라 결과 표현이 아니다
# (2026-12-21 소유자 결정). 칸이 다르거나 원문에 없으면 남기지 않는다
_PLAN_ACT_END = re.compile(r"(?:개발|구축|수행)\s*(?:한다|합니다)\s*[.!。]?\s*$")
_NEED_END = re.compile(r"필요\s*(?:하다|합니다)\s*[.!。]?\s*$")
# 원문 칸 표 — 서식 항목 key (연구계획서 = 세칙 별지 제3호, 제안서 = 별지 제2호의 대응 칸)
GOAL_CONTENT_FIELDS: dict[str, frozenset[str]] = {
    "research_plan": frozenset({"final_goal", "yearly_goals"}),  # 최종목표, 연도별 목표 및 내용
    "proposal": frozenset({"objective", "method"}),  # 연구목적, 연구 방법 및 주요내용
}
NEED_FIELDS: dict[str, frozenset[str]] = {
    # 1. 연구개발 필요성 (1)~(3)
    "research_plan": frozenset({"importance_economic", "importance_technical", "importance_other"}),
    # 2. 연구배경 및 목적(제안사유) — 정책적·기술적 중요도
    "proposal": frozenset({"policy_importance", "tech_importance"}),
}


@dataclass(frozen=True)
class StartSource:
    """시작 홍보 문장 완화에 쓰는 계획서(없으면 제안서) 원문 문장 — 정규화한 꼴(`_sentence_key`).
    `all` = 어느 칸이든(배경 문장 "~하고 있다"), `goal` = 목표·연구내용 칸, `need` = 필요성 칸."""

    all: frozenset[str] = frozenset()
    goal: frozenset[str] = frozenset()
    need: frozenset[str] = frozenset()


def start_source(items: Iterable[MaterialItem], *, caution: bool = False) -> StartSource:
    """자료 칸 → 칸별 원문 문장. 특허 출원 전 주의면 방법 칸은 뺀다(AI 에게도 주지 않는 칸)."""
    every: list[str] = []
    goal: list[str] = []
    need: list[str] = []
    for item in items:
        if caution and item.role == "method":
            continue
        every.extend(item.lines)
        if item.key in GOAL_CONTENT_FIELDS.get(item.source, frozenset()):
            goal.extend(item.lines)
        if item.key in NEED_FIELDS.get(item.source, frozenset()):
            need.extend(item.lines)
    return StartSource(
        all=source_sentences(every), goal=source_sentences(goal), need=source_sentences(need)
    )


def start_problem(
    text: str, *, short: bool, source: StartSource | frozenset[str] = StartSource()
) -> str | None:
    """시작 홍보 문장·칸의 문제(이유 코드) — 없으면 None. `short` = 제목·부제·장면·자막 같은 짧은 칸
    (명사형 허용). 서술 문장(본문·내레이션)은 끝맺음이 계획·목표 꼴이어야 한다 — 다만 계획서 원문에
    그대로 있는(`source`, 정규화 뒤 같은 문장) 배경 문장("~하고 있다"·"~한 실정이다")은 남긴다
    (2026-12-21 측정 뒤 완화 — 지어낸 계획서 셋에서 절반 넘게 버려졌다). 결과·성과 표현은 원문에
    있어도 버린다."""
    flat = " ".join(str(text or "").split())
    if not flat:
        return None
    if (
        _PAST.search(flat)
        or _DONE_ADNOMINAL.search(flat)
        or _CHANGED.search(flat)
        or _RESULT_WORD.search(flat)
        or _RESULT_ALWAYS.search(flat)
        or _FINISHED.search(flat)
        or (short and _DONE_NOUN_END.search(flat))
    ):
        return DROP_RESULT
    if not short and not _PLAN_END.search(flat):
        src = source if isinstance(source, StartSource) else StartSource(all=frozenset(source))
        key = _sentence_key(flat)
        if _BACKGROUND_END.search(flat) and key in src.all:
            return None
        if _PLAN_ACT_END.search(flat) and key in src.goal:
            return None  # 목표·연구내용 칸 원문의 "~을 개발한다/구축한다/수행한다"
        if _NEED_END.search(flat) and key in src.need:
            return None  # 필요성 칸 원문의 "~이 필요하다/필요합니다"
        return DROP_NOT_PLAN
    return None


# 중간 홍보에서 "최종 성과"처럼 읽히는 표현 — 자료에 있어도 버린다
_FINAL_CLAIM = re.compile(
    r"최종\s*(?:성과|결과|결론|산출물|완료|달성)"
    r"|(?:완료|완성|마무리|완수|종료|완결)\s*(?:했|하였|됐|되었|지었|지어)"
    r"|(?:완료|완성|완수)\s*(?:된|한)(?=\s|$|[,.])"
    r"|마무리\s*(?:된|한)(?=\s|$|[,.])"
    r"|성공적으로\s*(?:마|끝|완료|종료)"
    r"|(?:모두|모든\s*목표\s*를?|목표\s*를?\s*모두|전부)\s*달성"
    r"|목표\s*를?\s*(?:달성했|달성하였|달성됐|이뤘|이루었)"
    r"|연구\s*를?\s*(?:마쳤|마치었|끝냈|끝마쳤)"
    # 검토 반영 — "최종 목표 달성", "판독 기술 개발을 마쳤다", "목표를 모두 이뤘다", "1차년도 목표를
    # 100%
    # 달성하였다"(자료에 있어도 버린다)
    r"|최종\s*목표\s*(?:를|을)?\s*달성"
    r"|(?:개발|연구|과제)\S*\s*마(?:쳤|치었)"  # "1차 현장 시험을 마쳤다"는 중간 진행 사항
    r"|모두\s*(?:이뤘|이루었|이룩)"
    r"|목표[^.!?。]{0,30}?달성(?:했|하였|됐|되었|함|됨)"
)


def interim_problem(text: str) -> str | None:
    """중간 홍보 문장·칸의 문제 — "최종 성과"처럼 읽히는 표현이면 DROP_FINAL."""
    flat = " ".join(str(text or "").split())
    if flat and _FINAL_CLAIM.search(flat):
        return DROP_FINAL
    return None


# ── 특허 출원 전 주의: 방법 칸에만 나오는 낱말 ───────────────
_HANGUL_WORD = re.compile(r"[가-힣]{2,}")
_LATIN_WORD = re.compile(r"(?<![A-Za-z0-9])[A-Za-z][A-Za-z0-9\-]{1,}(?![A-Za-z0-9])")
# 동사·형용사 끝 — 떼고 남은 말(두 글자 이상)을 낱말로 본다("분석하여" → "분석")
_VERB_TAILS: tuple[str, ...] = tuple(
    sorted(
        (
            "하여 하고 하는 하며 한다 하기 해서 하면 하지 할 한 함 했다 하였다 된다 되는 되어 되고 "
            "되며 되면 된 될 됨 시키는 시켜 시킨 적인 적으로 적 이다 이며 이고 인 으로 로 "
            "하 되 해 돼"
        ).split(),
        key=len,
        reverse=True,
    )
)
# 어느 칸에나 흔한 말 — 기술 세부로 보지 않는다
_COMMON_TERMS: frozenset[str] = frozenset(
    (
        "기술 개발 연구 시스템 방법 방안 분석 활용 적용 개선 구축 수행 추진 운영 관리 점검 데이터 "
        "자료 결과 성과 효과 목표 내용 현장 철도 선로 과제 계획 단계 기반 통한 위한 대한 관련 이용 "
        "사용 확보 향상 효율 정확도 모델 설계 시험 검증 평가 조사 수집 측정 구성 도출 제시 마련 "
        "정립 확인 비교 검토 작성 제작 처리 정보 기능 장치 설비 차량 노선 구간 사업 업무 부서 "
        "공사 연구원 기존 신규 국내 해외 자체 주요 세부 전체 일부 각각 이상 이하 대상 범위 기간 "
        "연도 차년도 최종 중간 현황 문제 필요 개선안 기준 절차 체계 지침 매뉴얼 프로그램"
    ).split()
)


def _norm_word(word: str) -> str:
    w = invented_claims.stem(word)
    for tail in _VERB_TAILS:
        if w.endswith(tail) and len(w) - len(tail) >= 2:
            return w[: -len(tail)]
    return w


def _terms(text: str) -> list[str]:
    out: list[str] = []
    for word in _HANGUL_WORD.findall(text or ""):
        w = _norm_word(word)
        if len(w) >= 2 and w not in _COMMON_TERMS and w not in out:
            out.append(w)
    for word in _LATIN_WORD.findall(text or ""):
        if any(c.isupper() for c in word) and word not in out:  # 영문 약어·고유 이름 꼴만
            out.append(word)
    return out


def method_only_terms(
    method_texts: Iterable[str], other_texts: Iterable[str], *, limit: int = 60
) -> list[str]:
    """방법 칸에 나오고 목표·기대효과·배경 칸에는 없는 낱말(두 글자 이상 한글 낱말·영문 약어) —
    나온 순서로, 상한까지. 흔한 말(`_COMMON_TERMS`)은 빼고, 다른 칸에 같은 말(띄어쓰기 무시)이
    있으면 뺀다."""
    hay = invented_claims.squash(" ".join(t for t in other_texts if t)).lower()
    out: list[str] = []
    for text in method_texts:
        for term in _terms(text):
            if term in out or invented_claims.squash(term).lower() in hay:
                continue
            out.append(term)
            if len(out) >= limit:
                return out
    return out


def method_terms_in(text: str, terms: Sequence[str]) -> list[str]:
    """글에 든 방법 칸 낱말(띄어쓰기 무시)."""
    flat = invented_claims.squash(text or "").lower()
    return [t for t in terms if t and invented_claims.squash(t).lower() in flat]


def method_warning(terms: Sequence[str]) -> str | None:
    """사람 편집 경고(저장은 막지 않는다 — 사람 책임)."""
    if not terms:
        return None
    return "기술 세부로 보이는 낱말: " + ", ".join(terms[:10]) + (" …" if len(terms) > 10 else "")


# ── 5. 자료 칸 표 ────────────────────────────────────────
Role = Literal["background", "goal", "period", "effect", "progress", "result", "method"]
ROLE_LABELS: dict[str, str] = {
    "background": "추진 배경",
    "goal": "목표",
    "period": "기간",
    "effect": "기대효과",
    "progress": "진행 상황",
    "result": "결과",
    "method": "연구 방법·내용",
}


@dataclass(frozen=True)
class FieldRef:
    key: str  # 서식 항목 key
    role: Role
    column: str | None = None  # 표 칸이면 그 열 key 만 읽는다


# 연구계획서(세칙 별지 제3호서식) — 시작 홍보. 참여연구원 표(이름)·추진체계(부서)·예산은 읽지 않는다
PLAN_FIELDS: tuple[FieldRef, ...] = (
    FieldRef("importance_economic", "background"),
    FieldRef("importance_technical", "background"),
    FieldRef("importance_other", "background"),
    FieldRef("final_goal", "goal"),
    FieldRef("yearly_goals", "goal", "goal"),
    FieldRef("period", "period"),
    FieldRef("effect_economic", "effect"),
    FieldRef("effect_technical", "effect"),
    FieldRef("effect_other", "effect"),
    FieldRef("utilization_plan", "effect"),
    FieldRef("dissemination", "effect"),
    FieldRef("differentiation", "method"),
    FieldRef("yearly_goals", "method", "content"),
    FieldRef("yearly_goals", "method", "scope"),
    FieldRef("schedule", "method", "content"),
)
# 앱 제안서(세칙 별지 제2호서식) — 연구계획서가 없을 때의 시작 홍보. 제안자 칸은 읽지 않는다
PROPOSAL_FIELDS: tuple[FieldRef, ...] = (
    FieldRef("policy_importance", "background"),
    FieldRef("tech_importance", "background"),
    FieldRef("strategy_alignment", "background"),
    FieldRef("objective", "goal"),
    FieldRef("expected_management", "effect"),
    FieldRef("expected_technology", "effect"),
    FieldRef("expected_standing", "effect"),
    FieldRef("utilization", "effect"),
    FieldRef("method", "method"),
)
# 연구완료(중간) 보고서(세칙 별지 제6호서식) — 중간·종료 홍보. 책임자·참여연구원·성과 표(이름)는
# 읽지 않는다
REPORT_FIELDS: tuple[FieldRef, ...] = (
    FieldRef("background", "background"),
    FieldRef("goal", "goal"),
    FieldRef("period", "period"),
    FieldRef("plan_changes", "progress"),
    FieldRef("results", "result"),
    FieldRef("outcome_economic", "result"),
    FieldRef("outcome_technical", "result"),
    FieldRef("outcome_other", "result"),
    FieldRef("utilization_plan", "effect"),
    FieldRef("dissemination", "effect"),
    FieldRef("main_content", "method"),
)
SOURCE_FIELDS: dict[str, tuple[FieldRef, ...]] = {
    "research_plan": PLAN_FIELDS,
    "proposal": PROPOSAL_FIELDS,
    "report": REPORT_FIELDS,
}
SOURCE_FORMS: dict[str, str] = {
    "research_plan": "bylaw_annex03",
    "proposal": "bylaw_annex02",
    "report": "bylaw_annex06",
}
SOURCE_LABELS: dict[str, str] = {
    "research_plan": "연구계획서",
    "proposal": "제안서",
    "report": "보고서",
    "slides": "중간보고회 발표자료",
}
# 중간보고회 발표자료(보고회 발표자료 초안, meeting=interim)의 슬라이드 key → 역할.
# "추진 경과"는 보고서의 주요 연구내용에서 온다 — 방법 칸으로 본다
SLIDE_ROLES: dict[str, Role] = {
    "purpose": "goal",
    "progress": "method",
    "results": "result",
    "next": "effect",
}
STAGE_SOURCES: dict[str, tuple[str, ...]] = {
    "start": ("research_plan", "proposal"),
    "interim": ("report", "slides"),
    "final": ("report",),
}


@dataclass(frozen=True)
class MaterialItem:
    source: str  # research_plan·proposal·report·slides
    title: str  # 칸 이름(화면·프롬프트용)
    role: Role
    text: str
    lines: tuple[str, ...] = ()  # 칸의 원문 줄(문단·표 칸 하나씩) — 배경 문장 대조에 쓴다
    key: str = ""  # 서식 항목 key — 어느 칸의 원문인지(목표·내용·필요성 칸 대조)


def _lines(section: FormSection, value: Any, column: str | None) -> list[str]:
    try:
        v = form_rules.normalize_value(section, value)
    except ValueError:
        return []
    if section.kind == "text":
        return [v] if isinstance(v, str) and v.strip() else []
    if section.kind == "paragraphs":
        return [x for x in without_planned(v or []) if isinstance(x, str) and x.strip()]
    if section.kind == "table" and column:
        return [
            str(row.get(column, "")).strip()
            for row in v or []
            if isinstance(row, Mapping) and str(row.get(column, "")).strip()
        ]
    return []


def _one_line(text: str) -> str:
    return " ".join(str(text or "").split())


def material_items(source: str, spec: FormSpec, values: Mapping[str, Any]) -> list[MaterialItem]:
    """서식 값 → 그 단계에 쓰는 칸의 글(표에 적힌 칸만, 빈 칸은 뺀다)."""
    out: list[MaterialItem] = []
    for ref in SOURCE_FIELDS.get(source, ()):
        section = spec.section(ref.key)
        if section is None:
            continue
        lines = [_one_line(x) for x in _lines(section, values.get(ref.key), ref.column)]
        # 줄마다 한 문장으로 — 마침표 없는 명사형 줄("운전 기준 마련")이 다음 줄과 한 문장으로 붙지
        # 않게
        text = " ".join(x if x.endswith((".", "!", "?", "。")) else f"{x}." for x in lines if x)
        if not text:
            continue
        title = section.title
        if ref.column:
            col = next((c.title for c in section.columns if c.key == ref.column), ref.column)
            title = f"{section.title} — {col}"
        out.append(
            MaterialItem(
                source=source,
                title=title,
                role=ref.role,
                text=text,
                lines=tuple(x for x in lines if x),
                key=ref.key,
            )
        )
    return out


def slides_items(content: Mapping[str, Any] | None) -> list[MaterialItem]:
    """중간보고회 발표자료 content → 슬라이드 글머리(자리 표시는 뺀다). 중간보고회가 아니면
    빈 목록."""
    if not isinstance(content, Mapping) or content.get("meeting") != "interim":
        return []
    out: list[MaterialItem] = []
    for slide in content.get("slides") or []:
        if not isinstance(slide, Mapping):
            continue
        role = SLIDE_ROLES.get(str(slide.get("key") or ""))
        if role is None:
            continue
        bullets = [
            _one_line(b.get("text", ""))
            for b in slide.get("bullets") or []
            if isinstance(b, Mapping) and _one_line(b.get("text", ""))
        ]
        if bullets:
            title = _one_line(slide.get("title", "")) or ROLE_LABELS[role]
            out.append(
                MaterialItem(source="slides", title=title, role=role, text=" ".join(bullets))
            )
    return out


def material_text(items: Sequence[MaterialItem], *, caution: bool, chars: int) -> str:
    """AI 에게 주는 자료이자 허용 글 — 칸마다 한 줄 "[종류 · 칸] 글". 특허 출원 전 주의면 방법 칸을
    뺀다. 상한까지(넘는 부분은 자른다)."""
    lines = [
        f"[{SOURCE_LABELS.get(i.source, i.source)} · {i.title}] {i.text}"
        for i in items
        if not (caution and i.role == "method")
    ]
    return "\n".join(lines)[:chars]


def method_terms_of(items: Sequence[MaterialItem], *, limit: int) -> list[str]:
    method = [i.text for i in items if i.role == "method"]
    other = [i.text for i in items if i.role != "method"]
    return method_only_terms(method, other, limit=limit)


# ── 6. 보고서의 중간·완료 ─────────────────────────────────
def report_phase(
    title: object, content: Mapping[str, Any] | None = None
) -> Literal["interim", "final"] | None:
    """보고서가 중간인가 완료인가 — 사용자가 고른 값(`content.report_phase`) → 없으면 제목 규칙 →
    그래도 모르면 None(홍보문 화면이 묻는다). 규칙은 `domain/rules/report_phase.phase_of`."""
    return report_rules.phase_of(content, title)[0]


ASK_PHASE = (
    "중간 보고서인지 완료 보고서인지 고르십시오 — 고르면 그 보고서에도 남겨 다음에 다시 "
    "묻지 않습니다."
)


NO_START_DOCS = (
    "이 과제에는 시작 홍보문을 만들 문서가 없습니다 — 연구계획서나 제안서 초안을 먼저 "
    "만들어 주십시오."
)
NO_INTERIM_DOCS = (
    "이 과제에는 중간 홍보문을 만들 문서가 없습니다 — 과제 폴더 '보고서 (중간·완료)'에서 중간 "
    "보고서로 고른, 내용이 있는 보고서를 붙이거나 중간보고회 발표자료를 먼저 만들어 주십시오."
)
NO_FINAL_DOCS = (
    "이 과제에는 종료 홍보문을 만들 보고서가 없습니다 — 과제 폴더 '보고서 (중간·완료)'에서 완료 "
    "보고서로 고른, 내용이 있는 보고서를 붙이거나 공시 요약문에서 고르십시오."
)
EMPTY_REPORT = "내용이 없어 홍보문 자료로 쓰이지 않습니다"
NO_PROJECT = "시작·중간 홍보문은 과제 폴더에서 만듭니다 — 과제를 고르십시오."
UNKNOWN_SOURCE = "고를 수 없는 자료입니다 — 목록에 있는 문서만 고를 수 있습니다."
SUMMARY_WITH_STAGE = "공시 요약문은 종료 단계에서만 고를 수 있습니다."
NO_SOURCE_FOR_STAGE: dict[str, str] = {
    "start": NO_START_DOCS,
    "interim": NO_INTERIM_DOCS,
    "final": NO_FINAL_DOCS,
}


# ── 7. 프롬프트의 단계 지시 ──────────────────────────────
STAGE_GUIDE: dict[str, str] = {
    "start": (
        "시작 — 과제를 막 시작한다. 결과·성과·완료를 쓰지 않는다(아직 없다). 서술 문장은 모두 "
        '"~할 계획이다", "~할 예정이다", "~을 목표로 한다", "~하고자 한다", "~을 추진한다" 꼴로 '
        "끝낸다. 목표 수치는 자료에 있는 것만 쓴다."
    ),
    "interim": (
        "중간 — 과제를 하는 중이다. 자료에 적힌 진행 상황과 중간 결과만 쓴다. 자료에 없는 결과는 "
        '쓰지 않는다. "최종 성과", "완료했다", "마무리했다", "모두 달성" 처럼 끝난 일로 '
        "읽히는 말은 "
        "쓰지 않는다."
    ),
    "final": "종료 — 끝난 과제다. 자료에 있는 결과만 쓴다.",
}
CAUTION_GUIDE = (
    "특허 출원 전이다 — 기술 방법의 세부(어떻게 만드는지·구성·알고리즘·수치 조건)는 쓰지 않는다. "
    "목표와 기대효과 위주로 쓴다."
)
