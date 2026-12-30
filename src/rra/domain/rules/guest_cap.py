"""공용 계정 하루 AI 호출 상한 — 어떤 요청을 "AI 호출"로 세는가 (ADR 0069, 순수 규칙).

공용 계정은 여럿이 한 계정을 쓰고 비밀번호가 짧을 수 있다(ADR 0068). 계정이 새어 나가도 외부 LLM
요금과 자료원 한도(KIPRIS 등)가 하루 상한 안에 묶이도록, 공용 계정이 보낸 요청 가운데 외부 LLM·
실시간 검색을 부르는 것만 센다. 상한에 닿으면 공용 계정의 그런 요청만 거절한다 — 사번·관리자는
세지도 막지도 않고, 공용 계정도 읽기·저장·내려받기는 계속 된다.

새 POST 경로를 만들면 `AI_POST` 나 `PLAIN_POST` 중 한 곳에 넣는다(시험이 빠진 경로를 잡는다).

새 기능 경로의 규약 (ADR 0092) — 표를 고치지 않는다: `FEATURE_PREFIXES` 의 접두어(`/v1/projects`,
`/v1/docs`, `/v1/trends` …) 아래 POST 는 경로에 `ai` 구간이 있으면 AI 호출, 없으면 일반 요청이다
(예 `POST /v1/trends/ai/report`, `POST /v1/docs/{id}/ai/draft` 는 세고 `POST /v1/projects` 는 세지
않는다). **AI·실시간 검색을 부르는 POST 는 반드시 `ai` 구간을 둔다.**
"""

from __future__ import annotations

import re

_RUN = r"/v1/runs/[^/]+"

# 외부 LLM(Argon)·그림 생성·실시간 검색(ScienceON·NTIS·OpenAlex·KIPRIS)을 부를 수 있는 요청
AI_POST: tuple[str, ...] = (
    r"/v1/precheck",
    r"/v1/precheck/(judgment|plan/polish|ntis-outcomes|clarify|differentiate|comparison|brief)",
    r"/v1/precheck/recommendations(/more|/stream)?",
    r"/v1/ideas/(diagnose|diagnose/edit|structure|structure/merge|policy-cards|policy-cards/polish)",
    r"/v1/runs",
    rf"{_RUN}/(resume|review|final-review|regenerate|policy-cards|policy-cards/polish)",
    rf"{_RUN}/figures(/techniques|/[^/]+)?",
    rf"{_RUN}/sections/[^/]+/(rewrite|answers)",
    rf"{_RUN}/local-review/[^/]+/retry",
)
# 저장된 자료·파일만 다루는 요청 (세지 않는다)
PLAIN_POST: tuple[str, ...] = (
    r"/v1/session",
    r"/v1/search",
    r"/v1/precheck/choices",
    r"/v1/precheck/recommendations/[^/]+/apply",
    r"/v1/ideas/(policy-suggestions|notices)",
    rf"{_RUN}/(revert|edits|versions|confirm|finalize|feedback|reopen|policy-choice)",
    rf"{_RUN}/versions/[^/]+/restore",
    rf"{_RUN}/final-review/cancel",
    rf"{_RUN}/evidence-decisions(/bulk-approve)?",
    rf"{_RUN}/request/preview",
    rf"{_RUN}/sections/[^/]+/rewrite/apply",
    rf"{_RUN}/local-review/[^/]+/(apply|dismiss)",
    # 현황 사진 (ADR 0086) — 올리기·묶음 편집은 파일과 버전만 다룬다. 외부 모델을 부르지 않는다
    r"/v1/photos",
    rf"{_RUN}/photos(/order|/[^/]+/ref)?",
)

# 새 기능 경로의 접두어 (ADR 0092) — 이 아래 POST 는 경로의 `ai` 구간 유무로 나눈다
FEATURE_PREFIXES: tuple[str, ...] = (
    "projects",
    "docs",
    "forms",
    "notifications",
    "admin",
    "feasibility",
    "plans",
    "deadlines",
    "outcomes",
    "feedback",
    "refine",
    "trends",
    "shares",
    "patents",
    "slides",
    "promo",
    "reports",
    "budget",
    "editor",
    "ratings",
    "final-reports",
    "periodicals",
)
AI_SEGMENT = "ai"
_FEATURE = re.compile(rf"/v1/(?:{'|'.join(FEATURE_PREFIXES)})((?:/[^/]+)*)")

_AI = re.compile("|".join(f"(?:{p})" for p in AI_POST))
_PLAIN = re.compile("|".join(f"(?:{p})" for p in PLAIN_POST))

GUEST_KIND = "guest"
CAP_MESSAGE = (
    "공용 계정의 오늘 AI 사용 한도에 닿았습니다. 내일 다시 쓰거나 사번으로 로그인해 주십시오. "
    "지금까지 만든 제안서는 그대로 열고 내려받을 수 있습니다."
)


def feature_post(path: str) -> str | None:
    """새 기능 접두어 아래 경로면 "ai"(경로에 `ai` 구간이 있다) 또는 "plain", 아니면 None."""
    m = _FEATURE.fullmatch(path.rstrip("/") or "/")
    if m is None:
        return None
    return "ai" if AI_SEGMENT in m.group(1).split("/") else "plain"


def is_ai_call(method: str, path: str) -> bool:
    """외부 LLM·실시간 검색을 부를 수 있는 요청인가."""
    if method.upper() != "POST":
        return False
    clean = path.rstrip("/") or "/"
    return _AI.fullmatch(clean) is not None or feature_post(clean) == "ai"


def is_plain_post(path: str) -> bool:
    """세지 않기로 정한 POST 경로인가 (시험이 경로 표의 빠짐을 볼 때 쓴다)."""
    clean = path.rstrip("/") or "/"
    return _PLAIN.fullmatch(clean) is not None or feature_post(clean) == "plain"


def counts(principal_kind: str | None, method: str, path: str) -> bool:
    """이 요청을 공용 계정 하루 상한에 세는가 — 공용 계정이 보낸 AI 호출만."""
    return principal_kind == GUEST_KIND and is_ai_call(method, path)


def cap_log_line(limit: int) -> str:
    """상한에 닿았을 때 남기는 로그 한 줄 (아이디·접속 주소 없음)."""
    return f"api.guest.ai_cap reached limit={int(limit)}"


USAGE_LOG_EVERY = 50  # 상한 없이 세기만 할 때 이만큼마다 로그 한 줄 (ADR 0070)


def usage_log_due(count: int, every: int | None = None) -> bool:
    """오늘 공용 계정 AI 호출 수가 로그를 남길 차례인가 (every 의 배수, 기본 USAGE_LOG_EVERY)."""
    step = USAGE_LOG_EVERY if every is None else every
    return step > 0 and count > 0 and count % step == 0


def usage_log_line(count: int) -> str:
    """세기만 하는 방식의 사용량 로그 한 줄 (아이디·접속 주소 없음)."""
    return f"api.guest.ai_usage count={int(count)}"
