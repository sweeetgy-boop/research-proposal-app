"""작업 수준에 따른 이름표 나누기 (ADR 0146) — 배포 설정·조립·보내는 값. 호출하지 않는다."""

from __future__ import annotations

import json

import httpx
import pytest
import yaml
from pydantic import SecretStr

from rra.adapters.llm.errors import LLMAuthError, LLMError
from rra.adapters.llm.openai_compat import OpenAICompatLLM
from rra.composition import build_ask, build_figures, build_llm
from rra.config_loader import backup_tier, llm_config, read_config
from rra.settings import Settings
from tests.test_argon_first_config import with_llm_yaml

KEY = SecretStr("gemini-test-not-a-real-key")
LIGHT_STAGES = ("figure_spec", "slides", "promo", "refine")
MAIN_STAGES = ("review", "workspace", "editor", "final_report", "recommend", "brief", "vision")
FAST_STAGES = ("keywords", "judge", "diagnose", "final_report_compare")


def shipped(**kw) -> Settings:
    return Settings(_env_file=None, gemini_api_key=KEY, **kw)


def test_only_the_four_tasks_use_the_light_tier():
    s = shipped()
    stages = read_config("llm.yaml", s)["stages"]
    assert {k for k, v in stages.items() if (v or {}).get("tier") == "light"} == set(LIGHT_STAGES)
    for stage in LIGHT_STAGES:
        assert llm_config(s, stage)["tier"] == "light" and backup_tier(s, stage) == "main"
        main = llm_config(s, stage, backup=True)
        assert main["tier"] == "main" and main["model"] == llm_config(s, "review")["model"]
    for stage in MAIN_STAGES:
        assert llm_config(s, stage)["tier"] == "main" and backup_tier(s, stage) is None
    for stage in FAST_STAGES:
        assert llm_config(s, stage)["tier"] == "fast"
    assert llm_config(s, "compose", provider="gemini")["tier"] == "main"
    assert "feasibility" not in stages  # 타당성 검토서는 workspace(main) 그대로


def test_waiting_for_both_models_stays_inside_the_total_limit():
    s = shipped()
    total = read_config("llm.yaml", s)["wait_total_seconds"]
    for stage in LIGHT_STAGES:
        waits = [llm_config(s, stage, backup=b)["wait"] for b in (False, True)]
        assert sum(w["seconds"] * (1 + w["retries"]) for w in waits) <= total


def test_the_backup_really_waits_sixty_seconds_and_is_resent_once():
    s = shipped()
    ask = build_ask(s, "slides")
    fig = build_figures(s, images=object())
    for light, main in ((ask.argon, ask.backup), (fig.argon, fig.backup)):
        assert (light.stall_seconds, light.stall_retries, light.hand_over_on_429) == (30, 0, True)
        assert (main.stall_seconds, main.stall_retries, main.hand_over_on_429) == (60, 1, False)
    assert build_llm(s, stage="review").hand_over_on_429 is False


def test_assembly_gives_split_stages_a_backup_and_others_none():
    s = shipped()
    ask = build_ask(s, "slides")
    assert (ask.tier, ask.backup_tier) == ("light", "main")
    assert ask.argon.model == ask.argon_model != ask.backup_model == ask.backup.model
    for stage in ("feasibility", "plans", "editor", "final_report"):
        other = build_ask(s, stage)
        assert other.backup is None and other.tier == "main"
    fig = build_figures(s, images=object())
    assert (fig.tier, fig.backup_tier) == ("light", "main")
    assert fig.argon.model == ask.argon_model and fig.backup.model == ask.backup_model


def edited(tmp_path, change) -> Settings:
    data = read_config("llm.yaml", shipped())
    data = yaml.safe_load(yaml.safe_dump(data))
    change(data["stages"])
    return with_llm_yaml(tmp_path, yaml.safe_dump(data, allow_unicode=True), gemini_api_key=KEY)


def test_removing_the_tier_puts_the_task_back_on_main(tmp_path):
    def back(stages):
        for stage in LIGHT_STAGES:
            stages[stage].pop("tier")

    s = edited(tmp_path, back)
    ask = build_ask(s, "promo")
    assert ask.tier == "main" and ask.backup is None
    assert build_figures(s, images=object()).backup is None


def test_a_config_without_the_new_stages_works_as_before(tmp_path):
    def old(stages):
        for stage in LIGHT_STAGES:
            stages.pop(stage)

    s = edited(tmp_path, old)
    assert build_ask(s, "slides").tier == "main"
    assert build_figures(s, images=object()).argon.stage == "review"


