"""정기 보고서의 자료원 조립 (ADR 0147) — `config/periodicals.yaml sources` 의 줄마다 어댑터 하나.

    from rra.compose_ext._periodical_sources import periodical_sources
    sources = periodical_sources(parts.settings, cfg)      # 켜진 것만, 설정의 차례대로

자료원을 끄거나 더하는 것은 설정의 줄이다. 켜진 줄의 adapter 이름을 모르거나 options 가 틀리면
시작할 때 오류가 난다. 키가 없는 자료원도 만든다 — 찾을 때 "키 없음"으로 알린다.
"""

from __future__ import annotations

from rra.domain.models.periodical_settings import PeriodicalSettings


def periodical_sources(settings, cfg: PeriodicalSettings, *, transport=None, resolver=None) -> list:
    from rra.adapters.sources import periodical as p
    from rra.adapters.sources._sandbox import SandboxLimits
    from rra.adapters.sources.periodical._attachments import AttachmentReader
    from rra.composition import allowed_domains, build_kipris_daily_counter

    common = {
        "allowed": allowed_domains(settings),
        "seconds": cfg.find.seconds_per_source,
        "transport": transport,
    }
    if resolver is not None:
        common["resolver"] = resolver

    # 받는 크기는 자료원의 max_file_mb 가 막는다. 여기의 상한은 압축을 푼 크기에도 걸린다 —
    # 보도자료 HWPX 는 5 MB 가 풀면 34 MB 였다
    reader = AttachmentReader(
        SandboxLimits(
            timeout_sec=30, mem_mb=768, max_input_mb=200, max_output_mb=4, max_text_chars=400_000
        )
    )
    adapters = {
        "molit": lambda s: p.MolitPressSource(s, reader=reader, **common),
        "korea_kr": lambda s: p.KoreaKrSource(s, reader=reader, **common),
        "federal_register": lambda s: p.FederalRegisterSource(s, **common),
        "mlit": lambda s: p.MlitSource(s, **common),
        "govuk": lambda s: p.GovUkSource(s, **common),
        "orr": lambda s: p.OrrSource(s, **common),
        "openalex": lambda s: p.OpenAlexPeriodSource(
            s, api_key=settings.openalex_api_key, **common
        ),
        "kipris": lambda s: p.KiprisPeriodSource(
            s,
            api_key=settings.kipris_key,
            counter=build_kipris_daily_counter(settings) if settings.kipris_key else None,
            **common,
        ),
    }
    out = []
    for spec in cfg.sources:
        if not spec.enabled:
            continue
        if spec.adapter not in adapters:
            raise ValueError(f"자료원 {spec.id}: 모르는 adapter {spec.adapter!r}")
        out.append(adapters[spec.adapter](spec))
    return out
