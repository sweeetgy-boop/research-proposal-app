"""모델 자리 돌기 — 이름표를 나눈 단계의 대신하기를 정하는 **한 곳** (ADR 0146).

    turn = await take_turns(seats, attempt, settled=…, on_error=…)

자리(`Seat`)는 묻는 차례대로 놓는다. 가벼운 이름표(light)를 쓰는 단계는 그 자리에 `backed` 를
켜고 바로 뒤에 main 자리를 둔다. 기능은 자기 답 검사(`check(raw) → (값, 사유)`)만 알고, 누가
대신할지는 모른다 — 규칙 검사 결과가 이미 그 사유로 나오므로 새 포트가 필요 없다.

검사 결과의 뜻(`(값, 사유)`):
- `(값, None)` 쓸 수 있는 답. 여기서 끝난다.
- `(값, 사유)` 화면에 보일 결과는 있지만 **쓸 것이 없는 답**(모두 규칙에 걸림·빈 답). 대신할
  자리가 뒤에 있으면 그쪽에 한 번 더 묻고, 없으면 그대로 쓴다(종전과 같다).
- `(None, settled 의 사유)` 답했지만 남은 것이 없다(filtered·empty·skip). 대신할 자리가 있으면
  그쪽에 묻고, 없으면 그 답을 존중해 멈춘다.
- `(None, 그 밖의 사유)`·예외: 오류. 다음 자리로 넘어간다.

가벼운 모델이 답은 했는데(쓸 것이 없음) main 이 오류면 로컬까지 내려가지 않고 앞 답으로 끝낸다 —
로컬은 외부 모델이 모두 답하지 못했을 때만 쓴다(ADR 0038).
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable, Collection, Sequence
from dataclasses import dataclass, field
from typing import Any

from rra.application.ports.llm import LLMPort

logger = logging.getLogger("rra.model_turns")

LOCAL_TIER = "local"


@dataclass(frozen=True)
class Seat:
    label: str  # 실제 모델 이름 (기록용 — 화면에 내지 않는다)
    llm: LLMPort
    remote: bool = False
    tier: str | None = None  # llm.yaml 이름표의 칸 (main·light…), 로컬은 local
    backed: bool = False  # 바로 뒤 자리가 이 자리를 대신할 수 있다
    backup: bool = False  # 앞 자리를 대신하는 자리다

    def record(self) -> dict[str, Any] | None:
        """누가 답했는지 — 문서 meta 용(글 없음). 이름표를 모르는 자리(가짜 모드)는 None."""
        if self.tier is None:
            return None
        return {"tier": self.tier, "model": self.label, "backup": self.backup}


@dataclass
class Turn:
    value: Any = None
    reason: str | None = None  # 값이 없을 때의 사유
    seat: Seat | None = None  # 답을 낸 자리. 모두 오류면 None
    errors: list[str] = field(default_factory=list)  # 오류로 넘어간 자리들의 사유 (차례대로)


Attempt = Callable[[Seat], Awaitable[tuple[Any, str | None]]]


def seats_of(
    *,
    remote: LLMPort | None,
    remote_model: str,
    tier: str | None = None,
    backup: LLMPort | None = None,
    backup_model: str = "",
    backup_tier: str | None = None,
) -> list[Seat]:
    """외부 모델 자리 — 단계의 이름표, 그 뒤에 대신할 이름표(있을 때)."""
    if remote is None:
        return []
    first = Seat(remote_model, remote, remote=True, tier=tier, backed=backup is not None)
    if backup is None:
        return [first]
    return [first, Seat(backup_model, backup, remote=True, tier=backup_tier, backup=True)]


async def take_turns(
    seats: Sequence[Seat],
    attempt: Attempt,
    *,
    settled: Collection[str],
    on_error: Callable[[Seat, Exception], str],
    stage: str = "",
) -> Turn:
    """차례대로 묻고 첫 쓸 수 있는 답에서 멈춘다. on_error(자리, 예외) → 사유 코드(예외 글은
    남기지 않는다)."""
    held: Turn | None = None  # 가벼운 모델이 낸 '쓸 것이 없는 답' — 대신할 자리가 실패하면 쓴다
    errors: list[str] = []
    for seat in seats:
        if held is not None and not seat.backup:
            break
        try:
            value, reason = await attempt(seat)
            answered = value is not None or reason in settled
        except Exception as exc:  # noqa: BLE001 — 취소(CancelledError)는 여기 걸리지 않는다
            value, reason, answered = None, on_error(seat, exc), False
        if answered and not (seat.backed and reason is not None):
            if value is None and held is not None and held.value is not None:
                break  # 대신한 답도 빈손 — 보일 결과가 있는 앞 답을 쓴다
            done = Turn(value, None if value is not None else reason, seat, errors)
            _log(stage, done)
            return done
        if answered:
            held = Turn(value, None if value is not None else reason, seat, errors)
        else:
            errors.append(reason or "invalid")
        if seat.backed:
            logger.info(
                "model_turns.handed_over stage=%s tier=%s reason=%s",
                stage or "-",
                seat.tier,
                reason,
            )
    if held is not None:
        _log(stage, held)
        return held
    return Turn(None, errors[-1] if errors else None, None, errors)


def _log(stage: str, turn: Turn) -> None:
    """어느 이름표가 썼는지 한 줄 — 이름표를 나눈 단계만(그 밖의 단계는 종전 기록 그대로)."""
    seat = turn.seat
    if seat is None or not (seat.backed or seat.backup):
        return
    logger.info(
        "model_turns.answered stage=%s tier=%s model=%s backup=%s usable=%s",
        stage or "-",
        seat.tier,
        seat.label,
        seat.backup,
        turn.value is not None,
    )
