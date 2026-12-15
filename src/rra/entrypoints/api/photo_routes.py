"""현황 사진 경로 (ADR 0086, 계약 docs/contracts/site-photos.md 5절).

로직은 여기 두지 않는다 — 유스케이스(PhotoStaging)·RunManager 호출과 응답 모양 변환만.

보관함(① 에서 올린 사진, 제안서에 들어가기 전):
- POST   /v1/photos                    사진 한 장 올리기 — 몸통이 파일 그대로(멀티파트 아님)
- GET    /v1/photos/config             화면이 쓰는 제한값·넣을 수 있는 항목·안내 문구
- GET    /v1/photos?ids=a,b            보관함에 남아 있는지 (없어진 것은 missing)
- GET    /v1/photos/{photo_id}/image   보관함 사진 파일
- DELETE /v1/photos/{photo_id}         보관함에서 지우기

제안서의 사진 묶음 (버전에 들어간다 — 바꾸면 새 버전):
- GET    /v1/runs/{id}/photos                    묶음 목록 (version 을 주면 그 버전)
- POST   /v1/runs/{id}/photos                    묶음 추가 (+ 본문에 표시를 넣을지)
- POST   /v1/runs/{id}/photos/order              묶음 앞뒤 바꾸기
- PUT    /v1/runs/{id}/photos/{group_id}         묶음 바꾸기 (사진·유형·순서·위치·설명·자르기)
- DELETE /v1/runs/{id}/photos/{group_id}         묶음 삭제 (본문 표시 정리·번호 다시 매김)
- POST   /v1/runs/{id}/photos/{group_id}/ref     본문 표시 넣기·빼기
- GET    /v1/runs/{id}/photos/{photo_id}/image   제안서의 사진 파일

모든 경로는 로그인이 필요하고(인증 미들웨어), 상태를 바꾸는 요청은 CSRF 헤더가 필요하다. 남의 사진·
남의 제안서·없는 것은 같은 404. 새 POST 경로는 `domain/rules/guest_cap.PLAIN_POST` 에 있다
(외부 모델을 부르지 않는다).
"""

from __future__ import annotations

import re
import secrets
from collections.abc import Callable, Mapping
from typing import Any

from fastapi import FastAPI, HTTPException, Query, Request, Response
from fastapi.responses import JSONResponse

from rra.application.ports import RunNotFound
from rra.application.services.photo_mixin import PhotoGroupNotFound
from rra.application.services.run_manager import EditRejected
from rra.application.usecases.photos import PhotoProblemError
from rra.domain.rules.photo_intake import PhotoSettings, problem
from rra.entrypoints.api.schemas_photos import (
    MAX_LIST_IDS,
    PhotoChangeOut,
    PhotoGroupAddIn,
    PhotoGroupPutIn,
    PhotoLimitsOut,
    PhotoListOut,
    PhotoOrderIn,
    PhotoRefIn,
    PhotoUploadOut,
    RunPhotosOut,
)
from rra.entrypoints.views_photos import (
    photo_limits_payload,
    photo_meta_payload,
    run_photos_payload,
)

# 경로 인자의 꼴 — 이 꼴이 아니면 404 (경로 조각이 될 수 없는 글자만)
PHOTO_ID_PATTERN = "^[0-9a-f]{32}$"
GROUP_ID_PATTERN = "^pg[0-9a-z]{4,16}$"
_IDS = "^[0-9a-f]{32}(,[0-9a-f]{32})*$"
_PHOTO_ID = re.compile(PHOTO_ID_PATTERN)
_GROUP_ID = re.compile(GROUP_ID_PATTERN)
NOT_FOUND = "사진을 찾을 수 없습니다."
RUN_NOT_FOUND = "제안서를 찾을 수 없습니다."
GROUP_NOT_FOUND = "사진 묶음을 찾을 수 없습니다."
_PROBLEM_JSON = "application/problem+json"
_TITLES = {
    404: "없음",
    409: "상태 충돌",
    411: "본문 길이 필요",
    413: "본문 너무 큼",
    415: "지원하지 않는 형식",
    422: "처리할 수 없음",
    429: "요청 과다",
    507: "저장 공간 부족",
}


def photo_problem_response(exc: PhotoProblemError) -> JSONResponse:
    """사진 거절 → problem+json (detail 은 화면에 그대로 보일 문구, code 로 갈래를 나눈다)."""
    item = exc.problem
    return JSONResponse(
        {
            "type": "about:blank",
            "title": _TITLES.get(item.status, "오류"),
            "status": item.status,
            "detail": item.detail,
            "code": item.code,
        },
        status_code=item.status,
        media_type=_PROBLEM_JSON,
    )


