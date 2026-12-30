"""Argon 먼저, 실패면 로컬 — 작성·편집 AI 버튼(보강 질문·정책 작성안·보완 질문)의 공용 호출 순서.

원칙(2026-10-28, 레인 B · ADR "작성·편집 AI 버튼"): 외부 모델(Gemini 4 Argon, review 단계
provider — 일일 예산 래퍼·공유 호출 제한기는 조립이 씌운다)이 먼저 답하고, **오류 응답일 때만**
(호출 오류·429·예산, 교정 재요청 뒤에도 형식 오류) 로컬 모델이 같은 프롬프트로 답한다.
2026-10-28 밤(ADR 0038): 응답 시간 제한은 두지 않는다 — 늦은 답은 오류가 아니다(통신 10분
무응답만 연결 오류, llm.yaml timeout.read). 규칙에 걸러진 답(filtered)·"해당 없음"(empty)은
오류가 아니므로 로컬에 다시 묻지 않고 사유를 돌려준다. 로컬 호출은 전역 슬롯(local_gate)
안에서만. 끝내 값이 없으면 **사유 코드**를 돌려준다 — 화면은 빈 결과로 조용히 끝내지 않고
사유와 [다시 시도] 를 보인다.

사유 코드(REASON_LABELS): error·rate_limit·budget = 호출 실패, invalid = 형식 오류(교정 뒤에도),
filtered = 규칙에 걸러짐(근거·정책명·수치 검사로 전부 폐기), empty = 해당 없음(모델이 "없음" 이라고
답함), off = 꺼져 있음.

이름표를 나눈 단계(llm.yaml `tier: light` + `backup_tier: main`, ADR 0146)는 외부 자리가 둘이다 —
가벼운 모델이 오류를 내거나 쓸 것이 없는 답(filtered·empty)을 내면 main 이 한 번 대신한다. 그 판단은
`model_turns.take_turns` 한 곳에 있고 기능 코드는 모른다. 누가 답했는지는 `AskResult.made_by`.
예외 메시지는 남기지 않는다(제안 내용이 섞일 수 있다).
"""

from __future__ import annotations

import contextlib
import logging
from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from typing import Any, Generic, TypeVar

from rra.application.ports import LLMPort
from rra.application.ports.auth import BudgetExhausted
from rra.application.ports.llm import RateLimited, Stalled
from rra.application.usecases.model_turns import LOCAL_TIER, Seat, seats_of, take_turns

logger = logging.getLogger("rra.argon_first")

T = TypeVar("T")

# 화면 문구 (내부 코드를 그대로 보이지 않는다)
REASON_LABELS: dict[str, str] = {
    "error": "호출 실패",
    "rate_limit": "호출 실패 (호출 한도 — 잠시 뒤 다시 시도)",
    "budget": "호출 실패 (오늘 외부 호출 상한)",
    "invalid": "호출 실패 (응답 형식 오류)",
    "timeout": "응답 지연 (대기 상한 초과)",
    "filtered": "규칙에 걸러짐 (근거·정책명·수치 검사)",
    "empty": "해당 없음",
    "off": "꺼져 있음",
    "no_llm": "호출 실패 (쓸 수 있는 모델 없음)",
}
FAILURE_REASONS = frozenset({"error", "rate_limit", "budget", "invalid", "no_llm", "timeout"})

SETTLED = frozenset({"empty", "filtered"})  # 오류가 아닌 답 — 로컬에 다시 묻지 않는다


def reason_label(code: str | None) -> str | None:
    return None if code is None else REASON_LABELS.get(code, REASON_LABELS["error"])


def call_failure(exc: BaseException) -> str:
    if isinstance(exc, BudgetExhausted):
        return "budget"
    if isinstance(exc, RateLimited):
        return "rate_limit"
    if isinstance(exc, Stalled):
        return "timeout"
    return "error"


# check(raw) → (값, 사유). 값이 None 이면 사유: "invalid"(교정 재요청) | "filtered" | "empty".
# 값과 사유("filtered"|"empty")를 함께 주면 "보일 결과는 있지만 쓸 것이 없다" — 대신할 모델이 있으면
# 그쪽에 묻고, 없으면 그 값을 그대로 쓴다
Check = Callable[[str], tuple[Any, str | None]]


