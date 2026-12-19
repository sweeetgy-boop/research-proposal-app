"""D. 비밀 관리 — 유일한 환경 로딩 지점.

- SecretStr 로 키 보관 (repr/log 미출력)
- .env 권한 600 아니면 기동 거부
"""

from __future__ import annotations

import os
import stat
from pathlib import Path

from pydantic import AliasChoices, Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="RRA_", env_file=".env", extra="ignore")

    # 모든 실행 데이터(DB·스냅샷·캐시·inbox)의 뿌리. 비우면 config_loader.resolve_data_dir 가
    # 원 저장소(git common dir 의 부모)/data 를 쓴다 — 레인 worktree 안에 데이터를 남기지 않는다.
    data_dir: Path | None = None
    db_path: Path = Path("data/rra.sqlite")  # 상대 경로는 data_dir 기준으로 다시 맞춘다
    runs_dir: Path = Path("runs")
    config_dir: Path = Path("config")

    llm_provider: str = "mlx"
    llm_profile: str | None = (
        None  # llm.yaml model_profiles 키. 있으면 provider 표의 model_profile 을 덮는다
    )
    llm_base_url: str = "http://127.0.0.1:8080/v1"
    llm_api_key: SecretStr = Field(default=SecretStr("none"))
    gemini_api_key: SecretStr | None = None  # provider=gemini (검토 단계). 없으면 검토 건너뜀

    # ScienceON: client_id + 32자 인증키 + ScienceON 에 등록한 MAC 주소 → 토큰 발급.
    # MAC 은 기기마다 다르다(개발 MacBook·배포 Mac mini 각각 등록, .env 도 기기별로).
    scienceon_client_id: SecretStr | None = None
    scienceon_key: SecretStr | None = None
    scienceon_mac: SecretStr | None = None
    kipris_key: SecretStr | None = None
    openalex_mailto: str | None = (
        None  # OpenAlex polite pool 연락 이메일 (요청 URL 에 실린다, 비밀 아님)
    )
    openalex_api_key: SecretStr | None = None  # 선택 — 없어도 page 페이징으로 수집된다
    ntis_key: SecretStr | None = None  # NTIS rndopen apprvKey (과제검색 활용신청)
    # NTIS 활용신청에 등록한 서버 공인 IP(쉼표·공백으로 여러 개). 저장소가 공개라 sources.yaml 에
    # 적지 않고 여기(.env)에서만 읽는다(ADR 0067). 비면 목록 대조를 하지 않는다.
    ntis_registered_ips: str = ""
    # 공공데이터포털 일반 인증키(서비스별 활용신청, 같은 키) — 나라장터 입찰공고 API (g2b, P2-6).
    # 파일데이터는
    # 키
    # 불필요
    data_go_kr_key: SecretStr | None = None
    api_token: SecretStr | None = None
    # REST API 바인딩 (G). 기본 루프백. 외부 공개는 HTTPS 역프록시(Tailscale·Cloudflare) 뒤에서만.
    api_host: str = "127.0.0.1"
    api_port: int = 8000

    deploy_mode: str = "local"
    # e2e·스키마 추출용 가짜 모드 (RRA_FAKE_LLM=1): 가짜 LLM(작성·검토)·메모리 저장소. 운영 금지
    fake_llm: bool = False
    static_dir: Path = Path("web/dist")  # 프론트엔드 빌드 산출물. 없으면 "/" 는 404

    # 알림 메일 (ADR 0093) — `.env` 에 `RRA_` 접두어 없이 적는다(SMTP_HOST …). 여섯 항목 가운데 SMTP
    # 다섯이 다 있어야 메일을 보낸다. 없으면 메일은 건너뛰고 앱 안 알림만 — 관리자 화면에 빠진
    # 항목의 **이름**만 보인다. 여섯 값 모두 SecretStr 로 둔다(서버 이름·포트·계정·주소 — 로그·repr
    # 에 찍히지 않게). 암호화 필수(465 = TLS, 그 밖은 STARTTLS).
    smtp_host: SecretStr | None = Field(
        default=None, validation_alias=AliasChoices("SMTP_HOST", "RRA_SMTP_HOST")
    )
    # 포트는 글자로 받는다 — 숫자가 아닌 값(오타)이 앱을 멈추지 않고 "꼴이 틀린 항목"으로 보이게
    smtp_port: SecretStr | None = Field(
        default=None, validation_alias=AliasChoices("SMTP_PORT", "RRA_SMTP_PORT")
    )
    smtp_user: SecretStr | None = Field(
        default=None, validation_alias=AliasChoices("SMTP_USER", "RRA_SMTP_USER")
    )
    smtp_password: SecretStr | None = Field(
        default=None, validation_alias=AliasChoices("SMTP_PASSWORD", "RRA_SMTP_PASSWORD")
    )
    smtp_from: SecretStr | None = Field(
        default=None, validation_alias=AliasChoices("SMTP_FROM", "RRA_SMTP_FROM")
    )
    # 관리자 알림(오류·건의)을 받을 주소 하나. 없으면 관리자 알림은 관리자 화면의 알림함에만 남는다
    feedback_email_to: SecretStr | None = Field(
        default=None, validation_alias=AliasChoices("FEEDBACK_EMAIL_TO", "RRA_FEEDBACK_EMAIL_TO")
    )

    @field_validator("data_dir", mode="before")
    @classmethod
    def _blank_data_dir_is_unset(cls, value: object) -> object:
        """`RRA_DATA_DIR=`(빈 값·공백)은 "없음"이다. 그대로 두면 빈 문자열이 Path('.') 가 되어
        데이터 폴더가 cwd(저장소 뿌리)로 풀리고 DB·계정·캐시가 `data/` 밖에 생긴다
        (2026-11-18 Mac mini 재설치 때 `.env.example` 을 그대로 복사해 생긴 일)."""
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @field_validator(
        "smtp_host",
        "smtp_port",
        "smtp_user",
        "smtp_password",
        "smtp_from",
        "feedback_email_to",
        mode="before",
    )
    @classmethod
    def _blank_mail_setting_is_unset(cls, value: object) -> object:
        """`SMTP_PORT=` 처럼 이름만 있고 값이 빈 줄(`.env.example` 그대로)은 "없음"이다 — 빈 값
        때문에 앱이 뜨지 않으면 안 된다. 앞뒤 빈칸은 뗀다."""
        if isinstance(value, str):
            value = value.strip()
            return value or None
        return value


def _check_env_permissions(path: Path = Path(".env")) -> None:
    if not path.exists() or os.name == "nt":
        return
    mode = stat.S_IMODE(path.stat().st_mode)
    if mode & 0o077:
        raise SystemExit(f".env 권한이 {oct(mode)} 입니다. chmod 600 .env 후 다시 실행하세요.")


def load_settings() -> Settings:
    _check_env_permissions()
    return Settings()
