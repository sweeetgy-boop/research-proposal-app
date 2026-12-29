"""RunManager 의 현황 사진 동작 (ADR 0086, 계약 3·6절) — FigureJobMixin 처럼 섞는다.

- 제안서 만들기(submit): 묶음의 넣을 항목을 정하고(resolve) 설명·파일이 있는지 본 뒤, 보관함의
사진을
  제안서 폴더로 연결(adopt)하고 픽셀 크기를 저장소 기록으로 덮는다.
- v1: 본문의 "(사진 n)" 표시를 규칙에 맞춘다(settle, attach=True) — `_execute` 가 부른다.
- 묶음 추가·바꾸기·삭제·순서·표시 = 새 버전(origin edit). 같은 내용이면 새 버전 없음. 임시
저장(저장하지
  않은 글 편집)이 있으면 거절(photo_unsaved_edits) — 새 버전이 임시 저장을 지우기 때문이다.
- 다른 버전 저장(글 편집·AI 다시 쓰기·입력 변경 다시 쓰기·검토 반영): `_store_version` 이 지금
버전의
  묶음을 이어받고 위치를 문단에 따라가게 한다(`_carry_photos`).
- 마무리: 그 버전의 묶음과 저장본 파일을 렌더러에 넘긴다(`_photo_files`). 사진 파일을 읽는 곳은
여기와
  파일 내려주기뿐 — 프롬프트를 만드는 유스케이스는 사진 저장소를 받지 않는다.
"""

from __future__ import annotations

import asyncio
from collections.abc import Sequence
from typing import TYPE_CHECKING, Any

from rra.application.ports.photos import PhotoStorePort, StoredPhoto
from rra.application.ports.renderer import PhotoGroupFiles
from rra.application.usecases.photos import PhotoProblemError
from rra.domain.models import DraftVersion, ProposalRequest
from rra.domain.models.photo import MAX_PHOTOS_TOTAL, PhotoGroup, check_groups
from rra.domain.rules import photos as photo_rules
from rra.domain.rules.photo_intake import PhotoProblem, PhotoSettings, caption_problem, problem

if TYPE_CHECKING:  # pragma: no cover
    from rra.domain.models import RetrievalSnapshot, RunState, Section

PHOTO_NOTE_ADD = "사진 추가"
PHOTO_NOTE_CHANGE = "사진 변경"
PHOTO_NOTE_DELETE = "사진 삭제"
PHOTO_NOTE_ORDER = "사진 순서 변경"
PHOTO_NOTE_REF = "사진 표시"
# AI 가 쓴 글로 바뀐 버전 — 묶음 표시를 규칙대로 붙이고 정리한다(settle attach=True)
_AI_ORIGINS = frozenset({"argon", "regenerate", "local"})


class PhotoChange:
    """사진 동작 결과 — 새 버전(또는 지금 버전), 새로 만들었는지, 표시 넣기·빼기 결과."""

    def __init__(self, version: DraftVersion, created: bool, ref: dict[str, Any] | None = None):
        self.version, self.created, self.ref = version, created, ref


