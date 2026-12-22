"""연구과제 홍보문 초안 규칙 (ADR 0106, 덧붙임 — 시작·중간·종료) — 순수 함수. 흐름은
`application/usecases/promo.py`, 단계 규칙은 `domain/rules/promo_stages.py`.

1. 종료 단계에서 고를 수 있는 공시 요약문(`ineligible`): 공시완료 폴더에서 적재한 **공시용
요약문**만 —
   `raw.origin == "own_docs"`, 공시용(`raw.disclosed` 가 거짓이 아님), `visibility == "public"`
   (일반 요약문은 internal 로 적재된다 — 어떤 계정에도 나오지 않는다), 원문 비공개 아님, 오늘
   유효(만료
   아님), 완료(`raw.status` 가 있으면 "completed", 연구기간 끝이 있으면 오늘 이전), **원문공개 칸이
   있음**
   (원문공개 여부를 알 수 없는 요약문은 빼고 목록 아래 건수만 보인다). 목록에서 빠지고 id 로 직접
   보내도
   거절(같은 문구 — 없는 것과 구별하지 않는다).
2. 허용 글(`allowed_text`): 요약문의 제목·본문에서 **사람 이름·연락처를 뺀** 글. AI 에게 주는 자료도
   이 글이다 — 이름은 AI 에게 가지 않는다(홍보문은 대외용이라 개인 이름을 쓰지 않는다).
3. 문장 검증(`drop_reason`) — 모든 AI 문장·칸이 지난다:
   모양(길이·내부 번호·기호·한자) → 인용(누구의 말 — 따옴표·"…라고 말했다" 꼴) → 연락처
   (전화·메일·"문의") → 사람 이름(요약문에서 찾은 이름·호칭 앞 이름) → 지어낸 주장
   (`invented_claims.invented` — 허용 글 = 그 요약문 글만, 600자로 잘라서) → 요약문에 없는 성과
   낱말(특허·수상·상용화·절감 …).
4. 세 갈래(`build_drafts`): 보도자료(제목·부제·본문, 문의처는 늘 빈칸), 사내 소식(제목·짧은 본문),
   영상 대본(장면·자막·내레이션 표). 검증을 지나지 못한 칸은 빈칸, 문장은 뺀다.
5. 사람 편집(`apply_edit`·공용 경로 `apply_full_content`): 문장 글만 바꾼다(갈래·문의처·근거는
   그대로). 요약문에 없는 수치(같은 값·같은 단위, 한글 수사 포함)가 든 글은 거절.
6. 한글 파일(`promo_file`): 정리본 — 첫 줄 "홍보 단계: 시작|중간|종료", 초안 안내·근거 출처·갈래별
칸,
   영상 대본은 표. 그리기는 `PromoRendererPort`(어댑터 `adapters/rendering/promo_hwpx`).
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Collection, Iterable, Mapping, Sequence
from datetime import date
from typing import Any

from rra.domain.models import Document
from rra.domain.models.promo import (
    KIND_LABELS,
    MAX_BODY_SENTENCES,
    MAX_SCENE_CHARS,
    MAX_SCENES,
    MAX_SENTENCE_CHARS,
    MAX_TITLE_CHARS,
    PROMO_KINDS,
    STAGE_LABELS,
    AiOutcome,
    DropCounts,
    NewsDraft,
    PressDraft,
    PromoContent,
    PromoFile,
    PromoFileBlock,
    PromoSettings,
    PromoSource,
    StageMeta,
    VideoDraft,
    VideoScene,
)
from rra.domain.rules import invented_claims
from rra.domain.rules import promo_stages as stages
from rra.domain.rules import trend_report as tr
from rra.domain.rules.doc_refs import has_internal_id
from rra.domain.rules.foreign_script import foreign_script_chars
from rra.domain.rules.outcomes import strip_html
from rra.domain.rules.trust import escape_untrusted

DOC_KIND = "promo"
FEATURE = "promo"
META_KEY = "promo_source"
OWN_DOCS_ORIGIN = "own_docs"
SUMMARY_SOURCE = "alio"  # 공시 요약문의 자료원(Document.source)
INVENTED_CHARS = 600  # invented_claims 에 넘기는 글 길이(긴 글은 다른 갈래 정규식이 느리다)

DRAFT_NOTICE = "초안 — 홍보 담당 확인 전 배포하지 마십시오"
NOT_ELIGIBLE = "고를 수 없는 요약문입니다 — 완료된 과제의 공시 요약문만 고를 수 있습니다."
NO_KINDS = "만들 글을 하나 이상 고르십시오(보도자료·사내 소식·영상 대본)."
UNKNOWN_KIND = "모르는 갈래입니다."
SHOWN_NAME = "연구과제 홍보문"
CREATE_ELSEWHERE = "연구과제 홍보문은 연구과제 홍보문 화면의 [초안 만들기]로만 만듭니다."
BAD_SHAPE_EDIT = "연구과제 홍보문 내용의 모양이 올바르지 않습니다."
NOT_MADE_EDIT = "만들지 않은 갈래는 고칠 수 없습니다 — '{kind}'."
LONG_EDIT = "'{kind}'의 글 하나는 {limit}자까지입니다."
MANY_EDIT = "'{kind}'의 문장(장면)은 {limit}개까지입니다."
NEW_NUMBER_EDIT = "요약문에 없는 수치가 있습니다 — '{shown}'. 요약문에 있는 수치만 쓸 수 있습니다."
CONTACT_EDIT = "문의처는 이 화면에서 적지 않습니다 — 한글 파일에서 담당자가 적습니다."


class PromoInputError(ValueError):
    """화면에 보일 말을 담은 입력 오류(422)."""


# ── 1. 고를 수 있는 자료 ───────────────────────────────────
INELIGIBLE_REASONS: tuple[str, ...] = (
    "missing",
    "not_summary",
    "general_summary",
    "internal",
    "expired",
    "not_completed",
    "closed_original",
    "unknown_disclosure",
)
CLOSED_MARK = "비공개"


def ineligible(
    doc: Document | None,
    today: date,
    disclosure_ok: Collection[str] = frozenset(),
    alio_closed: Collection[str] = frozenset(),
) -> str | None:
    """고를 수 없는 이유(INELIGIBLE_REASONS) — 고를 수 있으면 None. `disclosure_ok` = "공개 확인"이
    켜진 요약문 doc_id(관리자가 켰거나 알리오 자료로 채운 것) — 원문공개 칸이 없는 것
    (`unknown_disclosure`)만 풀어 준다(비공개 표시·internal·미완료 등 다른 이유는 그대로).
    `alio_closed` = 알리오 자료에서 원문 비공개로 확인된 요약문 doc_id(ADR 0107) — 원문공개 칸이
    없는 요약문이 여기 있으면 켬 목록에 있어도 `closed_original`(잠금이 이긴다)."""
    if doc is None:
        return "missing"
    raw = doc.raw or {}
    if raw.get("origin") != OWN_DOCS_ORIGIN:
        return "not_summary"
    if raw.get("disclosed") is False:
        return "general_summary"  # 공시용이 없어 일반 요약문을 적재한 과제
    if (doc.visibility or "public") != "public":
        return "internal"
    disclosure = raw.get("disclosure")
    status_text = disclosure.get("status") if isinstance(disclosure, Mapping) else None
    if isinstance(status_text, str) and CLOSED_MARK in status_text:
        return "closed_original"  # 원문 보고서가 비공개인 과제(요약문만 공시)
    if not doc.is_valid_on(today):
        return "expired"
    status = raw.get("status")
    if isinstance(status, str) and status and status != "completed":
        return "not_completed"
    if doc.project_period is not None and doc.project_period[1] > today:
        return "not_completed"
    if not (isinstance(status_text, str) and status_text.strip()):
        if doc.doc_id in alio_closed:
            return "closed_original"  # 요약문에는 칸이 없지만 알리오에서 비공개로 확인됐다
        if doc.doc_id not in disclosure_ok:
            return "unknown_disclosure"  # 원문공개 칸이 없다 — 비공개 과제인지 알 수 없어 뺀다
    return None


NOT_UNKNOWN = (
    "원문공개 여부를 알 수 없는 공시 요약문만 공개 확인을 켜고 끌 수 있습니다 — "
    "비공개 표시·사내 전용·진행 중인 요약문은 켜도 목록에 나오지 않습니다."
)


def unknown_notice(count: int) -> str | None:
    """종료 단계 고르기 목록 아래 안내."""
    return f"원문공개 여부를 알 수 없어 뺀 요약문 {count}건" if count > 0 else None


def year_of(doc: Document) -> int | None:
    """연도 — 연구기간 끝 해, 없으면 공개일 해."""
    if doc.project_period is not None:
        return doc.project_period[1].year
    return doc.pub_date.year if doc.pub_date else None


def _one_line(text: object) -> str:
    return " ".join(str(text or "").split())


def query_text(q: object, *, max_chars: int) -> str:
    """과제명 검색어 — 한 줄, 상한까지(넘는 부분은 자른다 — 검색어일 뿐이다)."""
    return _one_line(q)[:max_chars]


def title_rank(title: str, query: str) -> int:
    """검색어 낱말이 제목에 든 수 — 많을수록 앞(같으면 검색 순위대로)."""
    flat = invented_claims.squash(title).lower()
    return sum(1 for w in query.lower().split() if w and w in flat)


def source_row(doc: Document) -> dict[str, Any]:
    """고르기 목록의 한 줄 — 과제명·연도·부서·연구책임자 표기(요약문에 적힌 그대로, ADR 0071).
    연구책임자 표기는 목록에만 보이고 홍보문에는 쓰지 않는다."""
    raw = doc.raw or {}
    pi = raw.get("pi")
    return {
        "title": _one_line(doc.title),
        "year": year_of(doc),
        "department": _one_line(doc.department),
        "pi": _one_line(pi) if isinstance(pi, str) else "",
        "project_type": _one_line(raw.get("project_type")),
    }


# ── 2. 허용 글 (사람 이름·연락처를 뺀 요약문) ─────────────────
# 사람 머리말 — 이 말이 머리(또는 쌍점 앞)에 있는 줄·조각은 통째로 뺀다(C4 검토). 뒤에 한글이
# 붙은 말("연구자는"·"책임자가")은 본문 문장이라 머리말이 아니다
_PERSON_LABEL = re.compile(
    r"(?:연구책임자|과제책임자|연구책임|책임자|선임연구원|책임연구원|수석연구원|주임연구원|공동연구원"
    r"|참여\s*연구원|참여연구진|연구참여자|연구진|연구자|연구담당자|담당자|작성자|저자|발표자)"
    r"(?![가-힣])"
)
# 줄 머리의 글머리표·번호("* ", "- ", "1. ", "□ ")
_BULLET = re.compile(r"\A[\s*\-•·○□■◦▪▶>]*(?:\d{1,2}\s*[.)]\s*)?")
# 머리말 앞에 와도 되는 것 — 줄 머리, "/"·","·"(" 다음
_LABEL_LEAD = re.compile(r"(?:\A|[/,(（]\s*)\Z")
_LABEL_TAIL = re.compile(r"\A\s*[:：]")
_SEGMENT = re.compile(
    r"\s+·\s+"
)  # 공개 요약 머리 줄 "[공개 요약] 기본과제 · 연구책임자 … · 부서 …"
_LABEL_ONLY_REST = re.compile(r"[\s:：()（）/,\-*•·]+")
MAX_LABEL_SEGMENT = 120  # 이보다 긴 조각은 본문 문장으로 본다
# 이름 자리에 흔히 오는 말 — 사람 이름이 아니다
_NOT_NAMES: frozenset[str] = frozenset(
    "부서 소속 성명 이름 및 등 외 외부 내부 없음 미정 해당 기타 공동 위탁 과제 과제유형 연구유형 "
    "연구팀 연구진 연구자 저자 작성자 책임자 연구책임 담당자 선임 책임 수석 주임 박사 교수 팀장 "
    "처장 원장 실장 부장 연구원 연구처 기본과제 수시과제 일반과제 전화 메일 이메일 연락처 내선 "
    "팩스 휴대폰".split()
)
# 부서·기관 이름 꼴 — 이름이 아니다
_ORG_TAIL = (
    "처",
    "실",
    "단",
    "부",
    "팀",
    "과",
    "원",
    "센터",
    "본부",
    "연구소",
    "공사",
    "기관",
    "대학",
)
_NAME_WORD = re.compile(r"[가-힣]+")
_PHONE = re.compile(r"(?<!\d)0\d{1,2}[-.)\s]?\d{3,4}[-.\s]?\d{4}(?!\d)")
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_SPACES = re.compile(r"[ \t]+")


def _is_person_segment(segment: str) -> bool:
    if len(segment) > MAX_LABEL_SEGMENT:
        return False
    lead = _BULLET.match(segment)
    head = lead.end() if lead else 0
    for m in _PERSON_LABEL.finditer(segment):
        before = segment[head : m.start()]
        if _LABEL_LEAD.search(before) or _LABEL_TAIL.match(segment[m.end() :]):
            return True
    return False


def _label_only(segment: str) -> bool:
    """머리말만 있는 줄("* 저자", "연구진 :") — 이름은 다음 줄에 있다."""
    return not _LABEL_ONLY_REST.sub("", _PERSON_LABEL.sub("", segment))


def _name_tokens(segment: str) -> list[str]:
    out: list[str] = []
    for word in _NAME_WORD.findall(_PERSON_LABEL.sub(" ", segment)):
        if not 2 <= len(word) <= 4 or word in _NOT_NAMES or word.endswith(_ORG_TAIL):
            continue
        for w in (word, invented_claims.stem(word)):
            if len(w) >= 2 and w not in _NOT_NAMES and w not in out:
                out.append(w)
    return out


def split_people(text: str) -> tuple[str, list[str]]:
    """(사람 줄을 뺀 글, 그 줄들에서 찾은 이름). 사람 머리말이 든 줄(공개 요약 머리 줄은 " · " 로
    나눈 조각)은 통째로 빼고, 머리말만 있는 줄이면 바로 다음 줄도 뺀다. 뺀 줄의 두~네 글자 한글
    낱말(부서·일반어 제외)은 이름으로 본다."""
    kept: list[str] = []
    names: list[str] = []
    take_next = False

    def add(found: Iterable[str]) -> None:
        for n in found:
            if n not in names:
                names.append(n)

    for line in (text or "").splitlines():
        if take_next and line.strip():
            take_next = False
            add(_name_tokens(line))
            continue
        segments = _SEGMENT.split(line)
        left: list[str] = []
        for seg in segments:
            if _is_person_segment(seg):
                add(_name_tokens(seg))
                if _label_only(seg):
                    take_next = True
                continue
            left.append(seg)
        if left:
            kept.append(" · ".join(left) if len(segments) > 1 else left[0])
    return "\n".join(kept), names


def name_terms(texts: Iterable[str]) -> list[str]:
    """요약문에서 찾은 사람 이름 — 사람 머리말 줄의 이름(`split_people`)과 호칭 앞 이름
    (`invented_claims.person_names`)."""
    out: list[str] = []
    for text in texts:
        if not text:
            continue
        _, found = split_people(text)
        for name in [*found, *invented_claims.person_names(text)]:
            if name not in _NOT_NAMES and name not in out:
                out.append(name)
    return out


def scrub(text: str, names: Sequence[str]) -> str:
    """사람 줄·이름·전화·메일을 지운 글(줄은 지킨다)."""
    out, _ = split_people(text or "")
    out = _EMAIL.sub("", _PHONE.sub("", out))
    for name in sorted(names, key=len, reverse=True):
        out = re.sub(rf"(?<![가-힣]){re.escape(name)}", "", out)
    return "\n".join(_SPACES.sub(" ", line).strip() for line in out.splitlines()).strip()


def doc_texts(doc: Document) -> list[str]:
    raw = doc.raw or {}
    pi = raw.get("pi")
    pi_line = f"연구책임자 {pi}" if isinstance(pi, str) and pi.strip() else ""
    return [doc.title or "", doc.body or doc.abstract or "", pi_line]


def prepare(doc: Document, *, chars: int) -> tuple[PromoSource, str, list[str]]:
    """저장소 문서 → (근거 요약문 표시 정보, 허용 글, 이름). 허용 글은 사람 줄·이름·연락처를 뺀
    제목 + 본문(상한까지) — AI 에게 주는 자료도 이 글이다. 허용 글·이름은 저장하지 않는다."""
    names = name_terms(doc_texts(doc))
    body = doc.body or doc.abstract or ""
    text = scrub(f"{doc.title}\n{body}", names)[:chars]
    source = PromoSource(
        doc_id=doc.doc_id,
        title=scrub(_one_line(doc.title), names),
        year=year_of(doc),
        department=_one_line(doc.department),
    )
    return source, text, names


def source_meta(source: PromoSource) -> dict[str, Any]:
    """문서 meta — 다시 고를 때 필요한 최소 값(요약문 번호·제목·연도·부서)만."""
    return {META_KEY: source.model_dump(mode="json")}


def read_source(meta: Mapping[str, Any] | None) -> PromoSource:
    raw = (meta or {}).get(META_KEY)
    if not isinstance(raw, Mapping):
        return PromoSource()
    try:
        return PromoSource.model_validate(dict(raw))
    except ValueError:
        return PromoSource()


# ── 3. 문장 검증 ──────────────────────────────────────────
DROP_SHAPE = "shape"
DROP_QUOTE = "quote"
DROP_CONTACT = "contact"
DROP_PERSON = "person"
DROP_ACHIEVEMENT = "achievement"
DROP_REASONS: tuple[str, ...] = (
    DROP_SHAPE,
    DROP_QUOTE,
    DROP_CONTACT,
    DROP_PERSON,
    *(r for r in invented_claims.REASONS if r != "person"),
    DROP_ACHIEVEMENT,
    *stages.STAGE_DROP_REASONS,
)
# 누구의 말 — 따옴표로 묶은 말, "…라고/…다고 말했다·밝혔다·했다 …", "…다며", "…겠다는",
# "관계자는·책임자는 …" 꼴(따옴표 없는 지어낸 발언 — C4 검토)
_QUOTE = re.compile(
    r"[\"'“”‘’]"
    r"|(?:다|요|라|까)\s*고\s*(?:말|밝|강조|전했|전하|설명|덧붙|언급|당부|소감|약속|포부|했|하였|답|주장)"
    r"|(?:다|라)\s*며(?![가-힣])|겠다는|겠다고"
    r"|(?:관계자|책임자)(?:는|가|은|이|도)?(?![가-힣])"
    r"|의지를\s*보|소감을|포부를|인터뷰"
)
_CONTACT = re.compile(r"문의|연락처|이메일|e-?mail", re.IGNORECASE)
_CONTACT_EDIT = re.compile(r"문의\s*[:：]|문의처|연락처|이메일|e-?mail", re.IGNORECASE)
_ODD_MARKS = re.compile(r"[<>{}\[\]#*`|\\]")
# 요약문에 없으면 쓰지 않는 성과·실적 낱말·어간 — 요약문에 같은 말이 있을 때만 통과(띄어쓰기 무시)
ACHIEVEMENT_TERMS: tuple[str, ...] = (
    *"특허 논문 수상 인증 실적 표창 선정 상용화 실용화 기술이전 사업화".split(),
    *"수출 매출 계약 성공 달성 입증 절감 단축 감소 증가 향상 호평 주목".split(),
    # 성과 동사 어간·과장 말(C4 검토) — "줄었다"·"높였다"·"적용됐다"·"상을 받았다"·"처음"·"세계"
    *"줄었 줄였 줄어들 높였 높아졌 높아진 빨라졌 빨라진".split(),
    *"적용됐 적용되었 도입 확인됐 확인되었".split(),
    *"발표 상을받 처음 세계 전국 크게 대폭 아낄 아꼈 절약 효과가".split(),
)


def clean_text(text: object) -> str:
    """AI·사람 글 정리 — HTML·자료 태그 조각·강조 기호·표식·내부 번호를 지우고 한 줄로."""
    return tr.clean_text(strip_html(str(text or "")))


def drop_reason(
    text: str, allowed: str, names: Sequence[str] = (), *, limit: int = MAX_SENTENCE_CHARS
) -> str | None:
    """AI 문장·칸을 버려야 하는 이유(없으면 None). 허용 글 = 그 요약문 글만."""
    if not text or len(text) > limit or has_internal_id(text):
        return DROP_SHAPE
    if foreign_script_chars(text) or _ODD_MARKS.search(text):
        return DROP_SHAPE
    if _QUOTE.search(text):
        return DROP_QUOTE
    if _CONTACT.search(text) or _PHONE.search(text) or _EMAIL.search(text):
        return DROP_CONTACT
    flat = invented_claims.squash(text)
    if any(invented_claims.squash(n) in flat for n in names if n):
        return DROP_PERSON
    if invented_claims.person_names(text):
        return DROP_PERSON
    found = invented_claims.invented(
        text[:INVENTED_CHARS], [allowed], terms=future_plan_phrases(text)
    )
    if found is not None:
        return found
    hay = invented_claims.squash(allowed)
    if any(term in flat and term not in hay for term in ACHIEVEMENT_TERMS):
        return DROP_ACHIEVEMENT
    return None


# "만들 계획"·"줄일 계획" — 미래 관형형(받침 ㄹ) 뒤의 계획·전략은 이름이 아니라 "~할 계획" 꼴이다.
# 공용 규칙(`grounding.named_references`)은 이것을 정책·계획 이름으로 보아 버린다 — 시작 홍보는 모든
# 문장이 "~할 계획이다" 꼴이므로, 그 구절만 허용 낱말로 넘긴다(다른 이름 검사는 그대로)
_FUTURE_PLAN = re.compile(r"([가-힣]+)\s+(계획|전략|방침|예정)(?=[가-힣]{0,4}(?:[\s.,!?]|$))")


def _ends_with_rieul(word: str) -> bool:
    last = word[-1] if word else ""
    return "가" <= last <= "힣" and (ord(last) - 0xAC00) % 28 == 8


def future_plan_phrases(text: str) -> list[str]:
    """문장 속 "~ㄹ 계획" 구절(받침 ㄹ 낱말 + 계획·전략·방침·예정)."""
    return [
        f"{m.group(1)} {m.group(2)}"
        for m in _FUTURE_PLAN.finditer(text or "")
        if _ends_with_rieul(m.group(1))
    ]


_SENTENCE_END = re.compile(r"(?<=[.!?。])\s+")


def split_sentences(value: object) -> list[str]:
    """AI 본문(글 목록 또는 글 하나) → 문장 목록(정리한 글)."""
    items = value if isinstance(value, list) else [value] if isinstance(value, str) else []
    out: list[str] = []
    for item in items:
        if not isinstance(item, str):
            continue
        for part in _SENTENCE_END.split(item):
            text = clean_text(part)
            if text:
                out.append(text)
    return out


def stage_drop_reason(
    text: str,
    stage: str,
    *,
    short: bool,
    method_terms: Sequence[str] = (),
    source: stages.StartSource | frozenset[str] = frozenset(),
) -> str | None:
    """공통 검증(`drop_reason`) 다음의 단계 규칙 — 시작은 계획 꼴만·결과 표현 없음, 중간은 "최종
    성과"처럼 읽히는 표현 없음, 특허 출원 전 주의면 방법 칸에만 나오는 낱말 없음."""
    if stage == "start":
        found = stages.start_problem(text, short=short, source=source)
        if found:
            return found
    elif stage == "interim":
        found = stages.interim_problem(text)
        if found:
            return found
    if method_terms and stages.method_terms_in(text, method_terms):
        return stages.DROP_METHOD
    return None


