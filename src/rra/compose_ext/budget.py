"""제안서 "예상 연구비(안)" 조립 (ADR 0115). 스위치는 `config/budget.yaml enabled`.

- 설정(`BudgetSettings`)이 계산 규칙과 어긋나면(엔진이 모르는 세목·다른 계산식·순서) 읽을 때
  실패한다 — 앱이 뜨지 않고 무엇이 어긋났는지 문구로 알린다.
- 과학문화활동비 상한율은 연구계획서(`config/plans.yaml indirect_rate_percent`)와 **같아야 한다** —
  다르면 여기서 멈춘다(두 기능이 다른 상한을 쓰지 않게. 연구계획서 기능이 꺼져 있어도 본다).
- AI 는 품목·산출근거 제안 하나(`_budget_suggest.py`, ADR 0119). 검색·새 어댑터 없음. 저장은 과제
  폴더(`parts.projects`), 본문 금액은 `parts.runs`.
- 별첨 원천을 RunManager 에 건다(ADR 0117) — 제안서를 마무리할 때 산출내역이 표로 붙는다.
"""

from __future__ import annotations


def build(parts):
    from rra.domain.models.budget import BudgetSettings

    cfg = parts.feature_config("budget", BudgetSettings)
    if not cfg.enabled:
        return None
    from rra.application.usecases.budget import BudgetAppendixSource, BudgetDesk
    from rra.compose_ext._budget_suggest import build_suggester
    from rra.domain.models.budget import APPENDIX_NAME
    from rra.domain.models.plans import PlansSettings

    plans = parts.feature_config("plans", PlansSettings)
    if plans.indirect_rate_percent != cfg.indirect_rate_percent:
        raise ValueError(
            "과학문화활동비 상한율이 서로 다릅니다 — config/budget.yaml indirect_rate_percent "
            f"({cfg.indirect_rate_percent})와 config/plans.yaml indirect_rate_percent"
            f"({plans.indirect_rate_percent})를 같은 값으로 맞춰 주십시오."
        )
    desk = BudgetDesk(projects=parts.projects, runs=parts.runs, settings=cfg)
    desk.suggester = build_suggester(parts, cfg)  # AI 품목·산출근거 제안 (ADR 0119)
    parts.runs.add_appendix_source("budget", BudgetAppendixSource(desk), label=APPENDIX_NAME)
    return desk