class PhotoMixin:
    """RunManager 전용 — self.store·generate·_clock·_current_version·_store_version·status 를
    쓴다."""

    photo_store: PhotoStorePort | None = None
    photo_settings: PhotoSettings = PhotoSettings()

    # ── 공통 ─────────────────────────────────────────────
    def photos_on(self) -> bool:
        return self.photo_store is not None and self.photo_settings.enabled

    def _photo_store(self) -> PhotoStorePort:
        if self.photo_store is None:
            raise PhotoProblemError(problem("photos_off"))
        return self.photo_store

    def _photo_order(self) -> list[str]:
        return list(self.generate.section_keys)  # type: ignore[attr-defined]

    def _resolve_photos(self, groups: Sequence[PhotoGroup]) -> list[PhotoGroup]:
        return photo_rules.resolve(
            groups,
            allowed=self.photo_settings.sections,
            default=self.photo_settings.default_section,
        )

    @staticmethod
    def _sized(groups: Sequence[PhotoGroup], metas: dict[str, StoredPhoto]) -> list[PhotoGroup]:
        """픽셀 크기를 저장소 기록으로 덮는다 (화면이 보낸 값은 믿지 않는다)."""
        out = []
        for g in groups:
            photos = [
                p.model_copy(update={"width": metas[p.id].width, "height": metas[p.id].height})
                if p.id in metas
                else p
                for p in g.photos
            ]
            out.append(g.model_copy(update={"photos": photos}))
        return out

    @staticmethod
    def _ids(groups: Sequence[PhotoGroup]) -> list[str]:
        return [p.id for g in groups for p in g.photos]

    def _require_captions(self, groups: Sequence[PhotoGroup]) -> None:
        numbers = photo_rules.missing_captions(groups, self._photo_order())
        if numbers:
            raise PhotoProblemError(caption_problem(numbers))

    # ── 제안서 만들기 ────────────────────────────────────
    def check_request_photos(self, user: str, req: ProposalRequest) -> ProposalRequest:
        """제안서 만들기 전 확인(REST 가 판정 전에 부른다) — 설명·보관함 파일. submit 이 다시
        본다."""
        return self._photo_request(user, req)

    def _photo_request(self, user: str, req: ProposalRequest) -> ProposalRequest:
        """submit 전 — 넣을 항목을 정하고 설명·보관함 파일을 확인한다. 꺼져 있으면 사진을 뺀다."""
        if not req.photos:
            return req
        if not self.photos_on():
            return req.model_copy(update={"photos": []})
        groups = self._resolve_photos(req.photos)
        self._require_captions(groups)
        ids = self._ids(groups)
        found = self._photo_store().staged(user, ids)
        if len(found) < len(set(ids)):
            raise PhotoProblemError(problem("photo_missing"))
        return req.model_copy(update={"photos": self._sized(groups, found)})

    def _adopt_request_photos(
        self, user: str, run_id: str, req: ProposalRequest
    ) -> ProposalRequest:
        """제안서 폴더로 연결. 그 사이 지워진 사진(드묾)은 묶음에서 빼고(빈 묶음은 지움)
        기록한다."""
        if not req.photos or self.photo_store is None:
            return req
        metas = self.photo_store.adopt(user, run_id, self._ids(req.photos))
        groups = []
        for g in self._sized(req.photos, metas):
            kept = [p for p in g.photos if p.id in metas]
            if kept:
                groups.append(g.model_copy(update={"photos": kept}))
        return req.model_copy(update={"photos": groups})

    def _first_photos(
        self,
        req: ProposalRequest,
        snapshot: RetrievalSnapshot,
        sections: list[Section],
        state: RunState,
    ) -> tuple[list[Section], list[PhotoGroup]]:
        """v1 — 표시를 규칙에 맞추고(없는 번호·지어낸 수치 정리, 가리키지 않는 묶음에 붙이기)
        요약을 state 에 남긴다."""
        if not req.photos or not self.photos_on():
            return sections, []
        out, groups, report = self.generate.settle_photos(  # type: ignore[attr-defined]
            req, snapshot, sections, req.photos, attach=True
        )
        self._note_photos(state, groups, report)
        return out, groups

    @staticmethod
    def _note_photos(
        state: RunState, groups: Sequence[PhotoGroup], report: photo_rules.RefReport | None
    ) -> None:
        state.photos = {"groups": len(groups), "photos": sum(len(g.photos) for g in groups)}
        if report is not None:
            state.photo_refs = {
                "unknown": report.unknown,
                "unsupported": report.unsupported,
                "dropped": len(report.dropped),
                "attached": len(report.attached),
                "unreferenced": len(report.unreferenced),
            }

    # ── 다른 버전이 사진을 이어받기 (_store_version 이 부른다) ──
    def _carry_photos(
        self, user: str, run_id: str, previous: DraftVersion | None, version: DraftVersion
    ) -> DraftVersion:
        """photos 를 따로 주지 않은 새 버전은 지금 버전의 묶음을 이어받는다(위치는 문단을 따라간다).
        AI 가 쓴 글로 바뀐 버전(검토 반영·입력 변경 다시 쓰기·AI 다시 쓰기)은 표시를 규칙대로
        맞춘다."""
        if "photos" not in version.model_fields_set and previous is not None:
            carried = photo_rules.carry_positions(
                previous.sections, version.sections, previous.photos
            )
            version = version.model_copy(update={"photos": carried})
        if not version.photos or not self.photos_on():
            return version
        ai = version.origin in _AI_ORIGINS or version.note.startswith(_rewrite_note())
        if not ai:
            return version
        req = self.store.load_request(user, run_id)  # type: ignore[attr-defined]
        snapshot = self.store.load_snapshot(user, run_id)  # type: ignore[attr-defined]
        sections, groups, _report = self.generate.settle_photos(  # type: ignore[attr-defined]
            req, snapshot, version.sections, version.photos, attach=True
        )
        # 바뀌지 않은 항목은 그대로 — AI 가 다시 쓴 항목에만 규칙을 적용한다 (제안자가 표시를 뗀
        # 다른 항목에 앱이 다시 붙이지 않게)
        original = {s.key: s for s in version.sections}
        touched = set(version.changed_sections) if previous is not None else set(original)
        sections = [s if s.key in touched else original.get(s.key, s) for s in sections]
        return version.model_copy(update={"sections": sections, "photos": groups})

    # ── 묶음 조회 ────────────────────────────────────────
    async def run_photos(
        self, user: str, run_id: str, version: int | None = None
    ) -> dict[str, Any]:
        """그 버전의 묶음 (문서 순서) + 편집 가능 여부. 화면 모양은 entrypoints/views_photos."""
        state = await self.status(user, run_id)  # type: ignore[attr-defined]
        if version is None or version == state.draft_version:
            current = self._current_version(user, run_id, state)  # type: ignore[attr-defined]
        else:
            current = await self.get_version(user, run_id, version)  # type: ignore[attr-defined]
        from rra.domain.rules import review_flow

        editable = (
            self.photos_on()
            and review_flow.can_edit(state.status)
            and current.version == state.draft_version
            and self.store.load_working(user, run_id) is None  # type: ignore[attr-defined]
        )
        return {
            "run_id": run_id,
            "version": current.version,
            "editable": bool(editable),
            "groups": list(current.photos),
            "sections": list(current.sections),
            "order": self._photo_order(),
            "status": state.status,
        }

    async def run_photo_image(
        self, user: str, run_id: str, photo_id: str
    ) -> tuple[bytes, str] | None:
        """제안서 폴더에 있는 사진 파일 (소유자 확인은 status 가 한다 — 남의 run 은 RunNotFound)."""
        await self.status(user, run_id)  # type: ignore[attr-defined]
        if self.photo_store is None:
            return None
        return await asyncio.to_thread(self.photo_store.load, user, run_id, photo_id)

    # ── 묶음 바꾸기 ──────────────────────────────────────
    async def _photo_base(
        self, user: str, run_id: str, base_version: int
    ) -> tuple[RunState, DraftVersion, str]:
        if not self.photos_on():
            raise PhotoProblemError(problem("photos_off"))
        state, current, nxt = await self._figure_edit_base(  # type: ignore[attr-defined]
            user, run_id, base_version
        )
        if self.store.load_working(user, run_id) is not None:  # type: ignore[attr-defined]
            raise PhotoProblemError(problem("photo_unsaved_edits"))
        return state, current, nxt

    def _new_group_id(self, taken: set[str]) -> str:
        while True:
            gid = "pg" + self._new_token(4)  # type: ignore[attr-defined]
            if gid not in taken:
                return gid

    def _attach_files(self, user: str, run_id: str, groups: list[PhotoGroup]) -> list[PhotoGroup]:
        """묶음의 사진이 제안서 폴더(또는 보관함)에 있는지 보고 연결·크기 덮기. 없으면
        photo_missing,
        제안서 폴더 파일 수가 상한을 넘으면 photo_run_full."""
        store = self._photo_store()
        ids = self._ids(groups)
        before = store.count(user, run_id)
        metas = store.adopt(user, run_id, ids)
        if len(metas) < len(set(ids)):
            raise PhotoProblemError(problem("photo_missing"))
        if store.count(user, run_id) > max(before, self.photo_settings.run_max_files):
            raise PhotoProblemError(problem("photo_run_full"))
        return self._sized(groups, metas)

    def _validated(self, groups: list[PhotoGroup]) -> list[PhotoGroup]:
        try:
            check_groups(groups)
        except ValueError as exc:
            raise PhotoProblemError(
                PhotoProblem(code="photo_limit", status=422, detail=_first_error(exc))
            ) from None
        return groups

    def _save_photos(
        self,
        user: str,
        run_id: str,
        state: RunState,
        current: DraftVersion,
        groups: list[PhotoGroup],
        sections: list[Section],
        nxt: str,
        note: str,
    ) -> PhotoChange:
        if [g.model_dump() for g in groups] == [g.model_dump() for g in current.photos] and [
            s.model_dump() for s in sections
        ] == [s.model_dump() for s in current.sections]:
            return PhotoChange(current, False)
        from rra.domain.rules.versions import changed_sections

        touched = {g.section for g in [*groups, *current.photos] if g.section}
        touched |= set(changed_sections(current.sections, sections))
        self._note_photos(state, groups, None)
        new_version = DraftVersion(
            version=current.version + 1,
            origin="edit",
            sections=sections,
            created_at=self._clock(),  # type: ignore[attr-defined]
            note=note[:200],
            changed_sections=sorted(touched),
            annotations=current.annotations,
            evidence_decisions=current.evidence_decisions,
            figures=list(current.figures),
            photos=groups,
        )
        self._store_version(user, run_id, state, new_version, nxt)  # type: ignore[attr-defined]
        stored = self.store.load_version(user, run_id, new_version.version)  # type: ignore[attr-defined]
        return PhotoChange(stored or new_version, True)

    def _number(self, groups: Sequence[PhotoGroup], group_id: str) -> int:
        return photo_rules.numbering(groups, self._photo_order()).get(group_id, 0)

    async def add_photo_group(
        self,
        user: str,
        run_id: str,
        group: PhotoGroup,
        *,
        base_version: int,
        insert_ref: bool,
        ref_sentence_id: str | None = None,
    ) -> PhotoChange:
        """묶음 추가. insert_ref 면 고른 문장(없으면 묶음 바로 앞 문장) 끝에 "(사진 n)" 을
        붙인다."""
        state, current, nxt = await self._photo_base(user, run_id, base_version)
        taken = {g.id for g in current.photos}
        if group.id in taken:
            group = group.model_copy(update={"id": self._new_group_id(taken)})
        (group,) = self._resolve_photos([group])
        if not group.caption:
            raise PhotoProblemError(caption_problem([len(current.photos) + 1]))
        groups = self._validated([*current.photos, group])
        groups = await asyncio.to_thread(self._attach_files, user, run_id, groups)
        sections = photo_rules.renumber_sections(
            current.sections, current.photos, groups, self._photo_order()
        )
        ref = None
        number = self._number(groups, group.id)
        if insert_ref:
            sections, ref = self._insert_ref(sections, groups, group.id, ref_sentence_id)
        change = self._save_photos(
            user, run_id, state, current, groups, sections, nxt, f"{PHOTO_NOTE_ADD} — 사진 {number}"
        )
        change.ref = ref or {"number": number, "inserted": False, "sentence_id": None, "removed": 0}
        return change

    async def update_photo_group(
        self, user: str, run_id: str, group: PhotoGroup, *, base_version: int
    ) -> PhotoChange:
        """묶음 바꾸기(사진 교체·추가·삭제, 유형, 순서, 위치, 설명, 이름표, 자르기). 번호가 바뀌면
        본문의 표시를 새 번호로 고친다."""
        state, current, nxt = await self._photo_base(user, run_id, base_version)
        index = next((i for i, g in enumerate(current.photos) if g.id == group.id), None)
        if index is None:
            raise _NotFound()
        if not group.caption:
            raise PhotoProblemError(
                caption_problem([self._number(current.photos, group.id) or index + 1])
            )
        old = current.photos[index]
        (group,) = self._resolve_photos([group])
        if group.section != old.section and group.after == old.after:
            group = group.model_copy(update={"after": None})  # 항목이 바뀌면 항목 끝으로
        groups = list(current.photos)
        groups[index] = group
        groups = self._validated(groups)
        groups = await asyncio.to_thread(self._attach_files, user, run_id, groups)
        sections = photo_rules.renumber_sections(
            current.sections, current.photos, groups, self._photo_order()
        )
        number = self._number(groups, group.id)
        return self._save_photos(
            user,
            run_id,
            state,
            current,
            groups,
            sections,
            nxt,
            f"{PHOTO_NOTE_CHANGE} — 사진 {number}",
        )

    async def delete_photo_group(
        self, user: str, run_id: str, group_id: str, *, base_version: int
    ) -> PhotoChange:
        """묶음 삭제 — 본문의 그 표시를 떼고 뒤 번호를 당긴다 (파일은 이전 버전을 위해 남긴다)."""
        state, current, nxt = await self._photo_base(user, run_id, base_version)
        if all(g.id != group_id for g in current.photos):
            raise _NotFound()
        number = self._number(current.photos, group_id)
        sections, groups = photo_rules.remove_group(
            current.sections, current.photos, group_id, self._photo_order()
        )
        return self._save_photos(
            user,
            run_id,
            state,
            current,
            groups,
            sections,
            nxt,
            f"{PHOTO_NOTE_DELETE} — 사진 {number}",
        )

    async def order_photo_groups(
        self, user: str, run_id: str, order: Sequence[str], *, base_version: int
    ) -> PhotoChange:
        """같은 자리에 놓인 묶음들의 앞뒤 — 묶음 id 전체 목록. 번호가 바뀌면 본문 표시도 고친다."""
        state, current, nxt = await self._photo_base(user, run_id, base_version)
        ids = [g.id for g in current.photos]
        if sorted(order) != sorted(ids) or len(set(order)) != len(order):
            raise PhotoProblemError(
                PhotoProblem(
                    code="photo_order",
                    status=422,
                    detail="사진 묶음 목록이 지금 제안서와 다릅니다. 새로 고친 뒤 다시 해 주세요.",
                )
            )
        by_id = {g.id: g for g in current.photos}
        groups = [by_id[i] for i in order]
        sections = photo_rules.renumber_sections(
            current.sections, current.photos, groups, self._photo_order()
        )
        return self._save_photos(
            user, run_id, state, current, groups, sections, nxt, PHOTO_NOTE_ORDER
        )

    async def photo_ref(
        self,
        user: str,
        run_id: str,
        group_id: str,
        action: str,
        *,
        base_version: int,
        sentence_id: str | None = None,
    ) -> PhotoChange:
        """본문 표시 넣기(고른 문장, 없으면 묶음 바로 앞 문장)·빼기(그 번호의 표시 전부)."""
        state, current, nxt = await self._photo_base(user, run_id, base_version)
        if all(g.id != group_id for g in current.photos):
            raise _NotFound()
        number = self._number(current.photos, group_id)
        if action == "insert":
            sections, ref = self._insert_ref(
                current.sections, current.photos, group_id, sentence_id
            )
        else:
            removed = 0
            sections = []
            for sec in current.sections:
                sentences = []
                for s in sec.sentences:
                    if number in photo_rules.find_refs(s.text):
                        removed += 1
                        s = s.model_copy(update={"text": photo_rules.strip_refs(s.text, [number])})
                    sentences.append(s)
                sections.append(sec.model_copy(update={"sentences": sentences}))
            ref = {"number": number, "inserted": False, "sentence_id": None, "removed": removed}
        change = self._save_photos(
            user,
            run_id,
            state,
            current,
            list(current.photos),
            sections,
            nxt,
            f"{PHOTO_NOTE_REF} — 사진 {number}",
        )
        change.ref = ref
        return change

    def _insert_ref(
        self,
        sections: list[Section],
        groups: list[PhotoGroup],
        group_id: str,
        sentence_id: str | None,
    ) -> tuple[list[Section], dict[str, Any]]:
        """표시 붙이기 — 모델을 부르지 않는다. 고른 문장이 그 묶음의 항목이 아니면 쓰지 않는다."""
        group = next(g for g in groups if g.id == group_id)
        number = self._number(groups, group_id)
        key = group.section or photo_rules.DEFAULT_SECTION
        sec_index = next((i for i, s in enumerate(sections) if s.key == key), None)
        miss = {"number": number, "inserted": False, "sentence_id": None, "removed": 0}
        if sec_index is None or not sections[sec_index].sentences:
            return sections, miss
        sentences = list(sections[sec_index].sentences)
        target = _parse_sid(sentence_id, key, len(sentences))
        if target is None:
            anchor = len(sentences) if group.after is None else min(group.after, len(sentences))
            target = max(anchor - 1, 0)
        s = sentences[target]
        if number not in photo_rules.find_refs(s.text):
            sentences[target] = s.model_copy(
                update={"text": photo_rules.append_ref(s.text, number)}
            )
        out = list(sections)
        out[sec_index] = sections[sec_index].model_copy(update={"sentences": sentences})
        return out, {
            "number": number,
            "inserted": True,
            "sentence_id": f"s:{key}:{target}",
            "removed": 0,
        }

    # ── 마무리 ───────────────────────────────────────────
    def _photo_files(self, user: str, run_id: str, version: DraftVersion) -> list[PhotoGroupFiles]:
        """그 버전의 묶음 + 저장본 바이트 (문서 순서). 파일이 하나라도 없으면 그 묶음은 뺀다."""
        if not version.photos or not self.photos_on():
            return []
        store = self._photo_store()
        order = self._photo_order()
        numbers = photo_rules.numbering(version.photos, order)
        out: list[PhotoGroupFiles] = []
        for g in photo_rules.ordered(version.photos, order):
            images = [store.load(user, run_id, p.id) for p in g.photos]
            if any(i is None for i in images):
                continue
            out.append(
                PhotoGroupFiles(group=g, number=numbers[g.id], images=[i for i in images if i])
            )
        return out


class _NotFound(LookupError):
    """그런 묶음이 없다 — REST 404."""


PhotoGroupNotFound = _NotFound


def _parse_sid(sentence_id: str | None, key: str, count: int) -> int | None:
    if not sentence_id:
        return None
    parts = sentence_id.split(":")
    if len(parts) != 3 or parts[0] != "s" or parts[1] != key or not parts[2].isdigit():
        return None
    index = int(parts[2])
    return index if index < count else None


def _first_error(exc: ValueError) -> str:
    text = str(exc)
    return text if text and len(text) < 120 else "사진 묶음이 올바르지 않습니다."


def _rewrite_note() -> str:
    from rra.domain.rules.rewrite import REWRITE_NOTE

    return REWRITE_NOTE


__all__ = ["MAX_PHOTOS_TOTAL", "PhotoChange", "PhotoGroupNotFound", "PhotoMixin"]