class _Checker:
    def __init__(
        self,
        allowed: str,
        names: Sequence[str],
        *,
        stage: str = "final",
        method_terms: Sequence[str] = (),
        source: stages.StartSource | frozenset[str] = frozenset(),
    ):
        self.source = source  # 계획서 원문 문장(시작 단계 배경 문장 완화)
        self.allowed = allowed
        self.names = list(names)
        self.stage = stage
        self.method_terms = list(method_terms)  # 특허 출원 전 주의일 때만 준다
        self.drops: Counter[str] = Counter()

    def _reason(self, text: str, *, limit: int, short: bool) -> str | None:
        reason = drop_reason(text, self.allowed, self.names, limit=limit)
        if reason is None:
            reason = stage_drop_reason(
                text, self.stage, short=short, method_terms=self.method_terms, source=self.source
            )
        return reason

    def line(self, value: object, *, limit: int, short: bool = True) -> str:
        """한 칸(제목·부제·장면 칸) — 지나면 정리한 글, 아니면 빈칸."""
        text = clean_text(value)
        if not text:
            return ""
        reason = self._reason(text, limit=limit, short=short)
        if reason is not None:
            self.drops[reason] += 1
            return ""
        return text

    def body(self, value: object, *, keep: int) -> list[str]:
        out: list[str] = []
        for text in split_sentences(value):
            reason = self._reason(text, limit=MAX_SENTENCE_CHARS, short=False)
            if reason is not None:
                self.drops[reason] += 1
                continue
            if text in out:
                continue
            if len(out) >= keep:
                break  # 상한 밖은 버린 문장으로 세지 않는다
            out.append(text)
        return out


