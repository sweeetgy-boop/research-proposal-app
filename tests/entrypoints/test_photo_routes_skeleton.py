"""현황 사진 경로 뼈대 (ADR 0086, 계약 5절) — 경로 목록·요청 모양이 계약과 같은지, 새 POST 경로가
공용 계정 상한 표에 있는지. 2단계에서 경로를 채우면 501 검사는 실제 동작 시험으로 바뀐다."""

from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError

from rra.domain.rules import guest_cap
from rra.entrypoints.api.photo_routes import NOT_READY, register
from rra.entrypoints.api.schemas_photos import (
    PhotoGroupAddIn,
    PhotoGroupIn,
    PhotoGroupPutIn,
    PhotoIn,
)

RUN = "/v1/runs/{run_id}/photos"
CONTRACT = {
    ("POST", "/v1/photos"),
    ("GET", "/v1/photos/config"),
    ("GET", "/v1/photos"),
    ("GET", "/v1/photos/{photo_id}/image"),
    ("DELETE", "/v1/photos/{photo_id}"),
    ("GET", RUN),
    ("POST", RUN),
    ("POST", f"{RUN}/order"),
    ("PUT", f"{RUN}/{{group_id}}"),
    ("DELETE", f"{RUN}/{{group_id}}"),
    ("POST", f"{RUN}/{{group_id}}/ref"),
    ("GET", f"{RUN}/{{photo_id}}/image"),
}
PID = "0" * 31 + "1"
RID = "20261215090000-abcd1234"


@pytest.fixture(scope="module")
def app() -> FastAPI:
    made = FastAPI()
    register(made, api_version="v1")
    return made


def test_paths_match_the_contract(app):
    found = {
        (method.upper(), path) for path, ops in app.openapi()["paths"].items() for method in ops
    }
    assert found == CONTRACT


def test_new_post_paths_are_plain_posts_for_the_guest_cap(app):
    posts = [p for p, ops in app.openapi()["paths"].items() if "post" in ops]
    assert len(posts) == 4
    for path in posts:
        real = path.replace("{run_id}", RID).replace("{group_id}", "pgabc123")
        assert guest_cap.is_plain_post(real), path
        assert not guest_cap.is_ai_call("POST", real), path  # 사진 경로는 외부 모델을 부르지 않는다


def test_every_route_answers_not_ready_until_phase_two(app):
    client = TestClient(app)
    group = {"photos": [{"id": PID}]}
    calls = [
        client.post("/v1/photos", content=b"\xff\xd8\xff"),
        client.get("/v1/photos/config"),
        client.get(f"/v1/photos?ids={PID}"),
        client.get(f"/v1/photos/{PID}/image"),
        client.delete(f"/v1/photos/{PID}"),
        client.get(f"/v1/runs/{RID}/photos"),
        client.post(
            f"/v1/runs/{RID}/photos",
            json={"base_version": 1, "group": group, "insert_ref": True},
        ),
        client.post(
            f"/v1/runs/{RID}/photos/order", json={"base_version": 1, "order": ["pgabc123"]}
        ),
        client.put(f"/v1/runs/{RID}/photos/pgabc123", json={"base_version": 1, "group": group}),
        client.delete(f"/v1/runs/{RID}/photos/pgabc123?base_version=1"),
        client.post(
            f"/v1/runs/{RID}/photos/pgabc123/ref", json={"base_version": 1, "action": "insert"}
        ),
        client.get(f"/v1/runs/{RID}/photos/{PID}/image"),
    ]
    assert [r.status_code for r in calls] == [501] * len(CONTRACT)
    assert calls[0].json()["detail"] == NOT_READY


def test_request_bodies_refuse_unknown_fields_and_missing_answers(app):
    client = TestClient(app)
    base = f"/v1/runs/{RID}/photos"
    group = {"photos": [{"id": PID}]}
    # 본문에 표시를 넣을지는 화면이 물어서 보내야 한다 — 빠지면 422
    assert client.post(base, json={"base_version": 1, "group": group}).status_code == 422
    assert client.post(base, json={"group": group, "insert_ref": False}).status_code == 422
    extra = {"base_version": 1, "group": {**group, "width": 10}}
    assert client.put(f"{base}/pgabc123", json=extra).status_code == 422
    assert client.get("/v1/photos?ids=../etc").status_code == 422
    assert client.delete(f"{base}/pgabc123").status_code == 422  # base_version 없음


def test_group_body_becomes_a_domain_group_and_never_carries_pixel_sizes():
    body = PhotoGroupIn(
        kind="sequence",
        caption="점검 절차",
        section="method",
        after=1,
        photos=[PhotoIn(id=PID, label="진입", note="2명", focus_y=0.2)],
    )
    group = body.group("pgnew001")
    assert group.id == "pgnew001" and group.kind == "sequence" and group.after == 1
    assert group.photos[0].label == "진입" and group.photos[0].focus_y == 0.2
    assert (group.photos[0].width, group.photos[0].height) == (0, 0)  # 서버가 채운다
    assert PhotoGroupPutIn(base_version=2, group=body.model_copy(update={"id": "pgkeep01"})).group
    with pytest.raises(ValidationError):
        PhotoIn(id=PID, width=100)  # type: ignore[call-arg]
    with pytest.raises(ValidationError):
        PhotoGroupAddIn(base_version=1, group=body)  # type: ignore[call-arg]
    with pytest.raises(ValidationError, match="묶음 식별자"):
        body.group()  # id 가 없으면 서버가 만든 id 를 줘야 한다
