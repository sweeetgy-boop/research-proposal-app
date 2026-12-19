"""사내 업무메일 — 표준 라이브러리 `smtplib` 로 글자 메일 한 통을 보낸다 (ADR 0093).

- **암호화 필수**: 포트 465 는 처음부터 TLS(`SMTP_SSL`), 그 밖은 `STARTTLS` 를 맺은 뒤에만
  로그인한다. 서버가 STARTTLS 를 내놓지 않거나 거절하면 보내지 않는다(평문 로그인 없음). 인증서
  검증은 켜 둔다(`ssl.create_default_context`).
- 받는 사람은 **한 명**. 헤더는 `email.message.EmailMessage` 가 만든다 — 줄바꿈이 든 값은 거절한다
  (헤더 주입 차단). `Date`·`Message-ID` 를 붙인다(Message-ID 의 도메인은 보내는 주소의 것).
  누구에게 무엇을 보낼지는 이 어댑터가 정하지 않는다(`rules/notify`).
- **한 번의 시도 전체에 기한**이 있다(`timeout` 의 두 배). 보내기(본문 전송)를 시작하기 전에 기한이
  지나면 보내지 않고 `timeout` 으로 답한다. 보내기를 **시작한 뒤** 기한을 넘기거나 연결이 끊기면
  서버가 받았는지 알 수 없다 — `unknown` 으로 답한다(부르는 쪽은 다시 보내지 않는다: 같은 메일이
  두 통 가는 것보다 한 통 빠지는 쪽을 고른다. 알림함에는 남아 있다). 일하는 스레드는 그 뒤에도
  소켓 제한 시간까지 남을 수 있다.
- 블로킹 호출은 `asyncio.to_thread`. 기다리던 쪽이 취소돼도(프로세스 종료) 포기 표시를 남겨
  아직 보내기 전이면 보내지 않는다.
- 실패는 `MailSendError(종류)` 로만 알린다. 로그·예외에 주소·제목·본문·비밀번호·서버 이름·서버
  응답 문구를 남기지 않는다(오류 종류만).
"""

from __future__ import annotations

import asyncio
import logging
import smtplib
import ssl
import time
from collections.abc import Callable
from email.message import EmailMessage
from email.utils import formatdate, make_msgid
from threading import Lock
from typing import Any

from rra.application.ports.notifier import MailSendError

logger = logging.getLogger("rra.notify.mail")

SSL_PORT = 465
_FORBIDDEN_IN_ADDRESS = set(" ,;<>\"'()\\")
# 보내기를 시작한 뒤라면 "서버가 받았는지 모름"이 되는 오류 종류(확실한 거절은 그대로 둔다)
_UNSURE_AFTER_SENDING = frozenset({"timeout", "connect", "other"})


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
        message["Date"] = formatdate(localtime=True)
        message["Message-ID"] = make_msgid(domain=sender.rsplit("@", 1)[1])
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


class _Attempt:
    """한 번의 시도 — 기다리는 쪽(포기)과 일하는 쪽(보내기 시작)이 같은 잠금 아래에서 본다.
    포기한 뒤에는 보내기를 시작하지 않고, 보내기를 시작한 뒤의 포기는 "결과 모름"이 된다."""

    def __init__(self) -> None:
        self._lock = Lock()
        self._gave_up = False
        self._sending = False

    @property
    def gave_up(self) -> bool:
        return self._gave_up

    def begin_sending(self) -> bool:
        """보내기를 시작해도 되는가 — 이미 포기했으면 False(보내지 않는다)."""
        with self._lock:
            if self._gave_up:
                return False
            self._sending = True
            return True

    def give_up(self) -> bool:
        """기다리기를 그만둔다 — 그때 이미 보내기를 시작했으면 True(결과를 알 수 없다)."""
        with self._lock:
            self._gave_up = True
            return self._sending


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
            try:
                client.starttls(context=context)
            except smtplib.SMTPException:  # 서버가 STARTTLS 를 거절했다 — 연결 오류가 아니다
                raise MailSendError("tls") from None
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

    def _send_sync(
        self, message: EmailMessage, to: str, deadline: float, attempt: _Attempt
    ) -> None:
        """한 통 보내기(블로킹). 단계마다 남은 시간을 보고, 기다리던 쪽이 포기했으면 멈춘다."""

        def step(client: Any) -> None:
            left = deadline - time.monotonic()
            if attempt.gave_up or left <= 0:
                raise TimeoutError
            sock = getattr(client, "sock", None)
            if sock is not None:
                sock.settimeout(min(self._timeout, left))

        client = self._connect(step)
        try:
            step(client)
            client.login(self._user, self._password)
            step(client)
            if not attempt.begin_sending():  # 여기를 지나면 서버가 받았을 수 있다
                raise TimeoutError
            # 받는 사람이 한 명이라 거절은 예외(SMTPRecipientsRefused)로 온다
            client.send_message(message, from_addr=self._sender, to_addrs=[to])
        finally:
            self._close(client)

    async def send(self, to: str, subject: str, body: str) -> None:
        attempt = _Attempt()
        try:
            message = build_message(self._sender, to, subject, body)
            total = self._timeout * 2
            deadline = time.monotonic() + total
            await asyncio.wait_for(
                asyncio.to_thread(self._send_sync, message, to, deadline, attempt),
                timeout=total + self._timeout,
            )
        except asyncio.CancelledError:  # 프로세스가 끝나는 중 — 부르는 쪽이 기록을 남긴다
            logger.warning("notify.mail.send_cancelled sending=%s", attempt.give_up())
            raise
        except Exception as exc:  # noqa: BLE001 — 종류만 남기고 바꿔 던진다(원래 문구에 주소가 있다)
            kind = _kind(exc)
            if attempt.give_up() and kind in _UNSURE_AFTER_SENDING:
                kind = "unknown"  # 보내기를 시작한 뒤였다 — 서버가 받았는지 알 수 없다
            logger.warning("notify.mail.send_failed error=%s", kind)
            raise MailSendError(kind) from None  # type: ignore[arg-type]
        finally:
            attempt.give_up()  # 어떤 길로 나가든 — 아직 보내기 전이면 일하는 쪽이 보내지 않는다


class NoMailSender:
    """메일 설정이 없을 때 — 준비되지 않음. 보내라고 하면 실패로 답한다(보내지 않는다)."""

    ready = False

    async def send(self, to: str, subject: str, body: str) -> None:
        raise MailSendError("other")
