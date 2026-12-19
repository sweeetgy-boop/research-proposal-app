"""관리자 화면 틀 (ADR 0093) — 메일 설정 상태("메일 설정 필요")와 관리자 알림함.
스위치는 `config/admin.yaml enabled`. 다른 기능은 자기 탭을 웹 `adminTabs` 와 `/v1/admin/…` 경로로
더한다(이 모듈을 고치지 않는다). 알림이 꺼져 있어도 화면은 열린다.
"""

from __future__ import annotations

NEEDS_PROJECTS = False  # 과제 폴더가 꺼져 있어도 관리자 화면은 산다


def build(parts):
    from rra.composition import build_admin_desk

    return build_admin_desk(parts.settings, notifier=parts.notifier, daily_jobs=parts.daily_jobs)