def _part(data: Mapping[str, Any], kind: str) -> Mapping[str, Any]:
    value = data.get(kind)
    return value if isinstance(value, Mapping) else {}


def build_drafts(
    data: Mapping[str, Any] | None,
    kinds: Sequence[str],
    allowed: str,
    names: Sequence[str],
    settings: PromoSettings,
    *,
    stage: str = "final",
    method_terms: Sequence[str] = (),
    source: stages.StartSource | frozenset[str] = frozenset(),
) -> tuple[dict[str, Any], DropCounts]:
    """AI JSON → 고른 갈래의 초안(검증을 지난 것만) + 버린 수. `method_terms` 는 특허 출원 전
    주의일 때만(그 낱말이 든 문장·칸은 버린다)."""
    data = data if isinstance(data, Mapping) else {}
    check = _Checker(allowed, names, stage=stage, method_terms=method_terms, source=source)
    out: dict[str, Any] = {}
    if "press" in kinds:
        p = _part(data, "press")
        out["press"] = PressDraft(
            title=check.line(p.get("title"), limit=MAX_TITLE_CHARS),
            subtitle=check.line(p.get("subtitle"), limit=MAX_TITLE_CHARS),
            body=check.body(p.get("body"), keep=settings.press_sentences),
        )
    if "news" in kinds:
        n = _part(data, "news")
        out["news"] = NewsDraft(
            title=check.line(n.get("title"), limit=MAX_TITLE_CHARS),
            body=check.body(n.get("body"), keep=settings.news_sentences),
        )
    if "video" in kinds:
        scenes: list[VideoScene] = []
        raw_scenes = _part(data, "video").get("scenes")
        for item in raw_scenes if isinstance(raw_scenes, list) else []:
            if not isinstance(item, Mapping):
                continue
            scene = VideoScene(
                scene=check.line(item.get("scene"), limit=MAX_SCENE_CHARS),
                caption=check.line(item.get("caption"), limit=MAX_SCENE_CHARS),
                narration=check.line(item.get("narration"), limit=MAX_SCENE_CHARS, short=False),
            )
            if not (scene.caption or scene.narration):
                continue  # 자막도 내레이션도 남지 않은 장면은 뺀다
            if len(scenes) >= settings.video_scenes:
                break
            scenes.append(scene)
        out["video"] = VideoDraft(scenes=scenes)
    drops = DropCounts(by_reason={k: v for k, v in check.drops.items() if v})
    return out, drops


