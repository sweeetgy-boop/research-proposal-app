"""④ 직접 수정·보완의 순수 규칙 — 문장 편집·섹션 편집·버전 비교·메타 (ADR 0011).

- 문장 단위: 수정(manual → origin=proposer_edit, 원래 근거 유지) · 추가(insert_after →
  proposer_input, 근거 없음) · 삭제 · 순서 변경(order). 버리지 않고 lint 는 알림만 (유스케이스).
- 섹션 전체: 문장 목록(texts) 또는 통문(text → split_sentences)으로 바꾼다. 같은 문장(정리 뒤
  같은 글)은 근거·출처를 이어받고, 새 문장은 proposer_input.
- 문단 단위(`section_from_pieces`, 편집 화면 ADR 0132): 문단이 어느 문장에서 왔는지(ref)를 알 때의
  섹션 편집. 위 둘과 같은 이어받기에 나눔·합침을 더한 것 — 원래 글이 그대로 남은 조각·합친 문단은
  그 문장의 근거를 잃지 않는다.
- 비교(diff): 두 버전의 섹션·문장 단위 차이(added·removed·moved). 같은 내용 저장은 새 버전을
  만들지 않는다(same_content).
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from rra.domain.models import Section, Sentence
from rra.domain.models.draft import SentenceOrigin
from rra.domain.models.review import DraftVersion, sentence_id
from rra.domain.rules.llm_output import clean_sentence

_SPLIT = re.compile(r"(?<=[.!?。])\s+|(?<=[함임됨음])\.\s*|\n+")
_END = re.compile(r"[.!?。]$")


def split_sentences(text: str) -> list[str]:
    """통문 → 문장 목록. 마침표·개조식 어미(~함./~임.)·줄바꿈에서 나눈다. 빈 조각은 버린다."""
    parts: list[str] = []
    for raw in _SPLIT.split(text or ""):
        piece = clean_sentence(raw or "")
        if not piece:
            continue
        if not _END.search(piece) and re.search(r"[함임됨음]$", piece):
            piece += "."
        parts.append(piece)
    return parts


def edited_texts(texts: Iterable[str] | None, text: str | None) -> list[str] | None:
    """섹션 편집이 뜻하는 문장 목록 — 통문(text)이 먼저이고, 글을 바꾸지 않는 편집이면 None.

    빈 통문이 함께 온 문장 목록을 이기지 않는다: 그러면 보낸 글이 사라진다. 둘 다 비었고 통문이
    빈 글로 왔을 때만 그 칸을 비우는 편집이다."""
    listed = list(texts or [])
    if text is not None and (text.strip() or not listed):
        return split_sentences(text)
    return listed or None


def empties_everything(old: Iterable[Section], new: Iterable[Section]) -> bool:
    """글이 있던 칸이 둘 이상인데 하나도 남지 않는가 — 잘못된 요청으로 본다"""

    def filled(sections: Iterable[Section]) -> int:
        return sum(1 for s in sections if any(x.text.strip() for x in s.sentences))

    return filled(old) > 1 and filled(new) == 0


def _match_key(text: str) -> str:
    return re.sub(r"\s+", " ", clean_sentence(text)).strip().rstrip(".")


def section_from_texts(
    section: Section, texts: Iterable[str], *, new_origin: SentenceOrigin = "proposer_input"
) -> Section:
    """섹션 전체 편집. 같은 문장은 근거·출처를 이어받고(한 번씩), 새 문장은 new_origin·근거 없음."""
    pool: dict[str, list[Sentence]] = {}
    for s in section.sentences:
        pool.setdefault(_match_key(s.text), []).append(s)
    out: list[Sentence] = []
    for raw in texts:
        text = clean_sentence(raw)
        if not text:
            continue
        key = _match_key(text)
        old = pool.get(key)
        if old:
            prev = old.pop(0)
            out.append(prev.model_copy(update={"text": text}))
        else:
            out.append(Sentence(text=text, evidence=[], origin=new_origin))
    return section.model_copy(update={"sentences": out})


@dataclass(frozen=True)
class Piece:
    """편집 화면의 문단 하나. `ref` = 이 문단이 온 원래 문장 순서(모르면 None), `split` = 나눈 뒤
    조각, `bold` = 굵게 할 구절(None 이면 저장된 것 그대로)."""

    text: str
    ref: int | None = None
    split: bool = False
    bold: tuple[str, ...] | None = None


MIN_MERGED_CHARS = 10  # 이보다 짧은 문장은 다른 글 속에 우연히 들어 있을 수 있다


@dataclass(frozen=True)
class _Trace:
    """문단들이 어느 원래 문장에서 왔는가."""

    keys: list[str]  # 원래 문장마다 견줄 글
    kept: list[Piece]
    source: list[tuple[int, bool] | None]  # 문단마다 (원래 문장, 나눈 조각인가)
    gone: list[int]  # 어느 문단도 이어받지 않은 원래 문장

    def merged(self, n: int, key: str, i: int) -> bool:
        """사라진 문장 i 의 글이 문단 n(견줄 글 key)에 새로 들어왔는가 — 전부터 있던 말은 아니다."""
        found = self.source[n]
        if found is not None and i == found[0]:
            return False
        before = self.keys[found[0]] if found is not None else ""
        return key.count(self.keys[i]) > before.count(self.keys[i])


def _trace(section: Section, pieces: Sequence[Piece]) -> _Trace:
    old = section.sentences
    keys = [_match_key(s.text) for s in old]
    kept = [p for p in pieces if p.text]
    claimed: dict[int, int] = {}  # 원래 문장 → 그것을 이어받은 문단
    source: list[tuple[int, bool] | None] = [None] * len(kept)  # (원래 문장, 나눈 조각인가)
    for n, p in enumerate(kept):
        if p.ref is None or not 0 <= p.ref < len(old):
            continue
        if p.split or p.ref in claimed:
            source[n] = (p.ref, True)
        else:
            claimed[p.ref] = n
            source[n] = (p.ref, False)
    for n, p in enumerate(kept):
        if source[n] is not None:
            continue
        key = _match_key(p.text)
        same = next((i for i, k in enumerate(keys) if k == key and i not in claimed), None)
        if same is not None:
            claimed[same] = n
            source[n] = (same, False)
    gone = [i for i in range(len(old)) if i not in claimed]
    return _Trace(keys=keys, kept=kept, source=source, gone=gone)


def section_from_pieces(section: Section, pieces: Sequence[Piece]) -> Section:
    """문단 목록 → 섹션. 바뀐 것이 없으면 **받은 섹션 객체 그대로**, 바뀌지 않은 문단은 저장된 문장
    객체 그대로다(근거·출처·굵게가 한 글자도 달라지지 않는다).

    - 원래 문장을 고친 문단: 근거 유지, origin=proposer_edit (문장 편집 manual 과 같다).
    - 나눈 뒤 조각: 글이 원래 문장에 그대로 있으면 근거를 이어받고, 아니면 제안자가 쓴 새 문장.
    - ref 를 모르는 문단: 같은 글의 남은 문장이 있으면 그것(`section_from_texts` 와 같다), 아니면
      새 문장(proposer_input, 근거 없음).
    - 사라진 문장의 글이 고친·새 문단에 그대로 들어 있으면(합침) 그 근거를 더한다. 그 문단에 전부터
      있던 말이면 합친 것이 아니다 — 남의 근거가 붙지 않게.
    """
    old = section.sentences
    trace = _trace(section, pieces)
    keys, kept, source = trace.keys, trace.kept, trace.source
    lost = [i for i in trace.gone if len(keys[i]) >= MIN_MERGED_CHARS]
    out: list[Sentence] = []
    for n, p in enumerate(kept):
        found = source[n]
        prev = old[found[0]] if found is not None else None
        if prev is not None and found is not None and not found[1]:
            if p.text == clean_sentence(prev.text):
                if p.bold is None or list(p.bold) == list(prev.bold):
                    out.append(prev)
                else:
                    out.append(prev.model_copy(update={"bold": list(p.bold)}))
                continue
        key = _match_key(p.text)
        evidence: list[str] = []
        origin: SentenceOrigin = "proposer_input"
        if prev is not None and found is not None and (not found[1] or key in keys[found[0]]):
            evidence, origin = list(prev.evidence), "proposer_edit"
        for i in lost:
            if trace.merged(n, key, i):
                evidence += [e for e in old[i].evidence if e not in evidence]
                origin = "proposer_edit"
        out.append(Sentence(text=p.text, evidence=evidence, origin=origin, bold=list(p.bold or ())))
    if len(out) == len(old) and all(a is b for a, b in zip(out, old, strict=True)):
        return section
    return section.model_copy(update={"sentences": out})


def dropped_evidence(section: Section, pieces: Sequence[Piece]) -> list[tuple[int, str]]:
    """합쳤지만 글이 짧아(`MIN_MERGED_CHARS`) 근거를 잇지 못한 문장 — (문단 순서, 그 문장의 글).
    합친 문단이 이미 가진 근거뿐이면 잃은 것이 없다."""
    old, trace = section.sentences, _trace(section, pieces)
    short = [
        i
        for i in trace.gone
        if old[i].evidence and trace.keys[i] and len(trace.keys[i]) < MIN_MERGED_CHARS
    ]
    if not short:
        return []
    made = section_from_pieces(section, pieces).sentences
    keys = [_match_key(p.text) for p in trace.kept]
    out: list[tuple[int, str]] = []
    for i in short:
        n = next((n for n, key in enumerate(keys) if trace.merged(n, key, i)), None)
        if n is not None and not set(old[i].evidence) <= set(made[n].evidence):
            out.append((n, old[i].text))
    return out


def working_changes_nothing(sections: Iterable[Section], working: Iterable[dict]) -> bool:
    """임시 저장(작업 사본)이 지금 버전과 같은 글인가 — 같으면 "저장하지 않은 편집" 이 아니다.

    작업 사본의 섹션마다(`section`/`key` + `texts` 또는 통문 `text`) 정리한 문장 목록이 그 섹션의
    지금 문장과 같으면 바뀐 것이 없다. 모르는 섹션이 있거나 한 섹션이라도 다르면 실제 편집이다.
    ④ 에서 편집 칸을 열었다 닫기만 해도 사본이 남아 ⑤ 최종 검토가 막히던 것을 막는다 (2026-12-14).
    """
    current = {s.key: [_match_key(x.text) for x in s.sentences] for s in sections}
    for entry in working:
        if not isinstance(entry, dict):
            return False
        key = entry.get("section") or entry.get("key")
        if key not in current:
            return False
        texts = entry.get("texts")
        if not texts:
            texts = split_sentences(str(entry.get("text") or ""))
        if [_match_key(str(t)) for t in texts if clean_sentence(str(t))] != current[key]:
            return False
    return True


def reorder(section: Section, order: list[str]) -> Section:
    """문장 id 목록 순서로 재배열. 빠진 문장은 뒤에 원래 순서로 붙인다. 모르는 id 는 ValueError."""
    ids = [sentence_id(section.key, i) for i in range(len(section.sentences))]
    by_id = dict(zip(ids, section.sentences, strict=True))
    picked: list[Sentence] = []
    for sid in order:
        if sid not in by_id:
            raise ValueError(f"그런 문장이 없습니다: {sid}")
        if by_id[sid] not in picked:
            picked.append(by_id[sid])
    rest = [s for s in section.sentences if s not in picked]
    return section.model_copy(update={"sentences": picked + rest})


def same_content(a: list[Section], b: list[Section]) -> bool:
    """문장 텍스트·순서·선택값이 같으면 같은 내용 (근거·출처 차이는 무시하지 않는다 — 모두 비교)."""
    return [s.model_dump() for s in a] == [s.model_dump() for s in b]


def changed_sections(old: list[Section], new: list[Section]) -> list[str]:
    before = {s.key: s for s in old}
    out: list[str] = []
    for sec in new:
        prev = before.get(sec.key)
        if prev is None or prev.model_dump() != sec.model_dump():
            out.append(sec.key)
    out.extend(k for k in before if k not in {s.key for s in new})
    return out


def diff_versions(old: DraftVersion, new: DraftVersion) -> list[dict]:
    """섹션·문장 단위 차이 — 섹션마다 {section, added[], removed[], changed[]}. 바뀐 섹션만."""
    before = {s.key: s for s in old.sections}
    after = {s.key: s for s in new.sections}
    out: list[dict] = []
    for key in list(dict.fromkeys([*before, *after])):
        a = before.get(key)
        b = after.get(key)
        if a is not None and b is not None and a.model_dump() == b.model_dump():
            continue
        a_texts = [s.text for s in (a.sentences if a else [])]
        b_texts = [s.text for s in (b.sentences if b else [])]
        a_keys = [_match_key(t) for t in a_texts]
        b_keys = [_match_key(t) for t in b_texts]
        removed = [
            {"sentence_id": sentence_id(key, i), "text": t}
            for i, (t, k) in enumerate(zip(a_texts, a_keys, strict=True))
            if k not in b_keys
        ]
        added = [
            {"sentence_id": sentence_id(key, i), "text": t}
            for i, (t, k) in enumerate(zip(b_texts, b_keys, strict=True))
            if k not in a_keys
        ]
        changed: list[dict] = []
        for i, (t, k) in enumerate(zip(b_texts, b_keys, strict=True)):
            if i < len(a_keys) and a_keys[i] != k and k in a_keys:
                changed.append(
                    {"sentence_id": sentence_id(key, i), "from": a_texts[a_keys.index(k)], "to": t}
                )
        choices_changed = (a.choices if a else []) != (b.choices if b else [])
        out.append(
            {
                "section": key,
                "added": added,
                "removed": removed,
                "moved": changed,
                "choices_changed": choices_changed,
                "sentences": [len(a_texts), len(b_texts)],
            }
        )
    return out


def count_changed_sentences(old: list[Section], new: list[Section]) -> int:
    """최종 검토 이후 바뀐 문장 수(stale) — 추가·삭제·수정 합."""
    before = {s.key: [_match_key(x.text) for x in s.sentences] for s in old}
    total = 0
    for sec in new:
        prev = before.get(sec.key, [])
        now = [_match_key(x.text) for x in sec.sentences]
        total += sum(1 for k in now if k not in prev) + sum(1 for k in prev if k not in now)
    return total
