"""표지 그림 — 자르기·다시 인코딩·비용·실패의 말. 네트워크 없음."""

import base64
import io

import httpx
import pytest
from PIL import Image, PngImagePlugin

from rra.adapters.llm import cover_painter as painting
from rra.adapters.llm.cover_image import a4_jpeg
from rra.adapters.llm.image_gen import GeminiImageGenerator
from rra.application.ports.periodical_cover import CoverBrief, CoverPainterPort, PainterFailed
from rra.domain.models.llm_price import PeriodicalImageSettings
from rra.domain.models.vision import OcrLine, OcrResult

CFG = PeriodicalImageSettings(
    model="m", price={"input": 1.5, "image": 30, "text": 7.5, "estimate_usd": 0.07}
)
BRIEF = CoverBrief(title="밤의 점검", subtitle="", reason="", summaries=[], palette=None, variant=1)
USAGE = {"promptTokenCount": 2000, "candidatesTokenCount": 1680}


def picture(size=(1664, 2496), kind="PNG") -> bytes:
    out = io.BytesIO()
    info = PngImagePlugin.PngInfo()
    info.add_text("prompt", "SECRET-NOTE")
    extra = {"pnginfo": info} if kind == "PNG" else {"comment": b"SECRET-NOTE"}
    Image.new("RGB", size, "#0C1B33").save(out, kind, **extra)
    return out.getvalue()


class Ocr:
    engine = "fake"

    def __init__(self, *lines, error=None):
        self.lines, self.error = lines, error

    async def recognize(self, image, *, mime=None):
        if self.error:
            raise self.error
        return OcrResult(lines=[OcrLine(text=t, confidence=c) for t, c in self.lines])


class NoBudget:
    def try_spend(self):
        return False


def painter(data=None, *, usage=USAGE, status=200, ocr=None, budget=None):
    data = picture() if data is None else data
    part = {"inlineData": {"mimeType": "image/png", "data": base64.b64encode(data).decode()}}
    body = {"candidates": [{"content": {"parts": [part]}}], "usageMetadata": usage}
    images = GeminiImageGenerator(
        base_url="https://generativelanguage.googleapis.com/v1beta/openai/",
        api_key="k",
        model="m",
        allowed_hosts=["generativelanguage.googleapis.com"],
        transport=httpx.MockTransport(lambda r: httpx.Response(status, json=body)),
        backoff_sec=0.0,
        attempts=1,
        budget=budget,
    )
    return painting.GeminiCoverPainter(
        images, template="{story} {accent}", style=[b"style"], cfg=CFG, ocr=ocr
    )


@pytest.mark.parametrize("size", [(1664, 2496), (1752, 2336), (1000, 1000)])
@pytest.mark.parametrize("kind", ["PNG", "JPEG"])
def test_cut_to_a4_without_metadata(size, kind):
    data, width, height = a4_jpeg(picture(size, kind))
    assert b"SECRET-NOTE" not in data
    with Image.open(io.BytesIO(data)) as got:
        assert got.format == "JPEG" and got.size == (width, height)
        assert "comment" not in got.info and not got.getexif()
    assert abs(width / height - 210 / 297) < 0.001
    assert width == size[0] or height == size[1]


@pytest.mark.parametrize("bad", [b"", b"not a picture", picture((100, 150)), picture()[:200]])
def test_unusable_pictures(bad):
    with pytest.raises(ValueError):
        a4_jpeg(bad)


async def test_paints_and_prices():
    made = painter()
    assert isinstance(made, CoverPainterPort) and made.usd_each == CFG.price.estimate_usd
    got = await made.paint(BRIEF)
    assert got.cost_usd == pytest.approx((2000 * 1.5 + 1680 * 30) / 1e6)
    assert got.notices == () and got.data[:2] == b"\xff\xd8"


async def test_missing_usage_is_marked():
    got = await painter(usage={}).paint(BRIEF)
    assert got.cost_usd == 0.07 and got.notices == (painting.ESTIMATED,)


@pytest.mark.parametrize(
    ("ocr", "told"),
    [
        (Ocr(("RAIL 01", 0.9)), True),
        (Ocr(("RAIL", 0.2), ("-", 0.9)), False),
        (Ocr(error=RuntimeError("x")), False),
    ],
)
async def test_letters_are_told_not_refused(ocr, told):
    got = await painter(ocr=ocr).paint(BRIEF)
    assert (painting.HAS_TEXT in got.notices) is told


@pytest.mark.parametrize(
    ("kw", "text"),
    [
        ({"budget": NoBudget()}, painting.NO_BUDGET),
        ({"status": 403}, painting.NOT_CONNECTED),
        ({"status": 400}, painting.FAILED),
        ({"data": b"broken"}, painting.UNUSABLE),
    ],
)
async def test_failures(kw, text):
    with pytest.raises(PainterFailed) as e:
        await painter(**kw).paint(BRIEF)
    assert str(e.value) == text


async def cost_of_failure(made) -> float:
    with pytest.raises(PainterFailed) as e:
        await made.paint(BRIEF)
    return e.value.cost_usd


async def test_a_picture_thrown_away_is_still_paid():
    real = (2000 * 1.5 + 1680 * 30) / 1e6
    small = picture((100, 150))
    assert await cost_of_failure(painter(small)) == pytest.approx(real)
    assert await cost_of_failure(painter(small, usage={})) == 0.07
    assert await cost_of_failure(painter(b"")) == pytest.approx(real)  # 그림이 빈 답
    assert await cost_of_failure(painter(status=400)) == 0
    assert await cost_of_failure(painter(budget=NoBudget())) == 0


@pytest.mark.parametrize(
    ("error", "paid"), [(httpx.ReadError, 0.07), (httpx.ReadTimeout, 0.07), (httpx.ConnectError, 0)]
)
async def test_a_picture_cut_while_reading_is_estimated(error, paid):
    made = painter()
    sent = made._images._client

    def cut(request):
        raise error("cut", request=request)

    made._images._client = httpx.AsyncClient(transport=httpx.MockTransport(cut))
    assert await cost_of_failure(made) == paid
    bad = httpx.MockTransport(lambda r: httpx.Response(200, text="<html>"))
    made._images._client = httpx.AsyncClient(transport=bad)
    assert await cost_of_failure(made) == 0.07
    await sent.aclose()


async def test_the_cut_try_is_added_to_the_picture_that_came():
    made = painter()
    good, tries = made._images._client._transport, []

    def once(request):
        tries.append(1)
        if len(tries) == 1:
            raise httpx.ReadError("cut", request=request)
        return good.handler(request)

    made._images.attempts = 2
    made._images._client = httpx.AsyncClient(transport=httpx.MockTransport(once))
    got = await made.paint(BRIEF)
    assert got.cost_usd == pytest.approx(0.07 + (2000 * 1.5 + 1680 * 30) / 1e6)
    assert painting.ESTIMATED in got.notices
