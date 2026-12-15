"""현황 사진 경로 (ADR 0086, 계약 docs/contracts/site-photos.md 5절) — 1단계 뼈대.

경로·요청·응답 모양만 확정했다. 모든 경로가 501 을 돌려주고, `create_app` 에는 아직 붙이지 않았다
(2단계 백엔드 갈래가 채운 뒤 붙인다). 로직은 여기 두지 않는다 — 유스케이스 호출만.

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

from fastapi import FastAPI, HTTPException, Query, Request, Response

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

NOT_READY = "현황 사진 기능은 준비 중입니다."
# 경로 인자의 꼴 — 2단계에서 이 꼴이 아니면 404 로 돌려준다 (경로 조각이 될 수 없는 글자만)
PHOTO_ID_PATTERN = "^[0-9a-f]{32}$"
GROUP_ID_PATTERN = "^pg[0-9a-z]{4,16}$"
_IDS = "^[0-9a-f]{32}(,[0-9a-f]{32})*$"


def _not_ready() -> HTTPException:
    return HTTPException(501, NOT_READY)


def register(app: FastAPI, *, api_version: str) -> None:
    """경로 등록 (뼈대). 2단계에서 유스케이스·소유자 확인 함수를 인자로 받는다."""
    V = api_version
    RUN = f"/{V}/runs/{{run_id}}/photos"

    # ── 보관함 ────────────────────────────────────────────
    @app.post(f"/{V}/photos", status_code=201, response_model=PhotoUploadOut)
    async def photo_upload_route(request: Request) -> PhotoUploadOut:
        """사진 한 장 올리기. 몸통 = 파일 바이트(Content-Length 필수, 한 장 상한까지).
        형식은 내용으로 판별하고(JPG·PNG·HEIC), 격리 자식 프로세스가 회전 반영 → 크기 줄임 →
        다시 인코딩(촬영 정보 제거)한 것만 저장한다. 오류: 413·415·422·429·507·409."""
        raise _not_ready()

    @app.get(f"/{V}/photos/config", response_model=PhotoLimitsOut)
    async def photo_config_route(request: Request) -> PhotoLimitsOut:
        raise _not_ready()

    @app.get(f"/{V}/photos", response_model=PhotoListOut)
    async def photo_list_route(
        request: Request, ids: str = Query(pattern=_IDS, max_length=33 * MAX_LIST_IDS)
    ) -> PhotoListOut:
        """알고 있는 사진 id 들이 보관함에 남아 있는지. 보관함 전체를 훑는 목록은 없다."""
        raise _not_ready()

    @app.get(f"/{V}/photos/{{photo_id}}/image")
    async def photo_staged_image_route(request: Request, photo_id: str) -> Response:
        raise _not_ready()

    @app.delete(f"/{V}/photos/{{photo_id}}", status_code=204)
    async def photo_delete_route(request: Request, photo_id: str) -> Response:
        raise _not_ready()

    # ── 제안서의 사진 묶음 ────────────────────────────────
    @app.get(RUN, response_model=RunPhotosOut)
    async def run_photos_route(
        request: Request, run_id: str, version: int | None = Query(default=None, ge=1, le=10_000)
    ) -> RunPhotosOut:
        raise _not_ready()

    @app.post(RUN, response_model=PhotoChangeOut)
    async def run_photo_add_route(
        request: Request, run_id: str, body: PhotoGroupAddIn
    ) -> PhotoChangeOut:
        raise _not_ready()

    @app.post(f"{RUN}/order", response_model=PhotoChangeOut)
    async def run_photo_order_route(
        request: Request, run_id: str, body: PhotoOrderIn
    ) -> PhotoChangeOut:
        raise _not_ready()

    @app.put(f"{RUN}/{{group_id}}", response_model=PhotoChangeOut)
    async def run_photo_put_route(
        request: Request, run_id: str, group_id: str, body: PhotoGroupPutIn
    ) -> PhotoChangeOut:
        raise _not_ready()

    @app.delete(f"{RUN}/{{group_id}}", response_model=PhotoChangeOut)
    async def run_photo_delete_route(
        request: Request, run_id: str, group_id: str, base_version: int = Query(ge=1, le=10_000)
    ) -> PhotoChangeOut:
        raise _not_ready()

    @app.post(f"{RUN}/{{group_id}}/ref", response_model=PhotoChangeOut)
    async def run_photo_ref_route(
        request: Request, run_id: str, group_id: str, body: PhotoRefIn
    ) -> PhotoChangeOut:
        raise _not_ready()

    @app.get(f"{RUN}/{{photo_id}}/image")
    async def run_photo_image_route(
        request: Request,
        run_id: str,
        photo_id: str,
        version: int | None = Query(default=None, ge=1, le=10_000),
    ) -> Response:
        raise _not_ready()
