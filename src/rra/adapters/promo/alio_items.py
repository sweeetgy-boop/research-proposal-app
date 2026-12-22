"""AlioItemsPort 구현 — 공시 목록(카탈로그 CSV)의 공개 여부 (ADR 0107).

앱에 이미 들어온 파일(`data/catalog/` 의 가장 최근 CSV)만 읽는다 — 새로 받지 않는다. CSV 파싱은
알리오 카탈로그 어댑터(샌드박스)가 하고, 여기서는 그 결과(행 + 공개 여부 글)를 맞출 상대
(`AlioItem`)로 바꾼다. 카탈로그 어댑터를 직접 import 하지 않는다(조립이 만드는 함수를 받는다 —
`catalog.entries()`·`catalog.disclosures()`·`catalog.made_ids()` 만 쓴다). 같은 번호의 줄이 여럿이면
첫 줄의 값만 쓰지 않는다 — 줄마다 값이 다르면 엇갈림, 앱이 만든 번호가 겹친 줄은 따로 된 항목
(`domain/rules/promo_disclosure.catalog_items`).

폴더의 CSV 가 바뀌지 않았으면(이름·크기·고친 시각) 다시 읽지 않는다 — 새 파일을 넣으면 API 를 다시
시작하지 않아도 다음 요청에서 읽힌다. 읽지 못하면(깨진 파일·샌드박스 오류) 빈 목록 + `failed` 참,
로그에는 오류 종류만.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from pathlib import Path
from typing import Any

from rra.domain.models.promo_disclosure import AlioItem
from rra.domain.rules.promo_disclosure import catalog_items

logger = logging.getLogger("rra.promo")


def folder_stamp(folder: Path) -> tuple[tuple[str, int, int], ...]:
    """폴더의 CSV 지문 — (이름, 크기, 고친 시각). 폴더가 없으면 빈 값."""
    try:
        files = [p for p in folder.iterdir() if p.suffix.lower() == ".csv" and p.is_file()]
    except OSError:
        return ()
    out = []
    for path in sorted(files):
        try:
            stat = path.stat()
        except OSError:
            continue
        out.append((path.name, stat.st_size, stat.st_mtime_ns))
    return tuple(out)


class CatalogAlioItems:
    def __init__(self, make_catalog: Callable[[], Any], catalog_dir: Path | str):
        self._make = make_catalog
        self.catalog_dir = Path(catalog_dir)
        self.failed = False
        self._stamp: tuple | None = None
        self._items: list[AlioItem] = []

    def __repr__(self) -> str:
        return "CatalogAlioItems()"

    async def items(self) -> list[AlioItem]:
        stamp = folder_stamp(self.catalog_dir)
        if stamp == self._stamp:
            return list(self._items)
        if not stamp:
            self._stamp, self._items, self.failed = stamp, [], False
            return []
        try:
            catalog = self._make()
            entries = await catalog.entries()
            statuses = await catalog.disclosures()
            made = await catalog.made_ids()
        except Exception as exc:  # noqa: BLE001 — 깨진 CSV·샌드박스 오류: 채우기는 0건으로 계속
            logger.warning("promo.alio_catalog_failed error=%s", type(exc).__name__)
            self._stamp, self._items, self.failed = stamp, [], True
            return []
        self._items = [
            item
            for e in entries
            for item in catalog_items(e, statuses.get(e.catalog_id, ()), made=e.catalog_id in made)
        ]
        self._stamp, self.failed = stamp, False
        logger.info("promo.alio_catalog rows=%d", len(self._items))
        return list(self._items)
