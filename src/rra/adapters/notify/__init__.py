"""알림 갈래 어댑터 (ADR 0093) — 앱 안 알림(`inapp`)·사내 업무메일(`mail`)·관리자 알림(`admin`).

이 패키지는 문서·제안서 저장소(`adapters.runs`·`adapters.persistence`)와 AI·문서 출력 어댑터
(`adapters.llm`·`adapters.rendering`)를 import 하지 않는다 — import-linter 계약
"notification adapters never read documents" 가 막는다. 메일에 문서 내용이 실릴 길이 구조로 없다.
"""

from rra.adapters.notify.admin import FileAdminInbox
from rra.adapters.notify.inapp import FileInbox
from rra.adapters.notify.jobs import FileJobState
from rra.adapters.notify.mail import NoMailSender, SmtpMailSender
from rra.adapters.notify.null import NoNotifier

__all__ = [
    "FileAdminInbox",
    "FileInbox",
    "FileJobState",
    "NoMailSender",
    "NoNotifier",
    "SmtpMailSender",
]
