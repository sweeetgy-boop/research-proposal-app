"""누가 썼는지 기록 (ADR 0146) — `meta.ai_model`."""

from rra.domain.rules.ai_record import with_ai_record

OLD = {"tier": "light", "model": "m-old", "backup": False}
NEW = {"tier": "main", "model": "m-new", "backup": True}


def test_the_old_record_goes_when_no_model_wrote_the_new_text():
    meta = {"needs": ["x"], "ai_model": OLD}
    assert with_ai_record(meta, None) == {"needs": ["x"]}
    assert meta["ai_model"] == OLD  # 받은 것은 고치지 않는다
    assert with_ai_record(None, None) == {}


def test_only_the_last_writer_is_kept_with_known_fields():
    assert with_ai_record({"ai_model": OLD}, {**NEW, "prompt": "글"}) == {"ai_model": NEW}
