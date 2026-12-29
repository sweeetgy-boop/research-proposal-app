"""보고서 읽기의 설정 — `config/source_reader.yaml` (ADR 0135)."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from rra.domain.models.source_raw import StructureSettings


class SourceReaderSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: bool = True
    max_file_mb: float = Field(default=100, gt=0, le=200)  # 파일 하나
    max_unpacked_mb: float = Field(default=400, gt=0)  # 압축을 푼 전체 크기 (HWPX·DOCX)
    max_xml_mb: float = Field(default=60, gt=0)  # 글이 든 항목 하나를 푼 크기
    max_pages: int = Field(default=600, ge=1)  # PDF
    max_text_chars: int = Field(default=3_000_000, ge=1000)
    timeout_sec: float = Field(default=240, gt=0)
    memory_mb: int = Field(default=1536, ge=256)
    # 그림
    max_images: int = Field(default=300, ge=0)
    max_image_mb: float = Field(default=40, gt=0)  # 그림 하나를 푼 크기
    images_total_mb: float = Field(default=80, gt=0)  # 다시 담은 그림 전체
    image_max_side_px: int = Field(default=2400, ge=200)
    image_max_pixels: int = Field(default=60_000_000, ge=1_000_000)
    png_max_mb: float = Field(default=3, gt=0)  # 넘으면 JPEG 로 담는다
    jpeg_quality: int = Field(default=90, ge=50, le=100)
    # 동시 실행
    max_parallel: int = Field(default=2, ge=1)
    queue_wait_sec: float = Field(default=60, gt=0)
    structure: StructureSettings = Field(default_factory=StructureSettings)
