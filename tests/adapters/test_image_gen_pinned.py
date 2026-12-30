"""정기 보고서의 표지 때문에 제안서 그림이 달라지지 않는다 — 보내는 요청·캐시 열쇠·상한을 고정한다.
값은 표지 기능을 넣기 전의 코드로 셈했다. 이 시험을 고쳐야 한다면 제안서 그림이 바뀌는 것이다."""

import base64
import hashlib
import json

import httpx
import yaml

from rra.adapters.llm.image_gen import GeminiImageGenerator

BASE = "https://generativelanguage.googleapis.com/v1beta/openai/"
PROMPT = "글자 목록:\n- 현황"
PNG = b"\x89PNG\r\n\x1a\nfake"


def answer(*pictures: bytes, usage=None, thought: bytes | None = None):
    parts = [
        {"inlineData": {"mimeType": "image/png", "data": base64.b64encode(p).decode()}}
        for p in pictures
    ]
    if thought is not None:
        data = base64.b64encode(thought).decode()
        parts.insert(0, {"thought": True, "inlineData": {"mimeType": "image/png", "data": data}})
    return {"candidates": [{"content": {"parts": parts}}], "usageMetadata": usage or {}}


class Budget:
    def __init__(self):
        self.spent = 0

    def try_spend(self) -> bool:
        self.spent += 1
        return True


def make(seen, body=None, **kw):
    def handle(request):
        seen.append(request)
        return httpx.Response(200, json=body or answer(b"x"))

    return GeminiImageGenerator(
        base_url=BASE,
        api_key="k",
        model="image-model-x",
        allowed_hosts=["generativelanguage.googleapis.com"],
        transport=httpx.MockTransport(handle),
        **kw,
    )


async def test_the_proposal_request_is_the_same_to_the_byte():
    seen = []
    images = make(seen)
    await images.generate(PROMPT, PNG, aspect="21:9", size="2K")
    assert (
        hashlib.sha256(seen[0].content).hexdigest()
        == "ebc942145d84655be4842d965a3aad474d6aba249d4ec700ebe2d54aab17a7b3"
    )
    assert seen[0].url.path == "/v1beta/models/image-model-x:generateContent"
    assert seen[0].headers["x-goog-api-key"] == "k"
    assert images._cache_key(PROMPT, PNG, "21:9", "2K") == "e0ecc0f96d1774e4b0eca3f0f052c194"


async def test_the_proposal_still_uses_its_cache_and_counts_one_call(tmp_path):
    seen, budget = [], Budget()
    images = make(seen, cache_dir=tmp_path, budget=budget)
    first = await images.generate(PROMPT, PNG, aspect="21:9", size="2K")
    assert await images.generate(PROMPT, PNG, aspect="21:9", size="2K") == first
    assert len(seen) == budget.spent == 1


def test_the_proposal_model_is_unchanged():
    with open("config/llm.yaml", encoding="utf-8") as f:
        gemini = yaml.safe_load(f)["providers"]["gemini"]
    assert gemini["image_model"] == "gemini-3-pro-image"
    assert gemini["periodical_image"]["model"] == "gemini-nano-banana-3"


async def test_a_cover_sends_every_reference_and_returns_the_usage(tmp_path):
    seen, budget = [], Budget()
    body = answer(b"final", usage={"promptTokenCount": 7}, thought=b"draft")
    images = make(seen, body, cache_dir=tmp_path, budget=budget)
    refs = [(b"one", "image/jpeg"), (b"two", "image/jpeg")]
    for _ in range(2):  # 같은 지시문이라도 매번 새로 그린다
        got, usage = await images.paint("cover", refs, aspect="2:3", size="2K")
    assert got.data == b"final" and usage == {"promptTokenCount": 7}  # 생각하던 그림이 아니다
    assert len(seen) == budget.spent == 2 and not list(tmp_path.iterdir())
    sent = json.loads(seen[0].content)
    parts = sent["contents"][0]["parts"]
    assert parts[0] == {"text": "cover"}
    assert [base64.b64decode(p["inline_data"]["data"]) for p in parts[1:]] == [b"one", b"two"]
    assert sent["generationConfig"]["imageConfig"] == {"aspectRatio": "2:3", "imageSize": "2K"}
