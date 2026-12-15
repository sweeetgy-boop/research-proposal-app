"""현황 사진 올리기의 순수 규칙 (ADR 0086, 계약 docs/contracts/site-photos.md 4절).

- 형식은 파일 이름·확장자·Content-Type 이 아니라 **내용 앞머리**(매직 바이트)로 본다 —
  JPG·PNG·HEIC 만. 앞머리만 읽는다(디코딩은 격리 자식 프로세스의 몫, 보안 B).
- 저장 크기: 긴 변을 설정값(2,000px)까지 줄인다. 작은 사진은 키우지 않는다.
- 올리기 제한: 사용자별 짧은 시간 창·하루 상한, 보관함 장수, 디스크 여유 하한.
- 보관함(① 에서 올리고 아직 제안서에 들어가지 않은 사진)은 올린 뒤 `staging_hours` 가 지나면 지운다.
- 거절 사유는 코드 + 화면 문구 한 쌍으로 여기 한 곳에 둔다(문구에 내부 코드·설정 이름 없음).
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from datetime import datetime, timedelta
from typing import Literal

from pydantic import BaseModel, Field

from rra.domain.rules.photos import DEFAULT_SECTION, PHOTO_SECTIONS

SourceFormat = Literal["jpeg", "png", "heic"]
StoredFormat = Literal["jpeg", "png"]
MIME: dict[str, str] = {"jpeg": "image/jpeg", "png": "image/png"}
EXTENSION: dict[str, str] = {"jpeg": "jpg", "png": "png"}
SNIFF_BYTES = 64  # 형식 판별에 읽는 앞머리 길이

PRIVACY_NOTICE = "얼굴·차량번호·개인정보가 보이는 사진은 올리지 마세요."


class PhotoHwpxSettings(BaseModel):
    """config/photos.yaml `hwpx` — HWPX 에 묶음을 넣을 때의 값 (계약 8절)."""

    max_height_share: float = Field(default=0.85, gt=0, le=1)  # 묶음 높이 상한 (쪽 본문 높이 대비)
    min_scale: float = Field(default=0.7, gt=0, le=1)  # 쪽에 맞춰 줄일 때의 최소 배율
    dpi: int = Field(default=200, ge=72, le=600)  # 칸에 넣는 파생 그림의 해상도
    label_pt: float = Field(default=9.0, ge=6, le=14)  # 이름표 글자 크기


class PhotoSettings(BaseModel):
    """config/photos.yaml — 올리기·저장·정리 값. 파일이 없으면 이 기본값."""

    enabled: bool = True
    formats: tuple[SourceFormat, ...] = ("jpeg", "png", "heic")
    max_upload_mb: float = Field(default=10.0, gt=0, le=50)  # 한 장 올리기 상한
    max_side_px: int = Field(default=2000, ge=200, le=8000)  # 저장본의 긴 변
    max_pixels: int = Field(default=60_000_000, ge=1_000_000)  # 디코딩 전 픽셀 수 상한
    jpeg_quality: int = Field(default=88, ge=60, le=95)
    png_max_kb: int = Field(default=3072, ge=256)  # PNG 저장본이 이보다 크면 JPG 로 저장
    staging_hours: int = Field(default=72, ge=1, le=24 * 30)  # 보관함 자동 정리 기간
    staging_max_files: int = Field(default=40, ge=8)  # 사용자별 보관함 장수 상한
    run_max_files: int = Field(default=40, ge=8)  # 제안서 하나가 갖는 사진 파일 수 상한
    uploads_per_window: int = Field(default=30, ge=1)  # 사용자별 window_minutes 동안 올리기 횟수
    window_minutes: int = Field(default=10, ge=1)
    uploads_per_day: int = Field(default=200, ge=1)  # 사용자별 하루 올리기 횟수
    min_free_gb: float = Field(default=5.0, ge=0)  # 데이터 폴더 디스크 여유 하한
    sections: tuple[str, ...] = PHOTO_SECTIONS  # 사진을 넣을 수 있는 항목
    default_section: str = DEFAULT_SECTION  # 넣을 항목을 비웠을 때
    decode_timeout_sec: float = Field(default=20.0, gt=0)  # 격리 자식 한 장 처리 제한
    decode_mem_mb: int = Field(default=1024, ge=256)
    # 저장 위치(`store_dir`)는 여기 없다 — config_loader 의 위치 표가 데이터 폴더 기준 절대 경로로
    # 만들어 조립에 준다 (도메인은 경로를 모른다)
    hwpx: PhotoHwpxSettings = Field(default_factory=PhotoHwpxSettings)

    @property
    def max_upload_bytes(self) -> int:
        return int(self.max_upload_mb * 1024 * 1024)


# ── 형식 판별 ─────────────────────────────────────────────
_JPEG = b"\xff\xd8\xff"
_PNG = b"\x89PNG\r\n\x1a\n"
# ISO BMFF(ftyp) 의 HEIC 계열 브랜드. AVIF·동영상(mp4·mov)·그 밖의 브랜드는 받지 않는다
_HEIC_BRANDS = frozenset({b"heic", b"heix", b"heim", b"heis"})
_HEIF_GENERIC = frozenset({b"mif1", b"msf1"})


def sniff(head: bytes) -> SourceFormat | None:
    """파일 앞머리 → 형식. JPG·PNG·HEIC 가 아니면 None (이름이 .jpg 여도 내용이 다르면 None)."""
    if head.startswith(_JPEG):
        return "jpeg"
    if head.startswith(_PNG):
        return "png"
    if len(head) >= 12 and head[4:8] == b"ftyp":
        size = int.from_bytes(head[:4], "big")
        end = min(len(head), size if size >= 16 else len(head))
        major = head[8:12]
        compatible = {head[i : i + 4] for i in range(16, end - 3, 4)}
        if major in _HEIC_BRANDS:
            return "heic"
        if major in _HEIF_GENERIC and compatible & _HEIC_BRANDS:
            return "heic"
    return None


def stored_size(width: int, height: int, max_side: int) -> tuple[int, int]:
    """저장본 크기 — 긴 변을 max_side 까지 줄인다(비율 유지). 작은 사진은 그대로."""
    if width <= 0 or height <= 0:
        raise ValueError("사진 크기를 알 수 없습니다.")
    longest = max(width, height)
    if longest <= max_side:
        return width, height
    scale = max_side / longest
    return max(1, round(width * scale)), max(1, round(height * scale))


# ── 거절 사유 ─────────────────────────────────────────────
class PhotoProblem(BaseModel):
    """올리기·편집 거절 — REST problem+json 의 status·code·detail 이 된다."""

    code: str
    status: int
    detail: str


_PROBLEMS: dict[str, tuple[int, str]] = {
    "photo_type": (415, "JPG·PNG·HEIC 사진만 올릴 수 있습니다."),
    "photo_too_large": (413, "사진 한 장은 {max_mb}MB 까지 올릴 수 있습니다."),
    "photo_unreadable": (422, "사진을 읽을 수 없습니다. 다른 사진으로 다시 올려 주세요."),
    "photo_heic_unavailable": (
        415,
        "지금은 HEIC 사진을 읽을 수 없습니다. JPG 로 바꿔 올려 주세요.",
    ),
    "photo_rate": (429, "사진을 너무 자주 올렸습니다. 잠시 뒤 다시 올려 주세요."),
    "photo_disk": (
        507,
        "서버 저장 공간이 부족해 지금은 사진을 올릴 수 없습니다. 관리자에게 알려 주세요.",
    ),
    "photo_staging_full": (
        409,
        "올려 둔 사진이 너무 많습니다. 쓰지 않는 사진을 지운 뒤 다시 올려 주세요.",
    ),
    "photo_run_full": (
        409,
        "이 제안서에 올린 사진이 너무 많습니다. 새 사진은 더 넣을 수 없습니다.",
    ),
    "photo_missing": (
        422,
        "올린 지 오래되어 지워진 사진이 있습니다. 그 사진을 다시 올려 주세요.",
    ),
    "photo_caption": (422, "사진 설명을 적어 주세요 (사진 {numbers})."),
    "photo_unsaved_edits": (
        409,
        "저장하지 않은 편집이 있습니다. 먼저 저장하거나 버린 뒤 사진을 바꿔 주세요.",
    ),
    "photos_off": (409, "현황 사진 기능이 꺼져 있습니다."),
}
PROBLEM_CODES: tuple[str, ...] = tuple(_PROBLEMS)


def problem(code: str, **values: object) -> PhotoProblem:
    status, text = _PROBLEMS[code]
    return PhotoProblem(code=code, status=status, detail=text.format(**values))


def caption_problem(numbers: Sequence[int]) -> PhotoProblem:
    return problem("photo_caption", numbers=", ".join(str(n) for n in numbers))


# ── 올리기 제한 ───────────────────────────────────────────
def upload_refusal(
    settings: PhotoSettings,
    *,
    size: int,
    recent: Iterable[datetime],
    now: datetime,
    staged: int,
    free_bytes: int | None,
) -> PhotoProblem | None:
    """이 올리기를 받을 수 없는 사유(없으면 None). 값싼 검사부터 — 파일을 디코딩하기 전에 부른다.

    recent: 이 사용자가 오늘 올린 시각들(성공·실패 모두 센다). staged: 보관함에 있는 장수.
    free_bytes: 데이터 폴더가 있는 디스크의 여유(모르면 None — 막지 않는다)."""
    if not settings.enabled:
        return problem("photos_off")
    if size > settings.max_upload_bytes:
        return problem("photo_too_large", max_mb=f"{settings.max_upload_mb:g}")
    stamps = list(recent)
    window = now - timedelta(minutes=settings.window_minutes)
    if sum(1 for t in stamps if t > window) >= settings.uploads_per_window:
        return problem("photo_rate")
    if sum(1 for t in stamps if t.date() == now.date()) >= settings.uploads_per_day:
        return problem("photo_rate")
    if free_bytes is not None and free_bytes < settings.min_free_gb * 1024**3:
        return problem("photo_disk")
    if staged >= settings.staging_max_files:
        return problem("photo_staging_full")
    return None


def staging_expired(uploaded_at: datetime, now: datetime, settings: PhotoSettings) -> bool:
    """보관함 사진을 지울 때가 됐는가 — 올린 뒤 staging_hours 가 지났다."""
    return now - uploaded_at >= timedelta(hours=settings.staging_hours)


def staging_expires_at(uploaded_at: datetime, settings: PhotoSettings) -> datetime:
    return uploaded_at + timedelta(hours=settings.staging_hours)