@dataclass
class AskResult(Generic[T]):  # noqa: UP046 — 다른 모듈과 같은 Generic 표기
    value: T | None = None
    model: str | None = None  # 답한 모델 라벨 (argon_model | local_model)
    fallback: bool = False  # 로컬이 대신 답했다
    reason: str | None = None  # 값이 없을 때 사유 코드
    calls: int = 0  # 실제 호출 수 (원격 + 로컬)
    remote_calls: int = 0
    # 답을 낸 모델의 이름표·이름·대신했는지 (문서 meta 용, 화면에 내지 않는다). 모두 오류면 None
    made_by: dict[str, Any] | None = None

    @property
    def reason_label(self) -> str | None:
        return reason_label(self.reason)

    def record(self) -> dict[str, Any]:
        """전송·작성 기록(본문 없음) — 화면·manifest 용."""
        return {
            "model": self.model,
            "fallback": self.fallback,
            "reason": self.reason,
            "reason_label": self.reason_label,
            "calls": self.calls,
            "remote_calls": self.remote_calls,
        }


@dataclass
class ArgonFirst:
    """argon(원격) → local(로컬) 순서. 둘 다 없으면 no_llm."""

    local: LLMPort | None
    argon: LLMPort | None = None
    local_gate: Callable[[], AbstractAsyncContextManager[None]] | None = None
    argon_model: str = "argon"
    local_model: str = "local"
    correction: str = (
        "[형식 교정 — 직전 응답은 형식 오류였음] "
        "설명·코드블록 없이 지시한 JSON 객체 하나만 내십시오."
    )
    tier: str | None = None  # argon 자리의 이름표 칸 (llm.yaml stages.<단계>.tier)
    backup: LLMPort | None = None  # argon 을 대신할 외부 모델 (stages.<단계>.backup_tier)
    backup_model: str = "backup"
    backup_tier: str | None = None
    stage: str = ""  # 로그용

    def _chain(self) -> list[Seat]:
        chain = seats_of(
            remote=self.argon,
            remote_model=self.argon_model,
            tier=self.tier,
            backup=self.backup,
            backup_model=self.backup_model,
            backup_tier=self.backup_tier,
        )
        if self.local is not None:
            chain.append(Seat(self.local_model, self.local, tier=LOCAL_TIER))
        return chain

    def _gate(self, remote: bool) -> AbstractAsyncContextManager[None]:
        if not remote and self.local_gate is not None:
            return self.local_gate()
        return contextlib.nullcontext()

    async def ask(
        self,
        prompt: str,
        *,
        system: str,
        check: Check,
        local_prompt: str | None = None,
        max_tokens: int | None = None,
    ) -> AskResult[Any]:
        """모델마다 1회 + 형식 오류(invalid)면 교정 재요청 1회. 다음 모델(로컬)로 넘어가는 것은 오류
        응답(호출 실패·교정 뒤에도 형식 오류)일 때만 — filtered·empty 는 그 답을 존중해 멈춘다.
        local_prompt: 로컬용 짧은 프롬프트(없으면 같은 것)."""
        out: AskResult[Any] = AskResult()
        chain = self._chain()
        if not chain:
            out.reason = "no_llm"
            return out

        async def attempt(seat: Seat) -> tuple[Any, str | None]:
            text = prompt if seat.remote or local_prompt is None else local_prompt

            async def once(body: str) -> tuple[Any, str | None]:
                raw = await seat.llm.complete(
                    body, system=system, max_tokens=max_tokens, json_mode=True
                )
                out.calls += 1
                out.remote_calls += int(seat.remote)
                return check(raw)

            async with self._gate(seat.remote):
                value, reason = await once(text)
                if value is None and reason == "invalid":
                    value, reason = await once(f"{text}\n\n{self.correction}")
            return value, reason or (None if value is not None else "invalid")

        def on_error(seat: Seat, exc: Exception) -> str:
            reason = call_failure(exc)
            if isinstance(exc, BudgetExhausted):  # 보내지 않았다 — 호출 수에 넣지 않는다
                logger.info("argon_first.failed model=%s reason=%s", seat.label, reason)
                return reason
            out.calls += 1  # 네트워크·429·서버 오류 — 사유 코드만
            out.remote_calls += int(seat.remote)
            code = getattr(exc, "code", None)  # 어댑터 예외 분류(auth·quota…, ADR 0055)
            logger.info(
                "argon_first.failed model=%s reason=%s kind=%s error=%s",
                seat.label,
                reason,
                code if isinstance(code, str) and code.isascii() else "-",
                type(exc).__name__,
            )
            return reason

        turn = await take_turns(
            chain, attempt, settled=SETTLED, on_error=on_error, stage=self.stage
        )
        out.value, out.reason = turn.value, turn.reason
        if turn.seat is not None:
            out.model = turn.seat.label
            out.fallback = (
                turn.value is not None and not turn.seat.remote and turn.seat is not chain[0]
            )
            out.made_by = turn.seat.record()
        return out
