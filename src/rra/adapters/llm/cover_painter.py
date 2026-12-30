"""CoverPainterPort 구현 — 정기 보고서의 표지 그림 한 장 (ADR 0147).

밖으로 나가는 것은 표지 주제와 바탕 소식의 우리말 요약, 화풍 기준 그림뿐이다. 로그에는 갈래만
남긴다.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Mapping, Sequence
from typing import Any

from rra.adapters.llm.cover_image import a4_jpeg
from rra.adapters.llm.errors import LLMAuthError, LLMError, LLMQuotaExceeded
from rra.adapters.llm.image_gen import GeminiImageGenerator
from rra.application.ports.figures import ImageBudgetExhausted
from rra.application.ports.periodical_cover import CoverBrief, PaintedCover, PainterFailed
from rra.application.ports.vision import OcrPort
from rra.domain.models.llm_price import PeriodicalImageSettings
from rra.domain.rules.llm_price import image_cost
from rra.domain.rules.periodical_cover_prompt import cover_prompt

logger = logging.getLogger("rra.llm.cover")

FAILED = "표지 그림을 받지 못했습니다. 다시 그리거나 기본 표지를 골라 주십시오."
NO_BUDGET = "오늘 그릴 수 있는 표지 그림을 모두 그렸습니다. 기본 표지를 골라 주십시오."
NOT_CONNECTED = "그림 AI 에 연결되지 않습니다. 관리자에게 알려 주십시오."
UNUSABLE = "받은 그림을 표지로 쓸 수 없습니다. 다시 그려 주십시오."
HAS_TEXT = "그림에 글자가 보입니다. 확인해 주십시오."
ESTIMATED = "이 그림의 비용은 어림한 값입니다."


class GeminiCoverPainter:
    def __init__(
        self,
        images: GeminiImageGenerator,
        *,
        template: str,
        style: Sequence[bytes],
        cfg: PeriodicalImageSettings,
        ocr: OcrPort | None = None,
    ):
        self._images, self._template, self._cfg, self._ocr = images, template, cfg, ocr
        self._style = [(data, "image/jpeg") for data in style]
        self.usd_each = cfg.price.estimate_usd

    async def paint(self, brief: CoverBrief) -> PaintedCover:
        prompt = cover_prompt(
            self._template,
            title=brief.title,
            subtitle=brief.subtitle,
            reason=brief.reason,
            summaries=brief.summaries,
            palette=brief.palette,
            variant=brief.variant,
            scene=brief.scene,
        )
        paid = 0.0  # 그림을 받지 못한 요청의 비용

        def lost(usage: Mapping[str, Any]) -> None:
            nonlocal paid
            paid += image_cost(self._cfg.price, usage).usd

        try:
            got, usage = await self._images.paint(
                prompt, self._style, aspect=self._cfg.aspect, size=self._cfg.size, lost=lost
            )
        except ImageBudgetExhausted:
            raise PainterFailed(NO_BUDGET, paid) from None
        except (LLMAuthError, LLMQuotaExceeded):
            raise PainterFailed(NOT_CONNECTED, paid) from None
        except LLMError as exc:
            logger.warning("periodical.cover_failed code=%s", exc.code or "-")
            raise PainterFailed(FAILED, paid) from None
        cost = image_cost(self._cfg.price, usage)
        try:
            data, width, height = await asyncio.to_thread(a4_jpeg, got.data)
        except ValueError:
            logger.warning("periodical.cover_unusable")
            raise PainterFailed(UNUSABLE, paid + cost.usd) from None
        notices = [HAS_TEXT] if await self._has_text(data) else []
        if cost.estimated or paid:
            notices.append(ESTIMATED)
        return PaintedCover(
            data=data,
            width=width,
            height=height,
            cost_usd=cost.usd + paid,
            notices=tuple(notices),
        )

    async def _has_text(self, data: bytes) -> bool:
        if self._ocr is None:
            return False
        try:
            found = await self._ocr.recognize(data, mime="image/jpeg")
        except Exception as exc:  # 글자를 살피지 못했다고 그린 그림을 버리지 않는다
            logger.warning("periodical.cover_ocr_failed err=%s", type(exc).__name__)
            return False
        return any(
            line.confidence >= 0.5 and sum(map(str.isalnum, line.text)) >= 2 for line in found.lines
        )