def test_a_wrong_backup_tier_stops_the_start(tmp_path):
    s = edited(tmp_path, lambda st: st["slides"].update(backup_tier="mian"))
    with pytest.raises(KeyError, match="mian"):
        build_ask(s, "slides")


# ── 보내는 값 ─────────────────────────────────────────────
OK = {"choices": [{"message": {"content": "{}"}}]}


def client(handler, **kw) -> OpenAICompatLLM:
    return OpenAICompatLLM(
        "https://generativelanguage.googleapis.com/v1beta/openai/",
        "m",
        provider="gemini",
        api_key="k",
        allowed_hosts=["generativelanguage.googleapis.com"],
        transport=httpx.MockTransport(handler),
        max_tokens_cap=8192,
        **kw,
    )


async def test_thinking_room_and_cache_switch_are_sent():
    sent: list[dict] = []

    def handler(request):
        sent.append(json.loads(request.content))
        return httpx.Response(200, json=OK)

    async with client(handler, max_tokens_factor=4, cache_write=False) as llm:
        await llm.complete("p", max_tokens=1500)
        await llm.complete("p", max_tokens=4000)
    assert [p["max_tokens"] for p in sent] == [6000, 8192]
    assert sent[0]["extra_body"] == {"google": {"cache_control": {"mode": "off"}}}
    async with client(handler) as llm:
        await llm.complete("p", max_tokens=1500)
    assert sent[-1]["max_tokens"] == 1500 and "extra_body" not in sent[-1]


async def test_a_rejected_cache_switch_never_blocks_the_answer():
    sent: list[dict] = []

    def handler(request):
        sent.append(json.loads(request.content))
        if "extra_body" in sent[-1]:
            return httpx.Response(400, json={"error": {"message": "Unknown name cache_control"}})
        return httpx.Response(200, json=OK)

    async with client(handler, cache_write=False) as llm:
        assert await llm.complete("p") == "{}"
        assert await llm.complete("p") == "{}"
    assert ["extra_body" in p for p in sent] == [True, False, False]


def refusal(message, status="INVALID_ARGUMENT", reason=None):
    details = [{"reason": reason}] if reason else []
    error = {"code": 400, "message": message, "status": status, "details": details}
    return httpx.Response(400, json={"error": error})


async def test_an_unexplained_400_is_resent_once_without_the_cache_switch():
    sent: list[bool] = []

    def handler(request):
        sent.append("extra_body" in json.loads(request.content))
        return refusal("bad argument") if sent[-1] else httpx.Response(200, json=OK)

    async with client(handler, cache_write=False) as llm:
        assert await llm.complete("p") == "{}"
        assert await llm.complete("p") == "{}"  # 칸 탓으로 드러났으니 처음부터 뺀다
    assert sent == [True, False, False]


async def test_a_400_that_is_not_about_the_switch_keeps_its_first_error():
    sent: list[bool] = []

    def handler(request):
        sent.append("extra_body" in json.loads(request.content))
        return refusal("first" if sent[-1] else "second")

    async with client(handler, cache_write=False) as llm:
        with pytest.raises(LLMError, match="first"):
            await llm.complete("p")
        assert sent == [True, False] and llm.cache_write is False


@pytest.mark.parametrize(
    ("reply", "error"),
    [
        (refusal("API key not valid", reason="API_KEY_INVALID"), LLMAuthError),
        (refusal("quota exceeded"), LLMError),
        (refusal("no", status="RESOURCE_EXHAUSTED"), LLMError),
        (refusal("billing", status="FAILED_PRECONDITION"), LLMError),
    ],
)
async def test_a_400_with_a_known_cause_is_not_resent(reply, error):
    sent: list[int] = []

    def handler(request):
        sent.append(1)
        return reply

    async with client(handler, cache_write=False) as llm:
        with pytest.raises(error):
            await llm.complete("p")
    assert len(sent) == 1


def test_cache_writes_are_off_only_where_measured_to_lose():
    s = shipped()
    stages = read_config("llm.yaml", s)["stages"]
    off = {k for k, v in stages.items() if (v or {}).get("cache_write") is False}
    assert off == {"compose", "review", "workspace", "final_report", "figure_spec"}
    assert llm_config(s, "compose")["cache_write"] is True  # 로컬에는 모르는 칸을 보내지 않는다
    assert llm_config(s, "compose", provider="gemini")["cache_write"] is False
