"""공유 문서 화면(`/shares/docs/…`)의 본문 읽기 — 문서 종류마다 규칙 하나 (ADR 0127). 순수 함수.

    body = open_body(stored_doc, forms)   # → SharedBody(items, notices), 못 읽으면 Unreadable

- **받는 것은 허용 목록(`shared_view.shared_doc`, ADR 0125)을 지난 문서뿐이다.** 여기서 거르지
  않는다 — 허용한 글을 빠짐없이 옮겨 적는 일만 한다. 주인·관리자의 공유 화면도 같은 문서를 읽는다
  ("받은 사람이 보는 그대로").
- 새 문서 종류는 `READERS` 에 한 줄(산출내역만 설정이 필요해 조립 확장이 넘긴다). 빠뜨리거나 허용한
  글을 옮기지 않으면 `tests/entrypoints/test_share_items_api.py` 가 실패한다.
- 항목 key 에 의견이 달린다: 내용이 바뀌어도 되도록 같은 key(서식 항목·구획·슬라이드 key, 특허의
  지문). 청구항·영상 장면은 번호가 key 라 앞의 것을 지우면 뒤의 의견이 한 칸씩 밀려 보인다.
- 모양이 깨진 문서는 빈 화면이나 "찾은 것이 없습니다" 로 보이지 않게 `Unreadable` — 화면은
  "본문을 읽지 못했습니다" 한 줄(`unreadable`). 거른 뒤에는 깨진 칸이 사라져 알 수 없으므로 저장된
  문서로 본다. 안내에는 저장된 글을 싣지 않는다.
- 글은 보는 사람(주인·받은 사람·관리자)과 무관하게 맞아야 한다 — "공유받은 …", "직접 적어
  주십시오" 처럼 한쪽에만 맞는 말은 이 화면의 말로 바꾼다.
- `notices` 는 머리에 늘 보이는 안내(초안 표시·변리사 검토용·홍보 단계) — 의견을 달지 않는다.
- 길면 자르되 조용히 자르지 않는다: 항목 글은 "이하 줄임 — n자가 더 있습니다", 항목 수가 넘치면
  나머지를 마지막 항목 하나에 모은다.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from typing import Any, NamedTuple

from pydantic import BaseModel

from rra.domain.models import patents as pm
from rra.domain.models import slides as sm
from rra.domain.models import trend_report as tm
from rra.domain.models.form import FormSection, FormSpec
from rra.domain.models.outcomes import OutcomesContent
from rra.domain.models.project import DocKind, WorkDoc
from rra.domain.models.promo import KIND_LABELS as PROMO_LABELS
from rra.domain.models.promo import PromoContent, StageMeta
from rra.domain.models.shares import WHOLE_KEY, WHOLE_TITLE, ShareItem
from rra.domain.rules import outcomes_share, promo, promo_stages, shared_view
from rra.domain.rules import patents as patent_rules
from rra.domain.rules import slides as slide_rules
from rra.domain.rules import trend_report as trend_rules
from rra.domain.rules.shared_view import DEFAULT_FORM, PROPOSAL_FORM
from rra.domain.rules.shares import is_item_key

MAX_ITEMS = 200  # 공유 보기 화면의 본문 항목 수 상한
MAX_ITEM_TEXT = 20_000  # 항목 하나의 글자 수 상한(서식 렌더러와 같다)
CUT_LINE = "이하 줄임"
REST_KEY = "rest"
UNREADABLE = "본문을 읽지 못했습니다"
NOTHING_YET = "아직 적은 내용이 없습니다"
SEP = " · "

Forms = Mapping[str, FormSpec]


class Unreadable(ValueError):
    """저장된 모양이 깨져 본문을 읽을 수 없다 — 메시지에 저장된 글을 싣지 않는다."""


class SharedBody(NamedTuple):
    items: list[ShareItem]
    notices: tuple[str, ...] = ()


Reader = Callable[[WorkDoc, Forms], SharedBody]
OwnReader = Callable[[Mapping[str, Any] | None], list[ShareItem]]


# ── 글 조각 ─────────────────────────────────────────────────
def _plain(value: Any) -> str:
    if value is None or isinstance(value, bool):
        return ""
    if isinstance(value, str | int | float):
        return str(value).strip()
    return ""


def _texts(value: Any) -> list[str]:
    items = value if isinstance(value, list | tuple) else [value]
    return [t for t in (_plain(v) for v in items) if t]


def _rows(value: Any) -> list[Mapping[str, Any]]:
    return [r for r in value if isinstance(r, Mapping)] if isinstance(value, list | tuple) else []


def _labelled(label: str, text: str) -> str:
    return f"{label}: {text}" if text else ""


def _lines(*parts: str) -> str:
    return "\n".join(p for p in parts if p)


def _cells(pairs: Iterable[tuple[str, Any]]) -> str:
    """표 한 줄 → "열: 값 · 열: 값"(빈 칸은 뺀다)."""
    cells = ((title.strip(), _plain(value)) for title, value in pairs)
    return SEP.join(f"{title}: {text}" if title else text for title, text in cells if text)


def _source(label: str, title: str) -> str:
    return f"{label} 「{title}」".strip() if title else ""


# ── 서식 문서 ───────────────────────────────────────────────
def section_text(section: FormSection, value: Any) -> str:
    """서식 항목 값 → 읽을 글. 모양이 어긋난 값은 읽을 수 있는 만큼만(저장된 값을 믿지 않는다)."""
    if section.kind == "blank":
        return ""
    if section.kind == "text":
        return " ".join(_texts(value))
    if section.kind == "paragraphs":
        return "\n".join(_texts(value))
    if section.kind == "choice":
        items = value if isinstance(value, list | tuple) else [value]
        labels = [o.label for key in items if (o := section.option(str(key))) is not None]
        return ", ".join(labels)
    # table — {행 key: {열: 글}} 또는 [{열: 글}]. 행이 정해진 표는 차례가 곧 행이라
    # (`forms.normalize`) 행 이름을 앞에 적는다 — 값에는 이름이 없다
    heads = [r.title for r in section.rows]
    if section.rows and isinstance(value, Mapping):
        value = [value.get(r.key) for r in section.rows]
    rows = value if isinstance(value, list | tuple) else []
    lines = []
    for n, row in enumerate(rows):
        if not isinstance(row, Mapping):
            continue
        head = heads[n] if n < len(heads) else ""
        text = _cells((c.title, row.get(c.key)) for c in section.columns)
        if text:
            lines.append(f"{head} — {text}" if head else text)
    return "\n".join(lines)


def form_items(form: FormSpec | None, values: Any) -> list[ShareItem]:
    """서식 항목마다 하나 — 서명·확정 칸 같은 빈칸 항목은 뺀다."""
    if form is None or not isinstance(values, Mapping):
        return []
    return [
        ShareItem(key=s.key, title=s.title, text=section_text(s, values.get(s.key)), group=s.group)
        for s in form.sections
        if s.kind != "blank"
    ]


def _form_doc(doc: WorkDoc, forms: Forms) -> SharedBody:
    form = forms.get(doc.form_id or "") or forms.get(DEFAULT_FORM.get(doc.kind, ""))
    return SharedBody(form_items(form, doc.content.get("values")))


def _refined(doc: WorkDoc, forms: Forms) -> SharedBody:
    return SharedBody(form_items(forms.get(PROPOSAL_FORM), doc.content.get("final")))


# ── 제출 전 자가 점검 ───────────────────────────────────────
CHECK_NOTICE = "충족 여부와 의견은 AI의 참고 판단입니다."
_OPINIONS = (("necessity", "연구필요성"), ("rd_cost", "연구개발비 소요"), ("advice", "보완 권고"))


def _self_check(doc: WorkDoc, _forms: Forms) -> SharedBody:
    check = doc.content.get("check")
    if not isinstance(check, Mapping):
        return SharedBody([])
    items = [
        ShareItem(
            key=f"criterion_{_plain(row.get('key'))}",
            title=f"{n}. {_plain(row.get('label'))}",
            text=_lines(
                _labelled("참고 판단", _plain(row.get("verdict_label"))),
                _plain(row.get("reason")),
                _labelled("근거 항목", ", ".join(_texts(row.get("basis_titles")))),
            ),
            group="평가 기준",
        )
        for n, row in enumerate(_rows(check.get("criteria")), 1)
    ]
    items += [
        ShareItem(
            key=f"required_{_plain(row.get('key'))}",
            title=_plain(row.get("label")),
            text=_lines(
                _plain(row.get("status_label")),
                _labelled("빈 항목", ", ".join(_texts(row.get("empty_titles")))),
            ),
            group="필수 기재사항",
        )
        for row in _rows(check.get("required"))
    ]
    items += [
        ShareItem(
            key=key,
            title=title,
            text="\n".join(f"- {t}" for r in _rows(check.get(key)) if (t := _plain(r.get("text")))),
            group="AI 의견",
        )
        for key, title in _OPINIONS
    ]
    return SharedBody(items, (CHECK_NOTICE,))


# ── 예상 성과(안) ───────────────────────────────────────────
def _outcomes(doc: WorkDoc, _forms: Forms) -> SharedBody:
    return SharedBody(outcomes_share.share_items(doc.content), (outcomes_share.PAGE_NOTICE,))


# ── 연구동향보고서 ──────────────────────────────────────────
def _entry(e: tm.SourceEntry) -> str:
    return SEP.join(p for p in (e.title, e.by, str(e.year or ""), e.source_label) if p)


def _trend(doc: WorkDoc, _forms: Forms) -> SharedBody:
    """문장마다 출처 번호 — 화면·한글 파일과 같은 대조(`verified`)를 지난 것만."""
    content = trend_rules.verified(
        trend_rules.read_content(doc.content), trend_rules.read_catalog(doc.meta)
    )
    items = [
        ShareItem(key="topic", title="주제", text=content.topic),
        ShareItem(key="keywords", title="키워드", text=", ".join(content.keywords)),
    ]
    for section in content.sections:
        part = tm.SECTION_PART[section.key]
        if section.sentences or not section.materials:
            lines = trend_rules.section_lines(content, section)
        else:  # AI 서술이 없을 때 — 찾은 자료의 목록
            status = trend_rules.status_label(section.status) or ""
            lines = [status, *(f"- {_entry(m)}" for m in section.materials)]
        items.append(
            ShareItem(
                key=section.key,
                title=tm.SECTION_TITLES[section.key],
                text=_lines(*lines),
                group=tm.PART_TITLES[part] if part == "research" else "",
            )
        )
    sources = [_lines(f"[{s.n}] {_entry(s)}", s.url or "") for s in content.sources]
    items.append(ShareItem(key="sources", title="출처 목록", text="\n".join(sources)))
    return SharedBody(items, (trend_rules.header_notice(content.search.searched_at),))


# ── 특허 문서 3종 ───────────────────────────────────────────
INVENTOR_NOTE = "발명자·기여도는 작성자가 직접 적는 칸입니다 — 앱이 채우지 않습니다."
DRAWINGS_NOTE = "도면은 작성자가 직접 그립니다 — 앱은 도면을 만들지 않습니다."


def _patent_source(source: pm.PatentSource, title: str) -> ShareItem:
    label = patent_rules.SOURCE_LABELS.get(source.origin, "")
    return ShareItem(key="project", title=title, text=_source(label, source.title))


def _prior_art(doc: WorkDoc, _forms: Forms) -> SharedBody:
    content = patent_rules.read_prior_art(doc.content)
    compared = {c.ref: c for c in content.comparisons}
    items = [
        _patent_source(content.source, "조사 대상 과제"),
        ShareItem(key="summary", title="조사 대상 기술 요약", text="\n".join(content.summary)),
    ]
    for n, p in enumerate(content.patents, 1):
        row = compared.get(p.ref)
        items.append(
            ShareItem(
                key=f"patent_{p.ref}",
                title=p.title,
                text=_lines(
                    _labelled("출원번호", p.number),
                    _labelled("출원인", p.applicant),
                    _labelled("자료원", SEP.join(x for x in (p.source_label, _plain(p.year)) if x)),
                    _labelled("링크", p.url or ""),
                    _labelled("요지", p.gist),
                    _labelled("공통점", row.common if row else ""),
                    _labelled("차이점", row.difference if row else ""),
                    "" if row else "대비 분석 없음",
                ),
                group=f"선행 특허 {n}",
            )
        )
    notices = patent_rules.prior_art_notices(content, None)
    return SharedBody(items, (pm.REVIEW_BANNER, *notices))


def _disclosure(doc: WorkDoc, _forms: Forms) -> SharedBody:
    content = patent_rules.read_disclosure(doc.content)
    values = patent_rules.disclosure_shown(content)
    return SharedBody(
        [
            _patent_source(content.source, "바탕 과제"),
            *form_items(patent_rules.DISCLOSURE_FORM, values),
        ],
        (pm.REVIEW_BANNER, pm.FORM_NOTE, INVENTOR_NOTE),
    )


def _spec(doc: WorkDoc, _forms: Forms) -> SharedBody:
    content = patent_rules.read_spec(doc.content)
    signs = [f"{s.sign}: {s.name}" for s in content.reference_signs]
    items = [
        _patent_source(content.source, "바탕 과제"),
        *(
            ShareItem(
                key=key,
                title=title,
                text="\n".join(content.sections.get(key) or []),
                group="발명의 설명",
            )
            for key, title in patent_rules.SPEC_SECTIONS
        ),
        ShareItem(
            key="reference_signs", title="부호의 설명", text="\n".join(signs), group="발명의 설명"
        ),
        *(
            ShareItem(
                key=f"claim_{c.n}",
                title=f"청구항 {c.n}",
                text=patent_rules.claim_line(c).removeprefix(f"【청구항 {c.n}】 "),
                group="청구범위",
            )
            for c in content.claims
        ),
    ]
    return SharedBody(items, (pm.REVIEW_BANNER, DRAWINGS_NOTE))


# ── 보고회 발표자료 ─────────────────────────────────────────
def _slide_table(table: sm.SlideTable) -> list[str]:
    head = f"[표] {table.title}" + (" — 앞쪽 행만" if table.truncated else "")
    width = len(table.columns)
    rows = [
        _cells(zip([*table.columns, *[""] * (len(row) - width)], row, strict=False))
        for row in table.rows
    ]
    return [head, *(r for r in rows if r)] if any(rows) else [head, SEP.join(table.columns)]


ASK_WRITER = ("직접 채워 주십시오", "작성자가 직접 채우는 칸입니다")


def _slides(doc: WorkDoc, _forms: Forms) -> SharedBody:
    content = slide_rules.read_content(doc.content)
    items = [
        ShareItem(
            key="cover",
            title="표지",
            text=_lines(content.title, slide_rules.subtitle(content.meeting)),
            group="슬라이드 1",
        )
    ]
    for n, slide in enumerate(content.slides, 2):  # 1 은 표지
        items.append(
            ShareItem(
                key=slide.key,
                title=slide.title,
                text=_lines(
                    *(f"- {b.text}" for b in slide.bullets if b.text.strip()),
                    slide.placeholder.replace(*ASK_WRITER) if not slide.bullets else "",
                    *(_slide_table(slide.table) if slide.table is not None else ()),
                    slide_rules.notes_of(slide),
                ),
                group=f"슬라이드 {n}",
            )
        )
    order = f"{slide_rules.basis_note(content.meeting)} · {slide_rules.order_note(content.meeting)}"
    return SharedBody(items, (sm.DRAFT_NOTICE, order))


# ── 연구과제 홍보문 ─────────────────────────────────────────
NOT_CONFIRMED = "공개 확인 전입니다 — 홍보해도 되는 과제인지 작성자가 아직 확인하지 않았습니다."


def _promo(doc: WorkDoc, _forms: Forms) -> SharedBody:
    """특허 출원 전 주의는 다른 기능의 지금 상태로 정해져 진입점이 덧붙인다."""
    content = promo.read_content(doc.content)
    meta = promo.stage_meta(doc.meta)
    items: list[ShareItem] = []

    def add(key: str, title: str, text: str, kind: str) -> None:
        items.append(ShareItem(key=key, title=title, text=text, group=PROMO_LABELS[kind]))

    if content.press is not None:
        add("press_title", "제목", content.press.title, "press")
        add("press_subtitle", "부제", content.press.subtitle, "press")
        add("press_body", "본문", "\n".join(content.press.body), "press")
    if content.news is not None:
        add("news_title", "제목", content.news.title, "news")
        add("news_body", "본문", "\n".join(content.news.body), "news")
    if content.video is not None:
        for n, s in enumerate(content.video.scenes, 1):
            text = _lines(
                _labelled("화면", s.scene),
                _labelled("자막", s.caption),
                _labelled("내레이션", s.narration),
            )
            add(f"video_scene_{n}", f"장면 {n}", text, "video")
    waiting = (
        promo_stages.needs_confirm(content.stage, meta.basis)
        and promo.confirmed_at(doc.meta) is None
    )
    notices = (
        promo_stages.stage_line(content.stage),
        promo.DRAFT_NOTICE,
        promo.source_line(promo.read_source(doc.meta), meta),
        *((NOT_CONFIRMED,) if waiting else ()),
    )
    return SharedBody(items, notices)


# 산출내역은 비목 설정이 필요해 여기 없다 — 조립 확장(`compose_ext/shares`)이 읽는 법을 넘긴다
READERS: dict[str, Reader] = {
    DocKind.FEASIBILITY_REVIEW: _form_doc,
    DocKind.SELF_CHECK: _self_check,
    DocKind.RESEARCH_PLAN: _form_doc,
    DocKind.PLAN_SELF_EVAL: _form_doc,
    DocKind.EXPECTED_OUTCOMES: _outcomes,
    DocKind.REFINED_PROPOSAL: _refined,
    DocKind.TREND_REPORT: _trend,
    DocKind.PRIOR_ART: _prior_art,
    DocKind.INVENTION_DISCLOSURE: _disclosure,
    DocKind.PATENT_SPEC: _spec,
    DocKind.SLIDES: _slides,
    DocKind.PROMO: _promo,
    DocKind.REPORT: _form_doc,
}


# ── 마무리 — 상한·key·'문서 전체' ────────────────────────────
_NUMBER_TAIL = re.compile(r"[\d.,]+$")


def clip(text: str) -> str:
    """상한을 넘으면 줄 끝(없으면 띄어쓰기)에서 자르고 몇 자를 뺐는지 적는다 — 금액이 중간에서 잘려
    다른 수로 읽히지 않게."""
    if len(text) <= MAX_ITEM_TEXT:
        return text
    room = MAX_ITEM_TEXT - 40  # 줄임 안내의 자리
    window = text[: room + 1]
    at = max(window.rfind("\n"), 0)
    if at < room // 2:
        at = max(window.rfind(" "), at)
    head = window[:at] if at >= room // 2 else _NUMBER_TAIL.sub("", window[:room])
    head = head.rstrip()
    return f"{head}\n{CUT_LINE} — {len(text) - len(head):,}자가 더 있습니다"


def _rest(items: Sequence[ShareItem]) -> ShareItem:
    text = "\n\n".join(_lines(i.title, i.text) for i in items)
    return ShareItem(key=REST_KEY, title=f"나머지 항목 {len(items)}개", text=text)


def finish(items: Iterable[ShareItem]) -> list[ShareItem]:
    """읽은 항목 → 화면에 보낼 항목. 맨 끝은 늘 '문서 전체'(문서 전체에 다는 의견의 자리)."""
    out: list[ShareItem] = []
    rows = [i for i in items if i.key != WHOLE_KEY]
    given = {i.key for i in rows}
    used = {WHOLE_KEY, REST_KEY}
    for n, item in enumerate(rows, 1):
        key = item.key
        if not is_item_key(key) or key in used:  # 깨진 저장 값 — 글은 버리지 않는다
            key = f"item_{n}"
            while key in used or key in given:  # 다른 항목이 쓰는 key 는 뺏지 않는다
                key += "x"
        used.add(key)
        out.append(item.model_copy(update={"key": key}))
    if len(out) > MAX_ITEMS - 1:
        out = [*out[: MAX_ITEMS - 2], _rest(out[MAX_ITEMS - 2 :])]
    out = [i.model_copy(update={"text": clip(i.text)}) for i in out]
    return [*out, ShareItem(key=WHOLE_KEY, title=WHOLE_TITLE)]


# 모양을 확인할 저장 모델 — 기능 화면이 쓰는 것과 같다(거기서도 깨진 문서는 빈 문서로 열린다)
_MODELS: dict[str, type[BaseModel]] = {
    DocKind.EXPECTED_OUTCOMES: OutcomesContent,
    DocKind.TREND_REPORT: tm.ReportContent,
    DocKind.PRIOR_ART: pm.PriorArtContent,
    DocKind.INVENTION_DISCLOSURE: pm.DisclosureContent,
    DocKind.PATENT_SPEC: pm.SpecContent,
    DocKind.SLIDES: sm.SlidesContent,
    DocKind.PROMO: PromoContent,
}
# 그 밖의 종류에서 본문이 든 칸
_BODY_KEYS: dict[str, str] = {DocKind.SELF_CHECK: "check", DocKind.REFINED_PROPOSAL: "final"}


def _valid(model: type[BaseModel], value: Any) -> None:
    try:
        model.model_validate(value)
    except ValueError:
        raise Unreadable(model.__name__) from None  # 원래 예외에는 저장된 글이 들어 있다


def check_readable(doc: WorkDoc) -> None:
    """저장된 문서의 모양이 깨졌으면 `Unreadable`."""
    model = _MODELS.get(doc.kind)
    if model is not None:
        if not set(doc.content) & set(model.model_fields):  # 아는 칸이 하나도 없다
            raise Unreadable("empty")
        _valid(model, doc.content)
    elif doc.kind in _BODY_KEYS:
        if not isinstance(doc.content.get(_BODY_KEYS[doc.kind]), Mapping):
            raise Unreadable("body")
    elif not isinstance(doc.content.get("values", {}), Mapping):  # 내용 없이 붙인 보고서는 된다
        raise Unreadable("values")
    if doc.kind == DocKind.PROMO and promo.STAGE_META_KEY in doc.meta:
        _valid(StageMeta, doc.meta[promo.STAGE_META_KEY])  # 단계 표시가 틀리면 안 된다
    if doc.kind == DocKind.TREND_REPORT and doc.content.get("sources"):
        if not trend_rules.read_catalog(doc.meta):  # 대조할 원본 목록이 없으면 문장이 모두 빠진다
            raise Unreadable("catalog")


def read(doc: WorkDoc, forms: Forms, own: OwnReader | None = None) -> SharedBody:
    """허용 목록을 지난 문서 → 화면의 본문. `own` 은 설정이 필요한 종류의 읽는 법(내용만 받는다)."""
    if own is not None:
        body = SharedBody(own(doc.content))
    elif (reader := READERS.get(doc.kind)) is not None:
        body = reader(doc, forms)
    else:
        raise Unreadable("kind")
    notices = tuple(n for n in body.notices if n)
    if not body.items:  # 읽었지만 빈 문서 — 까닭 없는 빈 화면을 내지 않는다
        notices = (*notices, NOTHING_YET)
    return SharedBody(finish(body.items), notices)


def open_body(doc: WorkDoc, forms: Forms, own: OwnReader | None = None) -> SharedBody:
    """저장된 문서 → 모양 확인 → 허용 목록(ADR 0125) → 읽기. 화면의 본문은 이 길로만 나간다."""
    if own is None:
        check_readable(doc)
    else:
        own(doc.content)  # 모양이 깨졌으면 여기서 예외 — 거른 뒤에는 빈 문서로 보인다
    return read(shared_view.shared_doc(doc, forms), forms, own)


def unreadable() -> SharedBody:
    """읽지 못한 문서의 화면 — 까닭 한 줄과 '문서 전체'(의견의 자리)."""
    return SharedBody(finish([]), (UNREADABLE,))