def has_text(drafts: Mapping[str, Any]) -> bool:
    """남은 본문 문장·장면이 하나라도 있는가."""
    press, news, video = drafts.get("press"), drafts.get("news"), drafts.get("video")
    return bool(
        (press is not None and press.body)
        or (news is not None and news.body)
        or (video is not None and video.scenes)
    )


def clean_kinds(kinds: Iterable[object] | None) -> list[str]:
    """고른 갈래 — 정해진 순서로, 같은 것은 한 번. 비었거나 모르는 갈래면 PromoInputError."""
    picked: set[str] = set()
    for k in kinds or ():
        if k not in PROMO_KINDS:
            raise PromoInputError(UNKNOWN_KIND)
        picked.add(str(k))
    if not picked:
        raise PromoInputError(NO_KINDS)
    return [k for k in PROMO_KINDS if k in picked]


# ── 프롬프트 ─────────────────────────────────────────────
_KIND_GUIDE: dict[str, str] = {
    "press": (
        '"press": {"title": "보도자료 제목", "subtitle": "부제", "body": ["문장", …]} — 본문은 '
        "{n}문장 이내"
    ),
    "news": '"news": {"title": "사내 소식 제목", "body": ["문장", …]} — 짧게 {n}문장 이내',
    "video": (
        '"video": {"scenes": [{"scene": "화면에 보일 장면 설명", "caption": "자막", '
        '"narration": "내레이션"}, …]} — {n}장면 이내'
    ),
}


