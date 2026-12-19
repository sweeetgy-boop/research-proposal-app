"""사내 업무메일 — 표준 라이브러리 `smtplib` 로 글자 메일 한 통을 보낸다 (ADR 0093).

- **암호화 필수**: 포트 465 는 처음부터 TLS(`SMTP_SSL`), 그 밖은 `STARTTLS` 를 맺은 뒤에만
  로그인한다. 서버가 STARTTLS 를 내놓지 않으면 보내지 않는다(평문 로그인 없음). 인증서 검증은
  켜 둔다(`ssl.create_default_context`).
- 받는 사람은 **한 명**. 헤더는 `email.message.EmailMessage` 가 만든다 — 줄바꿈이 든 값은 거절한다
  (헤더 주입 차단). 누구에게 무엇을 보낼지는 이 어댑터가 정하지 않는다(`rules/notify`).
- 연결·응답마다 시간 제한(`timeout`)이 있고 전체도 그 두 배 안에 끝난다(단계마다 남은 시간을
  본다). 제한을 넘겨 실패로 답한 메일은 뒤늦게 보내지 않는다. 블로킹 호출은 `asyncio.to_thread`.
- 실패는 `MailSendError(종류)` 로만 알린다. 로그·예외에 주소·제목·본문·비밀번호·서버 응답 문구를
  남기지 않는다(오류 종류만).
"""

from __future__ import annotations

import asyncio
import logging
import smtplib
import ssl
import time
from collections.abc import Callable
from email.message import EmailMessage
from threading import Event
from typing import Any

from rra.application.ports.notifier import MailSendError

logger = logging.getLogger("rra.notify.mail")

SSL_PORT = 465
_FORBIDDEN_IN_ADDRESS = set(" ,;<>\"'()\\")


def _single_address(value: str) -> str:
    """주소 하나인지 — 빈칸·쉼표·꺾쇠·제어 문자가 있으면 거절(받는 사람을 늘릴 수 없게)."""
    if (
        not isinstance(value, str)
        or not value
        or value.count("@") != 1
        or any(ch in _FORBIDDEN_IN_ADDRESS or not ch.isprintable() for ch in value)
    ):
        raise MailSendError("rejected")
    return value


def build_message(sender: str, to: str, subject: str, body: str) -> EmailMessage:
    """글자 메일 한 통. 헤더 값에 줄바꿈이 있으면 MailSendError("rejected")."""
    message = EmailMessage()
    try:
        message["From"] = _single_address(sender)
        message["To"] = _single_address(to)
        message["Subject"] = subject
    except ValueError:  # 헤더에 줄바꿈 — EmailMessage 가 거절한다
        raise MailSendError("rejected") from None
    message.set_content(body, subtype="plain", charset="utf-8")
    return message


def _kind(exc: BaseException) -> str:
    if isinstance(exc, MailSendError):
        return exc.kind
    if isinstance(exc, smtplib.SMTPAuthenticationError):
        return "auth"
    if isinstance(exc, ssl.SSLError):
        return "tls"
    if isinstance(exc, TimeoutError):
        return "timeout"
    if isinstance(
        exc,
        smtplib.SMTPRecipientsRefused
        | smtplib.SMTPSenderRefused
        | smtplib.SMTPDataError
        | smtplib.SMTPNotSupportedError,
    ):
        return "rejected"
    if isinstance(exc, smtplib.SMTPConnectError | smtplib.SMTPServerDisconnected | OSError):
        return "connect"
    return "other"


class SmtpMailSender:
    """MailSenderPort — 설정 다섯 항목이 다 있을 때만 조립된다(없으면 `NoMailSender`)."""

    ready = True

    def __init__(
        self,
        *,
        host: str,
        port: int,
        user: str,
        password: str,
        sender: str,
        timeout: float = 10.0,
        smtp_factory: Callable[..., Any] = smtplib.SMTP,
        smtp_ssl_factory: Callable[..., Any] = smtplib.SMTP_SSL,
        context_factory: Callable[[], ssl.SSLContext] = ssl.create_default_context,
    ) -> None:
        self._host, self._port = host, int(port)
        self._user, self._password, self._sender = user, password, sender
        self._timeout = float(timeout)
        self._smtp, self._smtp_ssl, self._context = smtp_factory, smtp_ssl_factory, context_factory

    def __repr__(self) -> str:  # 값이 로그·오류 화면에 찍히지 않게
        return "SmtpMailSender(…)"

    def _connect(self, step: Callable[[Any], None]) -> Any:
        context = self._context()
        step(None)
        if self._port == SSL_PORT:
            return self._smtp_ssl(self._host, self._port, timeout=self._timeout, context=context)
        client = self._smtp(self._host, self._port, timeout=self._timeout)
        try:
            step(client)
            client.ehlo()
            if not client.has_extn("starttls"):
                raise MailSendError("tls")  # 암호화 없이 로그인하지 않는다
            step(client)
            client.starttls(context=context)
            step(client)
            client.ehlo()
        except BaseException:
            self._close(client)
            raise
        return client

    @staticmethod
    def _close(client: Any) -> None:
        try:
            client.quit()
        except Exception:  # noqa: BLE001 — 끊는 중의 오류는 버린다
            try:
                client.close()
            except Exception:  # noqa: BLE001, S110
                pass

    def _send_sync(self, message: EmailMessage, to: str, deadline: float, gave_up: Event) -> None:
        """한 통 보내기(블로킹). 전체가 deadline 안에 끝나게 단계마다 남은 시간을 본다 — 기다리던
        쪽이 이미 포기했으면(gave_up) **보내지 않는다**: "실패"로 답한 메일이 뒤늦게 가서 다시
        보내기와 겹치는 일(두 통)을 막는다."""

        def step(client: Any) -> None:
            left = deadline - time.monotonic()
            if gave_up.is_set() or left <= 0:
                raise TimeoutError
            sock = getattr(client, "sock", None)
            if sock is not None:
                sock.settimeout(min(self._timeout, left))

        client = self._connect(step)
        try:
            step(client)
            client.login(self._user, self._password)
            step(client)  # 보내기 직전에 한 번 더 — 여기를 지나면 보낸 것으로 친다
            refused = client.send_message(message, from_addr=self._sender, to_addrs=[to])
            if refused:
                raise MailSendError("rejected")
        finally:
            self._close(client)

    async def send(self, to: str, subject: str, body: str) -> None:
        gave_up = Event()
        try:
            message = build_message(self._sender, to, subject, body)
            total = self._timeout * 2
            deadline = time.monotonic() + total
            # 일하는 쪽이 스스로 deadline 을 지킨다. 바깥 제한은 그보다 조금 길다
            await asyncio.wait_for(
                asyncio.to_thread(self._send_sync, message, to, deadline, gave_up),
                timeout=total + self._timeout,
            )
        except Exception as exc:  # noqa: BLE001 — 종류만 남기고 바꿔 던진다(원래 문구에 주소가 있다)
            gave_up.set()
            kind = _kind(exc)
            logger.warning("notify.mail.send_failed error=%s", kind)
            raise MailSendError(kind) from None  # type: ignore[arg-type]


class NoMailSender:
    """메일 설정이 없을 때 — 준비되지 않음. 보내라고 하면 실패로 답한다(보내지 않는다)."""

    ready = False

    async def send(self, to: str, subject: str, body: str) -> None:
        raise MailSendError("other")
