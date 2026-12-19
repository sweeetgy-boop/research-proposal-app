"""알림 (ADR 0093) — 본인 알림함·알림 설정. 스위치는 `config/notify.yaml enabled`.

알림을 **보내는** 쪽은 `parts.notifier`(NotifierPort)이고 늘 조립돼 있다(꺼져 있으면 아무것도 하지
않는 자리 표시). 이 모듈이 만드는 것은 REST(`/v1/notifications`)가 읽는 쪽이다.
"""

from __future__ import annotations

NEEDS_PROJECTS = False  # 과제 폴더가 꺼져 있어도 알림은 산다


def build(parts):
    from rra.composition import build_notification_center, notify_settings

    if not notify_settings(parts.settings).enabled:
        return None
    return build_notification_center(parts.notifier)
