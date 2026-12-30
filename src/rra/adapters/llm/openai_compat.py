"""LLMPort 구현 — OpenAI 호환 /v1/chat/completions (mlx-lm · OpenAI 공용).

두 provider 는 base_url·api_key 만 다르다. 나머지 규칙은 동일하다.

보안:
- H: provider=mlx 면 생성자에서 base_url 을 검증하고 루프백이 아니면 기동을 거부한다.
- A: json_mode 는 response_format 을 먼저 시도하고, 서버가 모르면 프롬프트 지시로 폴백한다.
     (파싱 자체는 유스케이스가 pydantic 으로 다시 검증한다)
- D·I: 예외 메시지에 api_key 를 마스킹하고 응답 본문은 200자로 절단한다. 인증 실패·429 는 본문 없이
       분류만 싣는다. 실패마다 경고 한 줄(종류·HTTP 상태·Google status/reason 열거값만, ADR 0055).
- 키 무효: Google 은 401 이 아니라 400 INVALID_ARGUMENT/API_KEY_INVALID 로 답한다 → LLMAuthError.
- 상태: status(LLMStatusPort)가 있으면 호출이 끝날 때마다 ok·key_invalid·quota·unavailable 를
       기록한다.
- DoS: max_tokens 상한, 프롬프트 길이 상한, 재시도 횟수·백오프 상한.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any, Literal

import httpx

from rra.adapters.llm import _endpoint, _payload, cost_meter
from rra.adapters.llm.errors import (
    LLMAuthError,
    LLMError,
    LLMQuotaExceeded,
    LLMRateLimited,
    LLMResponseInvalid,
    LLMStalled,
    LLMTimeout,
)
from rra.adapters.llm.rate_limiter import ModelPaused, RateLimiter, parse_retry_after
from rra.application.ports.llm_status import LLMStatusPort
from rra.domain.rules import llm_status

logger = logging.getLogger("rra.llm")

JsonMode = Literal["auto", "native", "prompt"]

DEFAULT_MAX_TOKENS = 1024
DEFAULT_MAX_TOKENS_CAP = 4096
DEFAULT_PROMPT_MAX_CHARS = 60_000
DEFAULT_TEMPERATURE = 0.2
MAX_LISTED_MODELS = 500
MAX_MODEL_ID_CHARS = 300
RETRYABLE_STATUS = frozenset({408, 409, 425, 429, 500, 502, 503, 504})
AUTH_STATUS = frozenset({401, 403})
REASONING_EFFORTS = frozenset({"low", "medium", "high"})  # none 금지
MAX_RETRY_AFTER_SEC = 300.0

JSON_FALLBACK_INSTRUCTION = (
    "출력은 JSON 하나만 내보내십시오. 코드블록·설명·머리말·꼬리말을 붙이지 마십시오."
)


@dataclass(frozen=True)
class RetryPolicy:
    attempts: int = 3
    backoff_sec: float = 0.5
    max_backoff_sec: float = 8.0

    def delay(self, attempt: int) -> float:
        return min(self.backoff_sec * (2 ** (attempt - 1)), self.max_backoff_sec)


class _ResponseFormatUnsupported(Exception):
    """내부 신호. 밖으로 나가지 않는다."""


class _Stall(Exception):
    """내부 신호 — 대기 상한 초과 1회. 밖으로는 LLMStalled 로 나간다."""


class OpenAICompatLLM:
    def __init__(
        self,
        base_url: str,
        model: str,
        *,
        provider: str = "mlx",
        api_key: str | None = None,
        max_tokens: int = DEFAULT_MAX_TOKENS,
        max_tokens_cap: int = DEFAULT_MAX_TOKENS_CAP,
        prompt_max_chars: int = DEFAULT_PROMPT_MAX_CHARS,
        temperature: float = DEFAULT_TEMPERATURE,
        json_mode: JsonMode = "auto",
        json_fallback_instruction: str = JSON_FALLBACK_INSTRUCTION,
        timeout: httpx.Timeout | float = 120.0,
        retry: RetryPolicy | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        allowed_hosts: list[str] | None = None,
        reasoning_effort: str | None = None,
        system_role: bool = True,
        stop: list[str] | None = None,
        limiter: RateLimiter | None = None,
        stage: str = "",
        status: LLMStatusPort | None = None,
        first_request_timeout: float | None = None,
        stall_seconds: float | None = None,
        stall_retries: int = 1,
        max_tokens_factor: float = 1.0,
        cache_write: bool = True,
        hand_over_on_429: bool = False,
    ):
        if json_mode not in ("auto", "native", "prompt"):
            raise ValueError(f"json_mode 는 auto|native|prompt 중 하나입니다: {json_mode}")
        if reasoning_effort is not None and reasoning_effort not in REASONING_EFFORTS:
            raise ValueError(
                f"reasoning_effort 는 low|medium|high 중 하나입니다 (none 금지): {reasoning_effort}"
            )
        self.provider = provider
        # H: 로컬 provider 는 루프백만. C: 원격은 allowed_hosts 에 있어야 한다. 위반 시 기동 거부
        self.base_url = _endpoint.guard_base_url(provider, base_url, allowed_hosts)
        self.reasoning_effort = reasoning_effort
        self.system_role = system_role  # model_profiles: False 면 system 을 user 앞에 붙인다
        self.stop = [s for s in (stop or []) if s]
        # 공유 제한기(동시성·분당 상한은 provider, 429 멈춤은 모델). None 이면 제한 없음 (로컬 mlx)
        self.limiter = limiter
        # 실패 경고 줄의 단계 이름·연결 상태 기록(ADR 0055, 원격 provider 만 조립이 넘긴다)
        self.stage = stage
        self.status = status
        # 벤치·진단용 집계 (본문은 담지 않는다): 호출 수·폴백 횟수·usage 최대 토큰·잘림(length) 횟수
        self.truncated = 0
        self.calls = 0
        self.fallbacks = 0
        self.max_prompt_tokens = 0
        self.max_completion_tokens = 0
        self.model = model
        self.max_tokens = max(1, min(max_tokens, max_tokens_cap))
        self.max_tokens_cap = max_tokens_cap
        # 추론 토큰을 max_tokens 안에 함께 세는 모델의 여유 배수 (llm.yaml models.<칸>, ADR 0146)
        self.max_tokens_factor = max(1.0, float(max_tokens_factor))
        # False 면 요청마다 캐시 쓰기를 끈다 (Gemini 전용 칸 — 조립이 gemini 단계에만 준다)
        self.cache_write = cache_write
        # 바로 뒤에 대신할 모델이 있는 단계(backup_tier): 429 면 기다려 다시 보내지 않고 넘긴다
        self.hand_over_on_429 = hand_over_on_429
        self.prompt_max_chars = prompt_max_chars
        self.temperature = temperature
        self.json_mode: JsonMode = json_mode
        self.json_fallback_instruction = json_fallback_instruction
        self.retry = retry or RetryPolicy()
        self._url = _endpoint.chat_url(self.base_url)
        self._api_key = (api_key or "").strip()
        self._headers = _endpoint.auth_headers(self._api_key)
        self._sleep = sleep
        self._native_json_supported: bool | None = None
        self._client = httpx.AsyncClient(timeout=timeout, transport=transport)
        # 단계별 대기 상한(llm.yaml stages.<단계>.wait, ADR 0089) — 원격 provider 만.
        # 한 번 보낸 요청이 이 초 안에 끝나지 않으면 끊고 stall_retries 번 다시 보낸다.
        # 그래도 안 되면 LLMStalled (유스케이스가 로컬·검토 없이 마무리로 넘어간다).
        # 429·5xx 재시도는 종전 retries 그대로
        self.stall_seconds = (
            float(stall_seconds)
            if stall_seconds and provider.lower() not in _endpoint.LOCAL_PROVIDERS
            else None
        )
        self.stall_retries = max(0, int(stall_retries))
        self.stalls = 0  # 대기 상한으로 끊은 횟수 (진단용)
        # 로컬 서버의 첫 요청(모델 적재)은 읽기 제한을 이 값 이상으로 — llm.yaml
        # timeout.first_request (healthz-status.md §3). 원격 provider 는 쓰지 않는다. 첫 전송에만
        self._first_request_timeout = (
            float(first_request_timeout)
            if first_request_timeout and provider.lower() in _endpoint.LOCAL_PROVIDERS
            else None
        )
        self._sent = 0

    def __repr__(self) -> str:  # D: 키가 repr 로 새지 않게 명시적으로 정의
        return (
            f"OpenAICompatLLM(provider={self.provider!r}, "
            f"base_url={self.base_url!r}, model={self.model!r})"
        )

    async def aclose(self) -> None:
        await self._client.aclose()

    async def list_models(self) -> list[str]:
        """GET /v1/models 의 id 목록 (진단용, 재시도 없음). 실패는 LLMError(클래스명만)."""
        try:
            resp = await self._client.get(
                _endpoint.models_url(self.base_url), headers=self._headers
            )
        except httpx.HTTPError as exc:
            raise LLMError(f"모델 목록을 가져오지 못했습니다 ({type(exc).__name__})") from None
        if resp.status_code >= 400:
            raise LLMError(f"모델 목록 요청이 거부됐습니다 (HTTP {resp.status_code})")
        try:
            data = resp.json().get("data")
        except (ValueError, AttributeError):
            raise LLMResponseInvalid("모델 목록 응답이 JSON 객체가 아닙니다.") from None
        if not isinstance(data, list):
            raise LLMResponseInvalid("모델 목록 응답에 data 배열이 없습니다.")
        ids = [m.get("id") for m in data[:MAX_LISTED_MODELS] if isinstance(m, dict)]
        return [i[:MAX_MODEL_ID_CHARS] for i in ids if isinstance(i, str)]

    async def __aenter__(self) -> OpenAICompatLLM:
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self.aclose()

    # ── LLMPort ────────────────────────────────────────────
    async def complete(
        self,
        prompt: str,
        *,
        system: str | None = None,
        max_tokens: int | None = None,
        json_mode: bool = False,
    ) -> str:
        if len(prompt) > self.prompt_max_chars:
            raise LLMError(
                f"프롬프트 길이 {len(prompt)} > 상한 {self.prompt_max_chars}. 전송하지 않았습니다.",
                code="not_sent",
            )

        def make(system_text: str | None) -> list[dict[str, Any]]:
            return _payload.build_messages(prompt, system_text, system_role=self.system_role)

        return await self._complete_with(
            make, system=system, max_tokens=max_tokens, json_mode=json_mode
        )

    async def _complete_with(
        self,
        make_messages: Callable[[str | None], list[dict[str, Any]]],
        *,
        system: str | None,
        max_tokens: int | None,
        json_mode: bool,
    ) -> str:
        """메시지 공장만 다른 공용 경로 — 텍스트(complete)·이미지(vision_reader) 가 같이 쓴다."""
        wanted = round((max_tokens or self.max_tokens) * self.max_tokens_factor)
        limit = max(1, min(wanted, self.max_tokens_cap))

        self.calls += 1
        if json_mode and self._try_native():
            payload = _payload.build_payload(
                model=self.model,
                messages=make_messages(system),
                max_tokens=limit,
                temperature=self.temperature,
                native_json=True,
                reasoning_effort=self.reasoning_effort,
                stop=self.stop,
                cache_write=self.cache_write,
            )
            try:
                data = await self._request(payload)
            except _ResponseFormatUnsupported:
                self._native_json_supported = False  # 이후 호출은 처음부터 폴백
                self.fallbacks += 1
            else:
                self._native_json_supported = True
                self._note_usage(data, limit)
                return _payload.extract_content(data)

        system_text = self._with_fallback(system) if json_mode else system
        payload = _payload.build_payload(
            model=self.model,
            messages=make_messages(system_text),
            max_tokens=limit,
            temperature=self.temperature,
            native_json=False,
            reasoning_effort=self.reasoning_effort,
            stop=self.stop,
            cache_write=self.cache_write,
        )
        data = await self._request(payload)
        self._note_usage(data, limit)
        return _payload.extract_content(data)

    def _note_usage(self, data: Any, limit: int) -> None:
        usage = _payload.extract_usage(data)
        self.max_prompt_tokens = max(self.max_prompt_tokens, usage.get("prompt_tokens", 0))
        self.max_completion_tokens = max(
            self.max_completion_tokens, usage.get("completion_tokens", 0)
        )
        # max_tokens 에서 잘림(finish_reason=length) — 섹션 JSON 깨짐의 한 원인이라 집계·경고한다
        if _payload.extract_finish_reason(data) == "length":
            self.truncated += 1
            logger.warning(
                "llm.truncated provider=%s model=%s max_tokens=%d completion_tokens=%s",
                self.provider,
                self.model,
                limit,
                usage.get("completion_tokens"),
            )

    # ── 내부 ───────────────────────────────────────────────
    def _try_native(self) -> bool:
        if self.json_mode == "prompt":
            return False
        if self.json_mode == "native":
            return True
        return self._native_json_supported is not False

    def _with_fallback(self, system: str | None) -> str:
        if not system:
            return self.json_fallback_instruction
        if self.json_fallback_instruction in system:
            return system
        return f"{system}\n\n{self.json_fallback_instruction}"

    def _redact(self, text: str) -> str:
        return _payload.redact(text, [self._api_key])

    def _request_timeout(self) -> httpx.Timeout | None:
        """첫 전송이고 로컬이면 읽기 제한을 first_request 이상으로 늘린 Timeout, 아니면 None."""
        if self._sent or self._first_request_timeout is None:
            return None
        base = self._client.timeout
        read = max(float(base.read or 0.0), self._first_request_timeout)
        return httpx.Timeout(connect=base.connect, read=read, write=base.write, pool=base.pool)

    async def _post(self, payload: dict[str, Any]) -> httpx.Response:
        extra: dict[str, Any] = {}
        if (timeout := self._request_timeout()) is not None:
            extra["timeout"] = timeout
        self._sent += 1
        if self.limiter is None:
            return await self._timed(
                self._client.post(self._url, json=payload, headers=self._headers, **extra)
            )
        try:  # 동시성·분당 상한(provider 공유)·429 대기(모델)
            await self.limiter.acquire(wait_pause=not self.hand_over_on_429)
        except ModelPaused:
            raise LLMRateLimited(
                f"LLM 호출 한도로 멈춰 있어 보내지 않았습니다 (provider={self.provider})"
            ) from None
        try:
            # 대기 상한은 제한기 줄을 선 뒤 실제 전송부터 센다
            return await self._timed(
                self._client.post(self._url, json=payload, headers=self._headers, **extra)
            )
        finally:
            self.limiter.release()

    async def _timed(self, call: Awaitable[httpx.Response]) -> httpx.Response:
        if self.stall_seconds is None:
            return await call
        try:
            return await asyncio.wait_for(call, self.stall_seconds)
        except TimeoutError as exc:
            self.stalls += 1
            raise _Stall from exc

    async def _request(self, payload: dict[str, Any]) -> Any:
        """요청 1건(재시도 포함). 끝나면 연결 상태를 기록하고, 실패면 경고 한 줄을 남긴다
        (ADR 0055)."""
        try:
            data = await self._request_with_retry(payload)
        except LLMError as exc:
            self._note_failure(exc)
            raise
        except asyncio.CancelledError:
            cost_meter.note(self.provider, payload)
            raise
        cost_meter.note(self.provider, payload, data)
        self._note_status(llm_status.OK)
        return data

    def _note_status(self, status: str | None) -> None:
        if status is None or self.status is None:
            return
        try:
            self.status.record(self.provider, status)
        except (OSError, ValueError) as exc:  # 상태 기록이 호출 결과를 바꾸지 않는다
            logger.debug("llm.status_failed err=%s", type(exc).__name__)

    def _note_failure(self, exc: LLMError) -> None:
        """실패 1건 = 경고 1줄. 열거값(종류·HTTP 상태·Google status/reason)만 — 키·URL·본문 없음."""
        logger.warning(_payload.FAILURE_LOG, *_payload.failure_args(self.provider, self.stage, exc))
        self._note_status(llm_status.status_for_code(exc.code))

    def _drop_cache_switch(self) -> None:
        logger.warning("llm.cache_control_rejected stage=%s", self.stage or "-")
        self.cache_write = True

    async def _request_with_retry(self, payload: dict[str, Any]) -> Any:
        native = "response_format" in payload
        last: LLMError | None = None
        extra_delay = 0.0
        stalls = 0
        attempt = 0
        refused: LLMError | None = None  # 캐시 칸을 실은 요청이 받은 까닭 모를 400
        while attempt < self.retry.attempts:
            attempt += 1
            extra_delay = 0.0
            try:
                resp = await self._post(payload)
            except _Stall:
                cost_meter.note(self.provider, payload)
                # 대기 상한: 종전 재시도 횟수와 따로 센다 — 처음 1번 + stall_retries 번만 보내고
                # 기다림 없이 바로 다시 보낸다
                # (사용자가 기다리는 전체 시간을 상한 × (1+재시도)로 묶는다)
                stalls += 1
                if stalls > self.stall_retries:
                    raise LLMStalled(
                        f"LLM 응답 지연 — {self.stall_seconds:.0f}초 안에 답이 없어 "
                        f"{stalls}번 보낸 뒤 멈췄습니다 (provider={self.provider})"
                    ) from None
                attempt -= 1  # 대기 상한 재시도는 일반 재시도 횟수를 쓰지 않는다
                continue
            except httpx.TimeoutException as exc:
                if _payload.maybe_billed(exc):
                    cost_meter.note(self.provider, payload)
                last = LLMTimeout(f"LLM 응답 시간 초과 ({type(exc).__name__})")
            except httpx.TransportError as exc:
                if _payload.maybe_billed(exc):
                    cost_meter.note(self.provider, payload)
                last = LLMError(
                    f"LLM 서버에 연결하지 못했습니다 ({type(exc).__name__})", code="connection"
                )
            else:
                status = resp.status_code
                if status < 400:
                    if self.limiter is not None:
                        self.limiter.note_success()
                    if refused is not None:  # 캐시 칸을 빼니 됐다 — 이후로도 뺀다
                        self._drop_cache_switch()
                    try:
                        return resp.json()
                    except (ValueError, RecursionError) as exc:
                        cost_meter.note(self.provider, payload)
                        raise LLMResponseInvalid(
                            "응답이 JSON 이 아닙니다.", http_status=status
                        ) from exc
                codes = _payload.error_codes(resp.text, [self._api_key])
                where: dict[str, Any] = {
                    "http_status": status,
                    "api_status": codes.status,
                    "api_reason": codes.reason,
                }
                # 401/403·키 무효 400(Google API_KEY_INVALID): 재시도 없음, 본문·키 노출 없음
                if status in AUTH_STATUS or _payload.is_key_invalid(status, resp.text, codes):
                    raise LLMAuthError(
                        f"LLM 인증 실패 (HTTP {status}, provider={self.provider}) — "
                        "API 키(.env)를 확인하세요. 재시도하지 않았습니다.",
                        **where,
                    )
                if "extra_body" in payload and _payload.is_cache_control_error(status, resp.text):
                    # 비용만 아끼는 칸 때문에 작성이 막히지 않게 — 빼고 다시 보내고, 이후로도 뺀다
                    self._drop_cache_switch()
                    payload = {k: v for k, v in payload.items() if k != "extra_body"}
                    attempt -= 1
                    continue
                body = self._redact(resp.text)
                if native and _payload.is_response_format_error(status, resp.text):
                    if self.json_mode == "native":
                        raise LLMError(
                            f"서버가 response_format 을 거부했습니다: {body}",
                            code="format",
                            **where,
                        )
                    raise _ResponseFormatUnsupported(body)
                message = f"LLM 오류 {status}: {body}"
                if "extra_body" in payload and _payload.is_unexplained_400(
                    status, resp.text, codes
                ):
                    # 캐시 칸 때문인지 본문이 말하지 않는다 — 한 번만 빼고 다시 보내 본다
                    refused = LLMError(message, code="http", **where)
                    payload = {k: v for k, v in payload.items() if k != "extra_body"}
                    attempt -= 1
                    continue
                if status == 400 and refused is not None:
                    raise refused  # 칸 탓이 아니었다 — 원래 오류로
                if status not in RETRYABLE_STATUS:
                    raise LLMError(message, code="http", **where)  # 4xx 는 재시도하지 않는다
                if status == 429:  # Retry-After 존중 + 공유 백오프
                    retry_after = parse_retry_after(resp.headers.get("Retry-After"))
                    if self.limiter is not None:
                        extra_delay = self.limiter.note_429(retry_after)
                    elif retry_after is not None:
                        extra_delay = min(retry_after, MAX_RETRY_AFTER_SEC)
                    # 본문 대신 분류만(할당량 소진 / 일반 호출 한도) — 재시도·백오프는 둘 다 같다
                    if _payload.is_quota_exhausted(resp.text, codes):
                        last = LLMQuotaExceeded(
                            f"LLM 할당량 소진 (HTTP 429, provider={self.provider})", **where
                        )
                    else:
                        last = LLMRateLimited(
                            f"LLM 호출 한도 초과 (HTTP 429, provider={self.provider})", **where
                        )
                    if self.hand_over_on_429:
                        raise last
                else:
                    last = LLMError(message, code="server" if status >= 500 else "http", **where)
            if attempt < self.retry.attempts:
                await self._sleep(max(self.retry.delay(attempt), extra_delay))
        raise last or LLMError("LLM 호출에 실패했습니다.")