_BASIS_TAG: dict[str, str] = {"summary": "summary", "project": "project"}


def build_prompt(
    text: str,
    kinds: Sequence[str],
    settings: PromoSettings,
    *,
    stage: str = "final",
    basis: str = "summary",
    caution: bool = False,
) -> str:
    """AI 에게 주는 글 — 허용 글(사람 줄·이름·연락처를 뺀 자료)만, 비신뢰 구획으로. 단계 지시와
    (특허 출원 전 주의면) 기술 세부 금지 지시를 머리에 둔다."""
    counts = {
        "press": settings.press_sentences,
        "news": settings.news_sentences,
        "video": settings.video_scenes,
    }
    wanted = "\n".join(f"- {_KIND_GUIDE[k].replace('{n}', str(counts[k]))}" for k in kinds)
    names = ", ".join(KIND_LABELS[k] for k in kinds)
    guide = stages.STAGE_GUIDE.get(stage, stages.STAGE_GUIDE["final"])
    if caution:
        guide += "\n" + stages.CAUTION_GUIDE
    head = "[공시 요약문]" if basis == "summary" else "[과제 문서]"
    tag = _BASIS_TAG.get(basis, "summary")
    return (
        f"[홍보 단계]\n{guide}\n\n"
        f"[만들 글]\n{names}\n\n"
        f"[출력 칸]\n{wanted}\n\n"
        f"{head}\n"
        f'<doc basis="{tag}">\n{escape_untrusted(text)}\n</doc>\n'
    )