def _image(found: tuple[bytes, str] | None) -> Response:
    if found is None:
        raise HTTPException(404, NOT_FOUND)
    data, mime = found
    return Response(
        content=data,
        media_type=mime,
        headers={"cache-control": "private, max-age=3600", "x-content-type-options": "nosniff"},
    )


def register(
    app: FastAPI,
    *,
    api_version: str,
    staging: Any | None,
    manager: Any,
    settings: PhotoSettings,
    owner_key: Callable[[Request], str],
    own: Callable[[Request, str], Any],
    titles: Callable[[], Mapping[str, str]],
    clean: Callable[[str], str],
) -> None:
    """경로 등록. staging(PhotoStaging) 이 None 이면 올리기는 photos_off(409)."""
    V = api_version
    RUN = f"/{V}/runs/{{run_id}}/photos"

    app.add_exception_handler(PhotoProblemError, _handle)  # type: ignore[arg-type]

    def _on() -> Any:
        if staging is None or not settings.enabled:
            raise PhotoProblemError(problem("photos_off"))
        return staging

    # ── 보관함 ────────────────────────────────────────────
    @app.post(f"/{V}/photos", status_code=201, response_model=PhotoUploadOut)
    async def photo_upload_route(request: Request) -> dict[str, Any]:
        """사진 한 장 올리기. 몸통 = 파일 바이트(Content-Length 필수, 한 장 상한까지).
        형식은 내용으로 판별하고(JPG·PNG·HEIC), 격리 자식 프로세스가 회전 반영 → 크기 줄임 →
        다시 인코딩(촬영 정보 제거)한 것만 저장한다. 오류: 411·413·415·422·429·507·409."""
        box = _on()
        length = request.headers.get("content-length")
        if length is None or not length.isdigit():
            raise HTTPException(411, "Content-Length 가 필요합니다.")
        view = await box.upload(owner_key(request), int(length), request.stream())
        return {"photo": photo_meta_payload(view.meta, view.expires_at)}

    @app.get(f"/{V}/photos/config", response_model=PhotoLimitsOut)
    async def photo_config_route(request: Request) -> dict[str, Any]:
        out = photo_limits_payload(settings, titles())
        out["enabled"] = bool(settings.enabled and staging is not None)
        return out

    @app.get(f"/{V}/photos", response_model=PhotoListOut)
    async def photo_list_route(
        request: Request, ids: str = Query(pattern=_IDS, max_length=33 * MAX_LIST_IDS)
    ) -> dict[str, Any]:
        """알고 있는 사진 id 들이 보관함에 남아 있는지. 보관함 전체를 훑는 목록은 없다."""
        wanted = ids.split(",")
        if len(wanted) > MAX_LIST_IDS:
            raise HTTPException(422, f"사진은 한 번에 {MAX_LIST_IDS}장까지 확인할 수 있습니다.")
        if staging is None:
            return {"photos": [], "missing": list(dict.fromkeys(wanted))}
        views, missing = await staging.lookup(owner_key(request), wanted)
        return {
            "photos": [photo_meta_payload(v.meta, v.expires_at) for v in views],
            "missing": missing,
        }

    @app.get(f"/{V}/photos/{{photo_id}}/image")
    async def photo_staged_image_route(request: Request, photo_id: str) -> Response:
        if staging is None or not _PHOTO_ID.match(photo_id):
            raise HTTPException(404, NOT_FOUND)
        return _image(await staging.image(owner_key(request), photo_id))

    @app.delete(f"/{V}/photos/{{photo_id}}", status_code=204)
    async def photo_delete_route(request: Request, photo_id: str) -> Response:
        if staging is not None and _PHOTO_ID.match(photo_id):
            await staging.delete(owner_key(request), photo_id)
        return Response(status_code=204)

    # ── 제안서의 사진 묶음 ────────────────────────────────
    async def _photos_out(owner: str, rid: str, version: int | None = None) -> dict[str, Any]:
        data = await manager.run_photos(owner, rid, version)
        return run_photos_payload(data, titles=titles(), clean=clean)

    async def _change(owner: str, rid: str, change: Any) -> dict[str, Any]:
        state = await manager.status(owner, rid)
        return {
            "run_id": rid,
            "status": state.status,
            "version": change.version.version,
            "created": change.created,
            "photos": await _photos_out(owner, rid),
            "ref": change.ref,
        }

    async def _act(request: Request, run_id: str, call: Callable[[str, str], Any]) -> dict:
        try:
            owner, rid = await own(request, run_id)
            change = await call(owner, rid)
            return await _change(owner, rid, change)
        except RunNotFound as exc:
            raise HTTPException(404, RUN_NOT_FOUND) from exc
        except PhotoGroupNotFound as exc:
            raise HTTPException(404, GROUP_NOT_FOUND) from exc
        except EditRejected as exc:  # 상태·기준 버전(VersionConflict)
            raise HTTPException(409, str(exc)) from exc

    def _group_id(value: str) -> str:
        if not _GROUP_ID.match(value):
            raise HTTPException(404, GROUP_NOT_FOUND)
        return value

    @app.get(RUN, response_model=RunPhotosOut)
    async def run_photos_route(
        request: Request, run_id: str, version: int | None = Query(default=None, ge=1, le=10_000)
    ) -> dict[str, Any]:
        try:
            owner, rid = await own(request, run_id)
            return await _photos_out(owner, rid, version)
        except RunNotFound as exc:
            raise HTTPException(404, RUN_NOT_FOUND) from exc
        except EditRejected as exc:  # 없는 버전
            raise HTTPException(404, str(exc)) from exc

    @app.post(RUN, response_model=PhotoChangeOut)
    async def run_photo_add_route(
        request: Request, run_id: str, body: PhotoGroupAddIn
    ) -> dict[str, Any]:
        group = body.group.group(body.group.id or "pg" + secrets.token_hex(4))
        return await _act(
            request,
            run_id,
            lambda owner, rid: manager.add_photo_group(
                owner,
                rid,
                group,
                base_version=body.base_version,
                insert_ref=body.insert_ref,
                ref_sentence_id=body.ref_sentence_id,
            ),
        )

    @app.post(f"{RUN}/order", response_model=PhotoChangeOut)
    async def run_photo_order_route(
        request: Request, run_id: str, body: PhotoOrderIn
    ) -> dict[str, Any]:
        return await _act(
            request,
            run_id,
            lambda owner, rid: manager.order_photo_groups(
                owner, rid, body.order, base_version=body.base_version
            ),
        )

    @app.put(f"{RUN}/{{group_id}}", response_model=PhotoChangeOut)
    async def run_photo_put_route(
        request: Request, run_id: str, group_id: str, body: PhotoGroupPutIn
    ) -> dict[str, Any]:
        gid = _group_id(group_id)
        if body.group.id not in (None, gid):
            raise HTTPException(422, "묶음 식별자가 경로와 다릅니다.")
        group = body.group.group(gid)
        return await _act(
            request,
            run_id,
            lambda owner, rid: manager.update_photo_group(
                owner, rid, group, base_version=body.base_version
            ),
        )

    @app.delete(f"{RUN}/{{group_id}}", response_model=PhotoChangeOut)
    async def run_photo_delete_route(
        request: Request, run_id: str, group_id: str, base_version: int = Query(ge=1, le=10_000)
    ) -> dict[str, Any]:
        gid = _group_id(group_id)
        return await _act(
            request,
            run_id,
            lambda owner, rid: manager.delete_photo_group(
                owner, rid, gid, base_version=base_version
            ),
        )

    @app.post(f"{RUN}/{{group_id}}/ref", response_model=PhotoChangeOut)
    async def run_photo_ref_route(
        request: Request, run_id: str, group_id: str, body: PhotoRefIn
    ) -> dict[str, Any]:
        gid = _group_id(group_id)
        return await _act(
            request,
            run_id,
            lambda owner, rid: manager.photo_ref(
                owner,
                rid,
                gid,
                body.action,
                base_version=body.base_version,
                sentence_id=body.sentence_id,
            ),
        )

    @app.get(f"{RUN}/{{photo_id}}/image")
    async def run_photo_image_route(
        request: Request,
        run_id: str,
        photo_id: str,
        version: int | None = Query(default=None, ge=1, le=10_000),
    ) -> Response:
        """제안서 폴더에 있는 사진만 (그 제안서의 어느 버전이든 — 복원을 위해 남긴 파일 포함)."""
        del version
        if not _PHOTO_ID.match(photo_id):
            raise HTTPException(404, NOT_FOUND)
        try:
            owner, rid = await own(request, run_id)
            found = await manager.run_photo_image(owner, rid, photo_id)
        except RunNotFound as exc:
            raise HTTPException(404, NOT_FOUND) from exc
        return _image(found)


async def _handle(_request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, PhotoProblemError)  # noqa: S101 — 이 처리기는 그 예외에만 등록된다
    return photo_problem_response(exc)
