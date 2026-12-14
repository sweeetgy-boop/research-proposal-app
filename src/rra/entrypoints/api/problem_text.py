"""오류 안내 문구 정리 — 화면에 내부 문구(상태 코드·변수 이름·설정 파일 이름)를 내보내지 않는다.

problem+json 의 detail 은 유스케이스 예외 문구를 그대로 싣는 경우가 많다(`str(exc)`). 그 문구에
run 상태 이름(drafted·final_reviewing…)이나 설정 파일 이름이 섞여 있으면 여기서 한국어 표기로
바꾼다. CLI·MCP·로그는 원래 문구를 그대로 쓴다 — REST 응답 한 곳(`problem_response`)에서만 부른다.

겹치는 기존 과제 확인(409, code=overlap_unconfirmed): 생성 요청이 차단 과제 확인 없이 왔을 때.
화면은 code 로 "유사과제 확인 단계로" 버튼을 보이고 문구는 detail 을 그대로 쓴다.
"""

from __future__ import annotations

import re

from fastapi.responses import JSONResponse

from rra.domain.rules.problem_labels import STATUS_LABELS

OVERLAP_UNCONFIRMED_CODE = "overlap_unconfirmed"
OVERLAP_UNCONFIRMED = "겹치는 기존 과제가 있습니다. 유사과제 확인 단계에서 확인해 주세요."
_PROBLEM_JSON = "application/problem+json"

_STATUS = re.compile(
    r"(?<![A-Za-z0-9_])("
    + "|".join(sorted(STATUS_LABELS, key=len, reverse=True))
    + r")(?![A-Za-z0-9_])"
)
# 흐름 동작 이름(domain/rules/review_flow.Event) — 문구에 섞여 나올 때만
_EVENTS = {
    "start_final_review": "최종 검토 시작",
    "finish_final_review": "최종 검토 완료",
    "fail_final_review": "최종 검토 실패 처리",
    "finish_draft_review": "1차 검토 완료",
    "fail_draft_review": "1차 검토 실패 처리",
    "draft_written": "초안 작성 완료",
    "final_review": "최종 검토",
    "finalize": "최종 마무리",
    "reopen": "다시 열기",
}
_EVENT = re.compile(
    r"(?<![A-Za-z0-9_])(" + "|".join(sorted(_EVENTS, key=len, reverse=True)) + r")(?![A-Za-z0-9_])"
)
# "(usability.yaml evidence_view)"·"(uv pip install -e '.[render]')" 같은 관리자용 덧말
_ADMIN_HINT = re.compile(r"\s*\((?:[a-z_]+\.yaml\b|uv pip\b)[^)]*\)")
_WORDS = (
    ("run_id", "제안서 번호"),
    ("문장 id", "문장 번호"),
)


def plain_detail(detail: str) -> str:
    """detail 속 내부 문구를 한국어 표기로. 다른 글자는 건드리지 않는다."""
    text = _ADMIN_HINT.sub("", detail or "")
    text = _STATUS.sub(lambda m: f"'{STATUS_LABELS[m.group(1)]}'", text)
    text = _EVENT.sub(lambda m: f"'{_EVENTS[m.group(1)]}'", text)
    for old, new in _WORDS:
        text = text.replace(old, new)
    return text


class OverlapUnconfirmed(Exception):
    """차단 유사과제가 있는데 확인(acknowledged) 없이 생성을 요청했다 (409)."""

    status_code = 409
    code = OVERLAP_UNCONFIRMED_CODE
    detail = OVERLAP_UNCONFIRMED


def overlap_unconfirmed_response(exc: OverlapUnconfirmed) -> JSONResponse:
    return JSONResponse(
        {
            "type": "about:blank",
            "title": "확인 필요",
            "status": exc.status_code,
            "detail": exc.detail,
            "code": exc.code,
        },
        status_code=exc.status_code,
        media_type=_PROBLEM_JSON,
    )