# ── 4. 저장 모양 ─────────────────────────────────────────
def new_content(
    kinds: Sequence[str],
    drafts: Mapping[str, Any],
    drops: DropCounts,
    ai: AiOutcome,
    *,
    stage: str = "final",
) -> PromoContent:
    return PromoContent(
        stage=stage,  # type: ignore[arg-type]
        kinds=list(kinds),  # type: ignore[arg-type]
        press=drafts.get("press") if "press" in kinds else None,
        news=drafts.get("news") if "news" in kinds else None,
        video=drafts.get("video") if "video" in kinds else None,
        ai=ai,
        dropped=drops,
    )


def read_content(content: Mapping[str, Any] | None) -> PromoContent:
    """저장된 content → 모델. 모양이 깨졌으면 빈 홍보문 — 예외를 내지 않는다. 고른 갈래의 칸이
    비어 있으면 빈 초안을 채운다(화면·한글 파일이 갈래마다 칸을 그린다)."""
    try:
        parsed = PromoContent.model_validate(dict(content or {}))
    except ValueError:
        parsed = PromoContent()
    kinds = [k for k in PROMO_KINDS if k in parsed.kinds]
    return parsed.model_copy(
        update={
            "kinds": kinds,
            "press": (parsed.press or PressDraft()) if "press" in kinds else None,
            "news": (parsed.news or NewsDraft()) if "news" in kinds else None,
            "video": (parsed.video or VideoDraft()) if "video" in kinds else None,
        }
    )


def doc_title(title: str, stage: str = "final") -> str:
    """새 문서 제목 — "연구과제 홍보문(시작) — 과제명". 기존 문서의 제목은 고쳐 쓰지 않는다."""
    head = f"{SHOWN_NAME}({STAGE_LABELS.get(stage, STAGE_LABELS['final'])})"
    return f"{head} — {title}"[:200] if title else head


# ── 5. 사람 편집 ─────────────────────────────────────────
def _edit_line(value: object, kind: str, limit: int) -> str:
    raw = _one_line(value)
    if len(raw) > limit:
        raise PromoInputError(LONG_EDIT.format(kind=KIND_LABELS[kind], limit=limit))
    return clean_text(raw)


def _edit_lines(value: object, kind: str) -> list[str]:
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise PromoInputError(BAD_SHAPE_EDIT)
    out = [t for t in (_edit_line(v, kind, MAX_SENTENCE_CHARS) for v in value) if t]
    if len(out) > MAX_BODY_SENTENCES:
        raise PromoInputError(MANY_EDIT.format(kind=KIND_LABELS[kind], limit=MAX_BODY_SENTENCES))
    return out


def new_numbers(text: str, allowed: str) -> list[str]:
    """요약문에 없는 수치 표기 — 같은 값·같은 단위(`invented_claims.unmatched_numbers`)와
    한글 수사."""
    hay = invented_claims.squash(allowed)
    found = invented_claims.unmatched_numbers(text, [allowed])
    found += [
        k for k in invented_claims.korean_numbers(text) if invented_claims.squash(k) not in hay
    ]
    return found


QUOTE_EDIT = (
    "누구의 말(인용)은 넣을 수 없습니다 — 따옴표나 '…라고 말했다'·'…다며' 꼴을 빼 주십시오."
)
CONTACT_TEXT_EDIT = (
    "연락처(전화·메일·문의처)는 넣을 수 없습니다 — 한글 파일에서 홍보 담당이 적습니다."
)
PERSON_EDIT = "사람 이름은 넣을 수 없습니다 — 홍보문은 대외용이라 개인 이름을 쓰지 않습니다."


def edit_problem(text: str, allowed: str, names: Sequence[str] = ()) -> str | None:
    """사람이 고친 글 하나의 문제(화면 문구) — 연락처·인용·사람 이름·요약문에 없는 수치.
    성과 낱말은 보지 않는다(사람 책임 — 화면 맨 위 "홍보 담당 확인 전 배포하지 마십시오")."""
    if _CONTACT_EDIT.search(text) or _PHONE.search(text) or _EMAIL.search(text):
        return CONTACT_TEXT_EDIT
    if _QUOTE.search(text):
        return QUOTE_EDIT
    flat = invented_claims.squash(text)
    if any(invented_claims.squash(n) in flat for n in names if n):
        return PERSON_EDIT
    if invented_claims.person_names(text):
        return PERSON_EDIT
    found = new_numbers(text, allowed)
    if found:
        return NEW_NUMBER_EDIT.format(shown=found[0])
    return None


def _check_edits(texts: Iterable[str], allowed: str, names: Sequence[str]) -> None:
    for text in texts:
        problem = edit_problem(text, allowed, names)
        if problem:
            raise PromoInputError(problem)


def content_text(content: PromoContent) -> str:
    """지금 초안의 글 전부 — 공용 저장 경로에서 요약문을 다시 읽을 수 없을 때의 허용 글(이미 검증을
    지난 글이라 그 안의 수치는 요약문에 있던 것이다)."""
    parts: list[str] = []
    if content.press is not None:
        parts += [content.press.title, content.press.subtitle, *content.press.body]
    if content.news is not None:
        parts += [content.news.title, *content.news.body]
    if content.video is not None:
        parts += [t for s in content.video.scenes for t in (s.scene, s.caption, s.narration)]
    return "\n".join(p for p in parts if p)


