"""성과 홍보문 초안 규칙 (ADR 0106) — 순수 함수. 흐름은 `application/usecases/promo.py`.

1. 고를 수 있는 자료(`ineligible`): 공시완료 폴더에서 적재한 **공시용 요약문**만 —
   `raw.origin == "own_docs"`, 공시용(`raw.disclosed` 가 거짓이 아님), `visibility == "public"`
   (일반 요약문은 internal 로 적재된다 — 어떤 계정에도 나오지 않는다), 오늘 유효(만료 아님),
   완료(`raw.status` 가 있으면 "completed", 연구기간 끝이 있으면 오늘 이전). 목록에서 빠지고 id 로
   직접 보내도 거절(같은 문구 — 없는 것과 구별하지 않는다).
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
6. 한글 파일(`promo_form`·`hwpx_values`): 정리본 — 안내·근거 요약문 출처·갈래별 칸, 영상 대본은 표.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from datetime import date
from typing import Any

from rra.domain.models import Document
from rra.domain.models.form import FormColumn, FormSection, FormSpec
from rra.domain.models.promo import (
    KIND_LABELS,
    MAX_BODY_SENTENCES,
    MAX_SCENE_CHARS,
    MAX_SCENES,
    MAX_SENTENCE_CHARS,
    MAX_TITLE_CHARS,
    PROMO_KINDS,
    AiOutcome,
    DropCounts,
    NewsDraft,
    PressDraft,
    PromoContent,
    PromoSettings,
    PromoSource,
    VideoDraft,
    VideoScene,
)
from rra.domain.rules import invented_claims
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
CREATE_ELSEWHERE = "성과 홍보문은 성과 홍보문 화면의 [초안 만들기]로만 만듭니다."
BAD_SHAPE_EDIT = "성과 홍보문 내용의 모양이 올바르지 않습니다."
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
)


def ineligible(doc: Document | None, today: date) -> str | None:
    """고를 수 없는 이유(INELIGIBLE_REASONS) — 고를 수 있으면 None."""
    if doc is None:
        return "missing"
    raw = doc.raw or {}
    if raw.get("origin") != OWN_DOCS_ORIGIN:
        return "not_summary"
    if raw.get("disclosed") is False:
        return "general_summary"  # 공시용이 없어 일반 요약문을 적재한 과제
    if (doc.visibility or "public") != "public":
        return "internal"
    if not doc.is_valid_on(today):
        return "expired"
    status = raw.get("status")
    if isinstance(status, str) and status and status != "completed":
        return "not_completed"
    if doc.project_period is not None and doc.project_period[1] > today:
        return "not_completed"
    return None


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
# "연구책임자 홍길동"·"책임연구원: 기술연구처 홍길동" — 머리말과 이름 사이에 띄어쓰기나 쌍점이
# 있어야 한다(붙여 쓴 "연구책임자의" 같은 말을 이름으로 보지 않는다)
_LABELED_NAME = re.compile(
    r"(?:연구책임자|과제책임자|책임연구원|공동연구원|참여연구원|연구담당자|작성자)"
    r"(?:\s*[:：]\s*|\s+)\(?"
    r"(?:[가-힣A-Za-z]+(?:처|실|단|부|팀|과|원|센터|본부|연구소)\s+)?"
    r"([가-힣]{2,4})(?![가-힣])"
)
# 이름 자리에 흔히 오는 일반어 — 사람 이름이 아니다
_NOT_NAMES: frozenset[str] = frozenset(
    "부서 소속 성명 이름 및 등 외 없음 미정 해당 철도연구원 연구원 연구처 기술연구처 경영연구처 "
    "선임 책임 수석 주임 박사 교수 팀장 처장 원장".split()
)
_PHONE = re.compile(r"(?<!\d)0\d{1,2}[-.)\s]?\d{3,4}[-.\s]?\d{4}(?!\d)")
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_SPACES = re.compile(r"[ \t]+")


def name_terms(texts: Iterable[str]) -> list[str]:
    """요약문에서 찾은 사람 이름 — "연구책임자 ○○○" 꼴과 호칭 앞 이름
    (`invented_claims.person_names`)."""
    out: list[str] = []
    for text in texts:
        if not text:
            continue
        for m in _LABELED_NAME.finditer(text):
            name = m.group(1)
            if name not in _NOT_NAMES and name not in out:
                out.append(name)
        for name in invented_claims.person_names(text):
            if name not in _NOT_NAMES and name not in out:
                out.append(name)
    return out


def scrub(text: str, names: Sequence[str]) -> str:
    """이름·전화·메일을 지운 글(줄은 지킨다)."""
    out = _EMAIL.sub("", _PHONE.sub("", text or ""))
    for name in sorted(names, key=len, reverse=True):
        out = re.sub(rf"(?<![가-힣]){re.escape(name)}(?![가-힣])", "", out)
    return "\n".join(_SPACES.sub(" ", line).strip() for line in out.splitlines()).strip()


def doc_texts(doc: Document) -> list[str]:
    raw = doc.raw or {}
    pi = raw.get("pi")
    return [doc.title or "", doc.body or doc.abstract or "", pi if isinstance(pi, str) else ""]


def source_of(doc: Document, *, chars: int) -> PromoSource:
    """저장소 문서 → 근거 요약문(meta 에 둘 것). 허용 글은 이름·연락처를 뺀 제목 + 본문
    (상한까지)."""
    names = name_terms(doc_texts(doc))
    body = doc.body or doc.abstract or ""
    text = scrub(f"{doc.title}\n{body}", names)[:chars]
    return PromoSource(
        doc_id=doc.doc_id,
        title=scrub(_one_line(doc.title), names),
        year=year_of(doc),
        department=_one_line(doc.department),
        text=text,
    )


def source_meta(source: PromoSource, names: Sequence[str]) -> dict[str, Any]:
    """문서 meta — 근거 요약문과 그 요약문에서 찾은 이름(문장 검사용, 화면에 내보내지 않는다)."""
    return {META_KEY: {**source.model_dump(mode="json"), "names": list(names)}}


def read_source(meta: Mapping[str, Any] | None) -> tuple[PromoSource, list[str]]:
    raw = (meta or {}).get(META_KEY)
    if not isinstance(raw, Mapping):
        return PromoSource(), []
    try:
        source = PromoSource.model_validate(dict(raw))
    except ValueError:
        return PromoSource(), []
    names = [n for n in raw.get("names") or [] if isinstance(n, str) and n]
    return source, names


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
)
# 누구의 말 — 따옴표로 묶은 말, "…라고/…다고 말했다·밝혔다·강조했다 …" 꼴
_QUOTE = re.compile(
    r"[\"'“”‘’]|(?:다|요|라|까)\s*고\s*(?:말|밝|강조|전했|전하|설명|덧붙|언급|당부|소감|약속|포부)"
    r"|소감을|포부를|인터뷰"
)
_CONTACT = re.compile(r"문의|연락처|이메일|e-?mail", re.IGNORECASE)
_ODD_MARKS = re.compile(r"[<>{}\[\]#*`|\\]")
# 요약문에 없으면 쓰지 않는 성과·실적 낱말 — 요약문에 같은 낱말이 있을 때만 통과
ACHIEVEMENT_TERMS: tuple[str, ...] = (
    "특허",
    "논문",
    "수상",
    "인증",
    "실적",
    "표창",
    "선정",
    "상용화",
    "실용화",
    "기술이전",
    "사업화",
    "수출",
    "매출",
    "계약",
    "성공",
    "달성",
    "입증",
    "절감",
    "단축",
    "감소",
    "증가",
    "향상",
    "호평",
    "주목",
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
    found = invented_claims.invented(text[:INVENTED_CHARS], [allowed])
    if found is not None:
        return found
    hay = invented_claims.squash(allowed)
    if any(term in flat and term not in hay for term in ACHIEVEMENT_TERMS):
        return DROP_ACHIEVEMENT
    return None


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


class _Checker:
    def __init__(self, allowed: str, names: Sequence[str]):
        self.allowed = allowed
        self.names = list(names)
        self.drops: Counter[str] = Counter()

    def line(self, value: object, *, limit: int) -> str:
        """한 칸(제목·부제·장면 칸) — 지나면 정리한 글, 아니면 빈칸."""
        text = clean_text(value)
        if not text:
            return ""
        reason = drop_reason(text, self.allowed, self.names, limit=limit)
        if reason is not None:
            self.drops[reason] += 1
            return ""
        return text

    def body(self, value: object, *, keep: int) -> list[str]:
        out: list[str] = []
        for text in split_sentences(value):
            reason = drop_reason(text, self.allowed, self.names)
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
) -> tuple[dict[str, Any], DropCounts]:
    """AI JSON → 고른 갈래의 초안(검증을 지난 것만) + 버린 수."""
    data = data if isinstance(data, Mapping) else {}
    check = _Checker(allowed, names)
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
                narration=check.line(item.get("narration"), limit=MAX_SCENE_CHARS),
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


def build_prompt(source: PromoSource, kinds: Sequence[str], settings: PromoSettings) -> str:
    counts = {
        "press": settings.press_sentences,
        "news": settings.news_sentences,
        "video": settings.video_scenes,
    }
    wanted = "\n".join(f"- {_KIND_GUIDE[k].replace('{n}', str(counts[k]))}" for k in kinds)
    names = ", ".join(KIND_LABELS[k] for k in kinds)
    return (
        f"[만들 글]\n{names}\n\n"
        f"[출력 칸]\n{wanted}\n\n"
        "[공시 요약문]\n"
        f'<doc basis="summary">\n{escape_untrusted(source.text)}\n</doc>\n'
    )


# ── 4. 저장 모양 ─────────────────────────────────────────
def new_content(
    kinds: Sequence[str], drafts: Mapping[str, Any], drops: DropCounts, ai: AiOutcome
) -> PromoContent:
    return PromoContent(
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


def doc_title(source: PromoSource) -> str:
    return f"성과 홍보문 — {source.title}"[:200] if source.title else "성과 홍보문"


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


def _check_numbers(texts: Iterable[str], allowed: str) -> None:
    for text in texts:
        found = new_numbers(text, allowed)
        if found:
            raise PromoInputError(NEW_NUMBER_EDIT.format(shown=found[0]))


def apply_edit(content: PromoContent, edits: Mapping[str, Any], *, allowed: str) -> PromoContent:
    """사람이 고친 글 → 새 content. 바꿀 수 있는 것은 **만든 갈래의 글**(제목·부제·본문 문장·
    장면 칸)뿐 — 갈래를 더하거나 문의처를 적을 수 없다. 보낸 갈래만 바뀐다. 요약문에 없는 수치가
    든 글은 PromoInputError. 빈 글의 문장·빈 장면은 지운 것으로 본다."""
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
    _check_numbers((t for t in touched if t), allowed)
    revised = content.model_copy(update=update)
    if all(getattr(revised, k) == getattr(content, k) for k in update):
        return content  # 같은 글 — 편집 표시도 바꾸지 않는다
    return revised.model_copy(update={"edited": True})


def apply_full_content(
    content: PromoContent, submitted: Mapping[str, Any], *, allowed: str
) -> PromoContent:
    """공용 문서 저장 경로(`PUT /v1/docs/{id}` — 내용을 통째로 보낸다)의 규칙. 받는 것은 갈래별
    글뿐이고 앱이 정한 칸(갈래 목록·AI 상태·버린 수·편집 표시)은 지금 문서의 값을 둔다. 문장 규칙은
    전용 경로와 같은 `apply_edit`."""
    if not isinstance(submitted, Mapping):
        raise PromoInputError(BAD_SHAPE_EDIT)
    edits = {k: submitted.get(k) for k in content.kinds if submitted.get(k) is not None}
    return apply_edit(content, edits, allowed=allowed)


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
    "achievement": "요약문에 없는 성과",
}


def dropped_notice(drops: DropCounts) -> str | None:
    total = drops.total
    if not total:
        return None
    kinds: list[str] = []
    for reason in drops.by_reason:
        label = _DROP_LABELS.get(reason)
        if label and label not in kinds:
            kinds.append(label)
    why = f" ({'·'.join(kinds)})" if kinds else ""
    return f"요약문에서 확인되지 않아 뺀 문장·칸 {total}개{why}"


def ai_notice(ai: AiOutcome, *, has_drafts: bool, reason_label: str | None = None) -> str | None:
    if not ai.called:
        return None
    if not ai.ok:
        why = f" ({reason_label})" if reason_label else ""
        return (
            f"AI 초안을 만들지 못했습니다{why}. 빈 칸에 직접 적거나 [다시 만들기]를 눌러 주십시오."
        )
    if not has_drafts:
        return (
            "AI 가 쓴 문장이 모두 요약문에서 확인되지 않아 뺐습니다. 빈 칸에 직접 적거나 "
            "[다시 만들기]를 눌러 주십시오."
        )
    return None


def source_line(source: PromoSource) -> str:
    """근거 요약문 출처 — 과제명·연도(·부서)."""
    tail = ", ".join(p for p in (str(source.year or ""), source.department) if p)
    title = f"「{source.title}」" if source.title else "공시 요약문"
    return f"근거: {title} 공시 요약문" + (f" ({tail})" if tail else "")


_VIDEO_COLUMNS = (
    FormColumn(key="n", title="번호"),
    FormColumn(key="scene", title="화면"),
    FormColumn(key="caption", title="자막"),
    FormColumn(key="narration", title="내레이션"),
)


def promo_form(kinds: Sequence[str]) -> FormSpec:
    """한글 파일 정리본의 항목 — 만든 갈래만. 문의처는 비워 두는 칸(blank)."""
    sections: list[FormSection] = [
        FormSection(key="notice", title="안내", kind="paragraphs", group="개요"),
        FormSection(key="source", title="근거 요약문", kind="text", group="개요"),
    ]
    if "press" in kinds:
        g = KIND_LABELS["press"]
        sections += [
            FormSection(key="press_title", title="제목", kind="text", group=g),
            FormSection(key="press_subtitle", title="부제", kind="text", group=g),
            FormSection(key="press_body", title="본문", kind="paragraphs", group=g),
            FormSection(key="press_contact", title="문의처", kind="blank", group=g),
        ]
    if "news" in kinds:
        g = KIND_LABELS["news"]
        sections += [
            FormSection(key="news_title", title="제목", kind="text", group=g),
            FormSection(key="news_body", title="본문", kind="paragraphs", group=g),
        ]
    if "video" in kinds:
        sections.append(
            FormSection(
                key="video",
                title="장면",
                kind="table",
                group=KIND_LABELS["video"],
                columns=_VIDEO_COLUMNS,
            )
        )
    return FormSpec(
        id="promo",
        number="연구정보실",
        name="성과 홍보문 초안",
        renderer="outline",
        doc_kind=DOC_KIND,
        sections=tuple(sections),
    )


def hwpx_values(content: PromoContent, source: PromoSource) -> dict[str, Any]:
    notices = [DRAFT_NOTICE]
    dropped = dropped_notice(content.dropped)
    if dropped:
        notices.append(dropped)
    values: dict[str, Any] = {"notice": notices, "source": source_line(source)}
    if content.press is not None:
        values.update(
            press_title=content.press.title,
            press_subtitle=content.press.subtitle,
            press_body=list(content.press.body),
            press_contact="",
        )
    if content.news is not None:
        values.update(news_title=content.news.title, news_body=list(content.news.body))
    if content.video is not None:
        values["video"] = [
            {"n": str(i), "scene": s.scene, "caption": s.caption, "narration": s.narration}
            for i, s in enumerate(content.video.scenes, start=1)
        ]
    return values
