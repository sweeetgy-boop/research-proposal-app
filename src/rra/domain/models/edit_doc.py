"""보면서 고치는 편집 화면의 중립 문서 (ADR 0132, 계약 docs/contracts/editor.md).

화면(편집기)과 서버가 주고받는 꼴이다. 저장의 진실은 지금 있는 것(제안서 문장, 작업 문서 content)
하나뿐이고 이 모델은 그 사이의 번역이다 — 편집기 고유의 JSON·HTML 은 여기 오지 않는다.

- `EditDoc.cells` 의 칸 하나 = 서식의 항목 하나. 칸 안에 `blocks`.
- 블록: 문단·제목·목록·표·선택·그림(보기만). 글은 `EditRun`(글자 + 굵게).
- `EditMemo` 는 서버에만 있는 자동 저장 기록(번호 `rev`)이다 — 응답으로 나가지 않는다.
- 이름 앞의 `Edit` 은 REST 스키마 이름이 다른 모델과 겹치지 않게 하려는 것이다.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

# 요청 크기의 방어선. 저장된 글은 이 안에 늘 들어와야 한다(넘으면 문서가 열리지 않는다) — 사람이
# 지킬 칸별 상한은 config/editor.yaml, 몸통 전체는 max_body_bytes.
MAX_TEXT = 1_000_000  # 글 조각 하나
MAX_SENT_BLOCKS = 5000  # 칸 하나의 블록·문단 하나의 조각
MAX_BLOCKS = 400  # 설정이 허용할 수 있는 문단 수
MAX_ROWS = 400
MAX_CELLS = 2000  # 한 요청의 칸 수 — 연구보고서는 절·표마다 칸이 있다

Shape = Literal["line", "lines", "table", "choice", "blank"]
BlockKind = Literal["paragraph", "heading", "list", "table", "choice", "figure"]
BlockId = Annotated[str, Field(min_length=1, max_length=80, pattern=r"^[A-Za-z0-9_:.\-]+$")]
# 서식 항목의 key, 또는 문서 안 요소의 번호와 그 부분("t-src1-b4.title")
CellKey = Annotated[str, Field(min_length=1, max_length=60, pattern=r"^[a-z][a-z0-9_.\-]*$")]


class CellState(StrEnum):
    EDITABLE = "editable"
    FIXED = "fixed"  # 다른 자리에서 정하는 칸·앱이 넣는 칸
    COMPUTED = "computed"  # 계산 칸
    SIGNATURE = "signature"  # 서명·확정·개인정보처럼 비워 두는 칸


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)


class EditRun(_Model):
    text: str = Field(default="", max_length=MAX_TEXT)
    bold: bool = False


Runs = Annotated[list[EditRun], Field(max_length=MAX_SENT_BLOCKS)]


class EditParagraph(_Model):
    kind: Literal["paragraph"] = "paragraph"
    id: BlockId
    runs: Runs = Field(default_factory=list)
    # 문단을 나눈 뒤 조각이 원래 문단을 가리킨다 (근거를 이어받는다)
    split_from: BlockId | None = Field(default=None, alias="from")
    locked: bool = False  # 앱이 칸 뒤에 붙이는 글 — 보기만
    # 문단 끝에 보일 표시(출처 번호 "[1][2]") — 서버가 정하고, 화면이 보내도 보지 않는다
    mark: str = Field(default="", max_length=400)


class EditHeading(_Model):
    kind: Literal["heading"] = "heading"
    id: BlockId
    level: int = Field(default=1, ge=1, le=3)
    runs: Runs = Field(default_factory=list)


class EditList(_Model):
    kind: Literal["list"] = "list"
    id: BlockId
    ordered: bool = False
    items: list[Runs] = Field(default_factory=list, max_length=MAX_SENT_BLOCKS)


class EditColumn(_Model):
    key: str = Field(max_length=40)
    title: str = Field(default="", max_length=80)


class EditRow(_Model):
    key: str = Field(default="", max_length=80)
    title: str = Field(default="", max_length=80)
    cells: dict[str, Annotated[str, Field(max_length=MAX_TEXT)]] = Field(
        default_factory=dict, max_length=64
    )


class EditTable(_Model):
    kind: Literal["table"] = "table"
    id: BlockId
    columns: list[EditColumn] = Field(default_factory=list, max_length=64)
    rows: list[EditRow] = Field(default_factory=list, max_length=MAX_ROWS)
    fixed_rows: bool = False
    max_rows: int = Field(default=0, ge=0, le=MAX_ROWS)


class EditOption(_Model):
    key: str = Field(max_length=40)
    label: str = Field(default="", max_length=200)


class EditChoice(_Model):
    kind: Literal["choice"] = "choice"
    id: BlockId
    options: list[EditOption] = Field(default_factory=list, max_length=64)
    multiple: bool = False
    selected: list[Annotated[str, Field(max_length=40)]] = Field(
        default_factory=list, max_length=64
    )


class EditFigure(_Model):
    """그림·사진 — 보기만. 저장할 때 와도 무시한다."""

    kind: Literal["figure"] = "figure"
    id: BlockId
    source: Literal["figure", "photo"] = "figure"
    caption: str = Field(default="", max_length=MAX_TEXT)
    figure_id: str = Field(default="", max_length=80)


EditBlock = Annotated[
    EditParagraph | EditHeading | EditList | EditTable | EditChoice | EditFigure,
    Field(discriminator="kind"),
]


class EditAllow(_Model):
    """그 칸에 허용한 꾸밈과 크기 — `config/editor.yaml documents.<종류>.<shape>`."""

    blocks: list[BlockKind] = Field(default_factory=lambda: ["paragraph"])
    bold: bool = False
    max_blocks: int = Field(default=MAX_BLOCKS, ge=1, le=MAX_BLOCKS)  # 문단 수(표는 행 수)
    max_chars: int = Field(default=4000, ge=1, le=20_000)  # 문단·표 칸 하나의 글자 수
    # 문단을 AI 로 고칠 수 있는가 — 아니면 단추가 없고, 이 칸의 글은 AI 에게 가지 않는다
    ai: bool = True


class EditSpan(_Model):
    """표의 합쳐진 칸 — 왼쪽 위 자리(줄·열의 순서)와 크기. 나머지 자리는 화면에 없다."""

    row: int = Field(ge=0)
    col: int = Field(ge=0)
    rows: int = Field(default=1, ge=1)
    cols: int = Field(default=1, ge=1)


class EditCell(_Model):
    key: str
    title: str = ""
    group: str = ""
    state: CellState = CellState.EDITABLE
    reason: str = ""  # 고칠 수 없는 까닭 (화면 문구)
    shape: Shape = "lines"
    # 파일이 문단마다 앞에 붙이는 머리표 — 글에는 없고 화면이 붙여 보인다. `{n}` 은 문단 순서
    bullet: str = ""
    required: bool = False
    empty: str = ""  # 칸(표는 줄)이 비면 내려받은 파일에 대신 나가는 글 — 글이 아니라 안내다
    allow: EditAllow = Field(default_factory=EditAllow)
    blocks: list[EditBlock] = Field(default_factory=list)
    spans: list[EditSpan] = Field(default_factory=list)  # 표 칸에서만 — 보기만
    # 문서 안 요소의 번호 → 이 칸의 문단 번호 (`?at=` 바로 가기)
    places: dict[str, str] = Field(default_factory=dict)

    @property
    def editable(self) -> bool:
        return self.state is CellState.EDITABLE


class EditNotice(_Model):
    """저장하면서 바뀌거나 빠진 꾸밈 — 화면은 `message` 를 그대로 보인다."""

    code: str
    cell: str = ""
    block: str = ""
    text: str = ""
    message: str = ""


class LeftoverCell(_Model):
    key: str
    title: str = ""
    text: str = ""


class EditLeftover(_Model):
    """지금 문서 위에 얹지 못한, 저장하지 않은 이전 글 한 묶음."""

    id: str = ""
    base_version: int
    saved_at: str = ""
    cells: list[LeftoverCell] = Field(default_factory=list)


class EditWorking(_Model):
    saved_at: str = ""
    cells: list[str] = Field(default_factory=list)


class EditDoc(_Model):
    ref: str
    kind: str
    kind_label: str = ""
    title: str = ""
    version: int = 0
    rev: int = 0
    saved_at: str = ""  # 이 버전이 만들어진 시각
    editable: bool = True
    reason: str = ""
    notices: list[EditNotice] = Field(default_factory=list)
    working: EditWorking | None = None
    leftover: list[EditLeftover] = Field(default_factory=list)  # 새 것 먼저
    cells: list[EditCell] = Field(default_factory=list)

    def cell(self, key: str) -> EditCell | None:
        return next((c for c in self.cells if c.key == key), None)


class CellPatch(_Model):
    """화면이 보내는 칸 하나 — 칸을 통째로."""

    key: CellKey
    blocks: list[EditBlock] = Field(default_factory=list, max_length=MAX_SENT_BLOCKS)


# ── 서버에만 있는 것 ────────────────────────────────────────
class LastSave(_Model):
    """마지막 [저장] — 응답을 잃은 화면이 옛 버전·옛 문단 번호로 다시 보내도 이어지게."""

    screen: str = ""
    from_version: int = 0
    version: int = 0
    id_map: dict[str, str] = Field(default_factory=dict)


class EditMemo(BaseModel):
    """자동 저장 기록 — 제안서·문서 폴더의 새 파일 `editor_working.json`. 옛 코드는 모른다.

    `rev` 는 줄지 않는다(버전 저장·버리기 뒤에도). 모르는 칸은 무시한다 — 더 새 버전이 쓴 파일도
    읽는다."""

    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    rev: int = 0
    base_version: int = 0
    cells: dict[str, list[EditBlock]] = Field(default_factory=dict)
    saved_at: str = ""
    screen: str = ""  # 마지막으로 저장한 화면
    screen_from: int = 0  # 그 화면이 이어서 저장하기 시작한 번호
    seq: int = 0  # 그 화면이 보낸 마지막 순번
    leftover: list[EditLeftover] = Field(default_factory=list)  # 새 것 먼저
    last_save: LastSave | None = None
    outside: dict[str, str] = Field(default_factory=dict)  # 기존 ④ 화면에서 이어받은 {칸: 글}
    broken: bool = False  # 기록 파일이 깨져 새로 시작했다 — 다음 [저장]·버리기까지 알린다


# ── 설정 ──────────────────────────────────────────────────
class RewriteAction(_Model):
    """AI 고치기의 요청 종류 하나 — `config/editor.yaml ai.actions.<key>` (ADR 0134)."""

    label: str = Field(min_length=1, max_length=20)  # 단추 이름
    description: str = Field(default="", max_length=120)  # 화면의 한 줄 설명
    prompt: str = Field(min_length=1, max_length=1000)  # AI 에게 주는 지시
    instruction: bool = False  # 사용자가 요청을 직접 적는 종류
    # 고친 글 길이 / 원래 글 길이 — 벗어나면 한 번 다시 시키고, 그래도면 알린다
    min_ratio: float = Field(default=0.0, ge=0.0, le=5.0)
    max_ratio: float = Field(default=3.0, gt=0.0, le=5.0)

    @model_validator(mode="after")
    def _ordered(self) -> RewriteAction:
        if self.min_ratio >= self.max_ratio:
            raise ValueError("editor.yaml ai.actions: min_ratio 는 max_ratio 보다 작아야 한다")
        return self


class EditCompareSettings(_Model):
    """고친 글을 원래 글과 견주는 AI — `config/editor.yaml ai.compare` (ADR 0145)."""

    enabled: bool = True  # 끄면 규칙이 찾은 것을 모두 보인다
    batch_chars: int = Field(default=9000, ge=500)  # 한 번에 보내는 글
    batch_sentences: int = Field(default=20, ge=1, le=200)
    max_calls: int = Field(default=4, ge=1, le=20)  # 넘으면 남은 문장은 규칙만으로 본다


class RewriteSettings(_Model):
    """고른 문단을 AI 로 고치기 — `config/editor.yaml ai`. 구획이 없으면 꺼짐."""

    enabled: bool = False
    max_paragraphs: int = Field(default=10, ge=1, le=50)  # 한 번에 고르는 문단 수
    max_chars: int = Field(default=4000, ge=100, le=8000)  # 고른 글 전체의 글자 수
    max_instruction_chars: int = Field(default=300, ge=20, le=1000)
    max_pieces: int = Field(default=4, ge=1, le=10)  # 문단 하나를 나눌 수 있는 수
    context_chars: int = Field(default=3000, ge=0, le=20_000)  # 함께 보이는 다른 칸의 글
    ground_chars: int = Field(default=1500, ge=0, le=10_000)  # 근거 자료 하나에서 보이는 글
    max_tokens: int = Field(default=8000, ge=500, le=8192)
    compare: EditCompareSettings = Field(default_factory=EditCompareSettings)
    actions: dict[Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]{0,29}$")], RewriteAction] = Field(
        default_factory=dict
    )

    @model_validator(mode="after")
    def _has_actions(self) -> RewriteSettings:
        if self.enabled and not self.actions:
            raise ValueError("config/editor.yaml ai.actions: 켜려면 요청 종류가 하나는 있어야 한다")
        return self


class EditorSettings(_Model):
    """`config/editor.yaml`. documents = {문서 종류: {칸 모양: 허용 꾸밈}}."""

    enabled: bool = False
    ai: RewriteSettings = Field(default_factory=RewriteSettings)
    # 저장 요청 몸통의 상한 — 글 칸 하나를 허용한 만큼 가득 채워도 들어가야 한다
    max_body_bytes: int = Field(default=6 * 1024 * 1024, ge=64 * 1024, le=20 * 1024 * 1024)
    documents: dict[str, dict[Literal["line", "lines", "table", "choice"], EditAllow]] = Field(
        default_factory=dict
    )

    @model_validator(mode="before")
    @classmethod
    def _none_is_default(cls, data: Any) -> Any:
        return {} if data is None else data

    @model_validator(mode="after")
    def _body_holds_a_full_cell(self) -> EditorSettings:
        for kind, shapes in self.documents.items():
            for shape in ("line", "lines"):
                allow = shapes.get(shape)  # type: ignore[call-overload]
                need = (
                    allow.max_blocks * (allow.max_chars * 3 + 200) if allow else 0
                )  # 한글 3바이트
                if need > self.max_body_bytes:
                    raise ValueError(
                        f"config/editor.yaml max_body_bytes: {kind}.{shape} 한 칸({need})보다 작다"
                    )
        return self

    def allow(self, kind: str, shape: Shape) -> EditAllow:
        found = self.documents.get(kind, {}).get(shape)  # type: ignore[call-overload]
        return found or EditAllow()