def apply_edit(
    content: PromoContent,
    edits: Mapping[str, Any],
    *,
    allowed: str,
    names: Sequence[str] = (),
) -> PromoContent:
    """사람이 고친 글 → 새 content. 바꿀 수 있는 것은 **만든 갈래의 글**(제목·부제·본문 문장·
    장면 칸)뿐 — 갈래를 더하거나 문의처를 적을 수 없다. 보낸 갈래만 바뀐다. 글마다
    `edit_problem`(연락처·인용·사람 이름·요약문에 없는 수치)에 걸리면 PromoInputError. 빈 글의
    문장·빈 장면은 지운 것으로 본다."""
    if not isinstance(edits, Mapping):
        raise PromoInputError(BAD_SHAPE_EDIT)
    update: dict[str, Any] = {}
    touched: list[str] = []
    for kind in PROMO_KINDS:
        if kind not in edits or edits[kind] is None:
            continue
        if kind not in content.kinds:
            raise PromoInputError(NOT_MADE_EDIT.format(kind=KIND_LABELS[kind]))
        part = edits[kind]
        if not isinstance(part, Mapping):
            raise PromoInputError(BAD_SHAPE_EDIT)
        if kind == "press":
            if _one_line(part.get("contact")):
                raise PromoInputError(CONTACT_EDIT)
            draft: Any = PressDraft(
                title=_edit_line(part.get("title"), kind, MAX_TITLE_CHARS),
                subtitle=_edit_line(part.get("subtitle"), kind, MAX_TITLE_CHARS),
                body=_edit_lines(part.get("body", []), kind),
            )
            touched += [draft.title, draft.subtitle, *draft.body]
        elif kind == "news":
            draft = NewsDraft(
                title=_edit_line(part.get("title"), kind, MAX_TITLE_CHARS),
                body=_edit_lines(part.get("body", []), kind),
            )
            touched += [draft.title, *draft.body]
        else:
            scenes_in = part.get("scenes", [])
            if not isinstance(scenes_in, list):
                raise PromoInputError(BAD_SHAPE_EDIT)
            scenes: list[VideoScene] = []
            for item in scenes_in:
                if not isinstance(item, Mapping):
                    raise PromoInputError(BAD_SHAPE_EDIT)
                scene = VideoScene(
                    scene=_edit_line(item.get("scene"), kind, MAX_SCENE_CHARS),
                    caption=_edit_line(item.get("caption"), kind, MAX_SCENE_CHARS),
                    narration=_edit_line(item.get("narration"), kind, MAX_SCENE_CHARS),
                )
                if scene.scene or scene.caption or scene.narration:
                    scenes.append(scene)
            if len(scenes) > MAX_SCENES:
                raise PromoInputError(MANY_EDIT.format(kind=KIND_LABELS[kind], limit=MAX_SCENES))
            draft = VideoDraft(scenes=scenes)
            touched += [t for s in scenes for t in (s.scene, s.caption, s.narration)]
        update[kind] = draft
    _check_edits((t for t in touched if t), allowed, names)
    revised = content.model_copy(update=update)
    if all(getattr(revised, k) == getattr(content, k) for k in update):
        return content  # 같은 글 — 편집 표시도 바꾸지 않는다
    return revised.model_copy(update={"edited": True})


def apply_full_content(content: PromoContent, submitted: Mapping[str, Any]) -> PromoContent:
    """공용 문서 저장 경로(`PUT /v1/docs/{id}` — 내용을 통째로 보낸다)의 규칙. 받는 것은 갈래별
    글뿐이고 앱이 정한 칸(갈래 목록·AI 상태·버린 수·편집 표시)은 지금 문서의 값을 둔다. 문장 규칙은
    전용 경로와 같은 `apply_edit` — 다만 이 경로는 요약문을 다시 읽을 수 없어(동기 규칙) 허용 글이
    **지금 초안의 글**이다(새 수치는 지금 초안에 있는 것만)."""
    if not isinstance(submitted, Mapping):
        raise PromoInputError(BAD_SHAPE_EDIT)
    edits = {k: submitted.get(k) for k in content.kinds if submitted.get(k) is not None}
    return apply_edit(content, edits, allowed=content_text(content))


# ── 6. 표시·한글 파일 ─────────────────────────────────────
_DROP_LABELS: dict[str, str] = {
    "shape": "글 모양",
    "quote": "인용문",
    "contact": "연락처",
    "person": "사람 이름",
    "source": "출처",
    "korean_number": "수치",
    "number": "수치",
    "org": "기관 이름",
    "latin_name": "고유명사",
    "url": "주소",
    "policy_name": "정책·사업 이름",
    "superlative": "실적형 표현",
    "achievement": "자료에 없는 성과",
    "result_claim": "결과·성과 표현",
    "not_plan": "계획 꼴이 아닌 문장",
    "final_claim": "최종 성과처럼 읽히는 표현",
    "method_detail": "기술 세부",
}


def dropped_notice(drops: DropCounts, basis: str = "summary") -> str | None:
    total = drops.total
    if not total:
        return None
    kinds: list[str] = []
    for reason in drops.by_reason:
        label = _DROP_LABELS.get(reason)
        if label and label not in kinds:
            kinds.append(label)
    why = f" ({'·'.join(kinds)})" if kinds else ""
    if basis == "summary":
        return f"요약문에서 확인되지 않아 뺀 문장·칸 {total}개{why}"
    return f"자료에서 확인되지 않았거나 단계 규칙에 맞지 않아 뺀 문장·칸 {total}개{why}"


def ai_notice(
    ai: AiOutcome, *, has_drafts: bool, reason_label: str | None = None, basis: str = "summary"
) -> str | None:
    if not ai.called:
        return None
    if not ai.ok:
        why = f" ({reason_label})" if reason_label else ""
        return (
            f"AI 초안을 만들지 못했습니다{why}. 빈 칸에 직접 적거나 [다시 만들기]를 눌러 주십시오."
        )
    if not has_drafts:
        where = (
            "요약문에서 확인되지 않아"
            if basis == "summary"
            else ("자료에서 확인되지 않았거나 단계 규칙에 맞지 않아")
        )
        return (
            f"AI 가 쓴 문장이 모두 {where} 뺐습니다. 빈 칸에 직접 적거나 [다시 만들기]를 "
            "눌러 주십시오."
        )
    return None


def redraft_failed_notice(reason_label: str | None) -> str:
    why = f" ({reason_label})" if reason_label else ""
    return (
        f"AI 초안을 다시 만들지 못했습니다{why}. 지금 글은 그대로 두었습니다 — "
        "잠시 뒤 다시 눌러 주십시오."
    )


