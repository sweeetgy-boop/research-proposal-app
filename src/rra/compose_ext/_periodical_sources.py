"""정기 보고서의 자료원 조립 (ADR 0147) — `config/periodicals.yaml sources` 의 줄마다 어댑터 하나.

    from rra.compose_ext._periodical_sources import periodical_sources
    sources = periodical_sources(parts.settings, cfg)      # 켜진 것만, 설정의 차례대로

자료원을 끄거나 더하는 것은 설정의 줄이다. 켜진 줄의 adapter 이름을 모르거나 options 가 틀리면
시작할 때 오류가 난다. 키가 없는 자료원도 만든다 — 찾을 때 "키 없음"으로 알린다.
"""

from __future__ import annotations

from rra.domain.models.periodical_settings import PeriodicalSettings


def study_sources(settings, cfg: PeriodicalSettings, sources, *, transport=None) -> list:
    """연구 칸의 자료원(`studies.sources` 의 차례). OpenAlex·KIPRIS 는 소식을 찾는 자료원의 것을
    써서 호출 간격과 하루 호출 수를 함께 센다. 키가 없으면 "키 없음" 으로 알린다."""
    from rra.adapters.sources.periodical import studies as s
    from rra.adapters.sources.periodical.kipris import KiprisPeriodSource
    from rra.adapters.sources.periodical.openalex import OpenAlexPeriodSource
    from rra.composition import MissingCredential, build_ntis_source, build_scienceon_source

    most = cfg.studies.per_source

    def own(kind):
        return next((x for x in sources.values() if isinstance(x, kind)), None)

    def openalex():
        api = own(OpenAlexPeriodSource)
        return api and s.OpenAlexStudies(api, most=most)

    def kipris():
        api = own(KiprisPeriodSource)
        return api and s.KiprisStudies(api, most=most)

    def scienceon():
        inner = build_scienceon_source(settings, transport=transport)
        inner.targets, inner.row_count = ["ARTI"], most  # 국내 논문만
        inner.per_query_limit = most
        return s.ScienceOnStudies(inner, most=most)

    def ntis():
        inner = build_ntis_source(settings, transport=transport)
        inner.display_count = inner.per_query_limit = most
        return s.NtisStudies(inner, most=most)

    made = {"openalex": openalex, "scienceon": scienceon, "ntis": ntis, "kipris": kipris}
    names = {"openalex": "OpenAlex", "scienceon": "ScienceON", "ntis": "NTIS", "kipris": "KIPRIS"}
    out = []
    for name in cfg.studies.sources:
        try:
            source = made[name]()
        except MissingCredential:
            source = s.NoKeyStudies(name, names[name])
        if source:
            out.append(source)
    return out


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