def source_line(source: PromoSource, meta: StageMeta | None = None) -> str:
    """근거 출처 — 공시 요약문이면 과제명·연도(·부서), 과제 문서면 문서 종류·제목."""
    if meta is not None and meta.basis == "project":
        parts = [
            f"{stages.SOURCE_LABELS.get(s.kind, s.kind)}" + (f" 「{s.title}」" if s.title else "")
            for s in meta.sources
        ]
        return "근거: " + (", ".join(parts) if parts else "과제 폴더 문서")
    tail = ", ".join(p for p in (str(source.year or ""), source.department) if p)
    title = f"「{source.title}」" if source.title else "공시 요약문"
    return f"근거: {title} 공시 요약문" + (f" ({tail})" if tail else "")


STAGE_META_KEY = "promo_stage"
CONFIRM_KEY = "promo_confirm"


def stage_meta(meta: Mapping[str, Any] | None) -> StageMeta:
    """문서 meta → 단계 근거. 없는(기존) 문서는 종료·공시 요약문."""
    raw = (meta or {}).get(STAGE_META_KEY)
    if not isinstance(raw, Mapping):
        return StageMeta()
    try:
        return StageMeta.model_validate(dict(raw))
    except ValueError:
        return StageMeta()


def stage_meta_dump(meta: StageMeta) -> dict[str, Any]:
    return {STAGE_META_KEY: meta.model_dump(mode="json")}


def confirmed_at(meta: Mapping[str, Any] | None) -> str | None:
    """공개 확인 시각 — 없으면 None. 확인 기록은 문서 meta 에만(공용 저장 경로가 바꿀 수 없다)."""
    raw = (meta or {}).get(CONFIRM_KEY)
    if isinstance(raw, Mapping) and isinstance(raw.get("at"), str) and raw["at"]:
        return raw["at"]
    return None


def with_confirm(meta: Mapping[str, Any] | None, at: str | None) -> dict[str, Any]:
    """확인을 남기거나(at) 지운(None) meta."""
    out = {k: v for k, v in (meta or {}).items() if k != CONFIRM_KEY}
    if at:
        out[CONFIRM_KEY] = {"at": at}
    return out


VIDEO_COLUMNS: tuple[str, ...] = ("번호", "화면", "자막", "내레이션")


def promo_file(
    content: PromoContent,
    source: PromoSource,
    meta: StageMeta | None = None,
    *,
    notice: str = "none",
) -> PromoFile:
    """한글 파일(정리본)의 글 — 첫 줄 "홍보 단계: …", 둘째 줄 초안 안내, 그다음 뺀 수·출처·(주의)
    → 만든 갈래만. 문의처는 늘 빈칸. 영상 대본은 표."""
    meta = meta or StageMeta()
    lines = [stages.stage_line(content.stage), DRAFT_NOTICE]
    dropped = dropped_notice(content.dropped, meta.basis)
    if dropped:
        lines.append(dropped)
    lines.append(source_line(source, meta))
    if notice == "caution":
        lines.append(f"{stages.CAUTION_TITLE} — {stages.CAUTION_TEXT}")
    # 출원 완료 안내 한 줄(filed_notice)은 화면에만 — 한글 파일에는 넣지 않는다(소유자 결정)
    blocks: list[PromoFileBlock] = []
    if content.press is not None:
        p = content.press
        blocks.append(
            PromoFileBlock(
                title=KIND_LABELS["press"],
                fields=[
                    ("제목", [p.title]),
                    ("부제", [p.subtitle]),
                    ("본문", list(p.body)),
                    ("문의처", [""]),
                ],
            )
        )
    if content.news is not None:
        n = content.news
        blocks.append(
            PromoFileBlock(
                title=KIND_LABELS["news"], fields=[("제목", [n.title]), ("본문", list(n.body))]
            )
        )
    if content.video is not None:
        blocks.append(
            PromoFileBlock(
                title=KIND_LABELS["video"],
                columns=list(VIDEO_COLUMNS),
                rows=[
                    [str(i), s.scene, s.caption, s.narration]
                    for i, s in enumerate(content.video.scenes, start=1)
                ],
            )
        )
    return PromoFile(title=f"{SHOWN_NAME} 초안", lines=lines, blocks=blocks)


# ── 사람 편집의 단계 규칙 경고 (검토 반영 — 저장은 막지 않는다, 사람 책임) ─────
START_WARNING = "시작 단계에 맞지 않는 결과·성과 표현으로 보이는 글"
INTERIM_WARNING = "중간 단계에 맞지 않는 '최종 성과' 표현으로 보이는 글"


def _shown_texts(content: PromoContent) -> list[tuple[str, bool]]:
    """(글, 짧은 칸인가) — 제목·부제·장면·자막은 짧은 칸, 본문·내레이션은 서술 문장."""
    out: list[tuple[str, bool]] = []
    if content.press is not None:
        out += [(content.press.title, True), (content.press.subtitle, True)]
        out += [(t, False) for t in content.press.body]
    if content.news is not None:
        out += [(content.news.title, True)] + [(t, False) for t in content.news.body]
    if content.video is not None:
        for sc in content.video.scenes:
            out += [(sc.scene, True), (sc.caption, True), (sc.narration, False)]
    return [(t, short) for t, short in out if t]


def stage_warning(content: PromoContent) -> str | None:
    """사람이 고친 글(또는 지금 글)에 단계 규칙을 어긴 꼴이 있으면 화면 경고 한 줄 — 시작은 결과
    표현,
    중간은 '최종 성과' 표현. 계획 꼴이 아닌 서술(시작)은 경고하지 않는다(사람이 쓰는 글이다)."""
    found: list[str] = []
    for text, short in _shown_texts(content):
        if content.stage == "start":
            bad = stages.start_problem(text, short=short) == stages.DROP_RESULT
        elif content.stage == "interim":
            bad = stages.interim_problem(text) is not None
        else:
            bad = False
        if bad:
            found.append(text if len(text) <= 40 else text[:39] + "…")
    if not found:
        return None
    head = START_WARNING if content.stage == "start" else INTERIM_WARNING
    more = f" 외 {len(found) - 2}건" if len(found) > 2 else ""
    return f"{head}: " + " / ".join(f"「{t}」" for t in found[:2]) + more
