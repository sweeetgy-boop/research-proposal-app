# 계약 — 현황 사진 (ADR 0086, 2026-12-15, feat/site-photos)

제안자가 직접 찍은 현황 사진을 제안서에 넣는다. 이 문서는 2단계를 세 갈래 — (가) 백엔드, (나) HWPX 배치, (다) 웹 화면 — 로
나눠 서로 기다리지 않고 만들기 위한 계약이다. 1단계(이 문서 + 도메인 모델·순수 규칙·REST 모양)에서 정한 것은 갈래가 바꾸지
않는다. 바꿔야 하면 리드에게 올린다.

- 상태: **1단계 끝** — 도메인 모델·규칙과 그 시험, REST 요청·응답 모양(경로는 501, 앱에 아직 붙이지 않음)까지.
- 사진이 없으면 모든 단계가 지금과 같다(`photos` 가 빈 목록). 끄기: `config/photos.yaml enabled: false`.
- AI 그림(`그림 n`, ADR 0029)과는 모델·번호·저장 위치·경로가 모두 따로다. 사진 번호는 `사진 n`.
- 화면 문구에는 모델 이름을 쓰지 않는다("AI"). "run"·내부 코드도 쓰지 않는다(기존 e2e 규칙).

## 0. 한눈에

| 무엇 | 정한 것 |
|---|---|
| 단위 | 묶음(`PhotoGroup`) = "사진 n" 하나. 유형 `side`(나란히, 1~4장)·`sequence`(순서, 1~6장). 제안서 전체 8장 |
| 요청에 실리는 곳 | `ProposalRequest.photos` (FORM_ONLY — 판정·차단·캐시 키·검색 글에 안 들어감) |
| 버전에 실리는 곳 | `DraftVersion.photos` (그림 `figures` 와 따로). 사진을 바꾸면 새 버전 |
| 파일 | `data/photos/<소유자>/staging/…`(보관함) → 제안서를 만들 때 `data/photos/<소유자>/runs/<제안서>/…` 로 연결 |
| 올리기 | `POST /v1/photos` — 몸통이 파일 그대로. 내용으로 형식 판별 → 격리 자식이 다시 인코딩 → 저장 |
| 외부 전송 | 사진 파일은 어떤 모델에도 보내지 않는다. 설명 글만 `[현황 사진 설명]` 구획으로 |
| 본문 표시 | 문장 끝 `(사진 n)`. 없는 번호·설명에 없는 수치·장소는 규칙이 거른다 |
| HWPX | 표식 단락 → 테두리 없는 표(사진 칸·화살표 칸·이름표 줄) + "사진 n. 설명" 줄, 쪽 채우기는 묶음 높이로 |
| 보관함 정리 | 올린 뒤 72시간 |

## 1. 도메인 모델 (`src/rra/domain/models/photo.py` — 1단계에서 만듦)

```
Photo
  id        str    서버가 만든 사진 식별자, 32자리 16진수 (^[0-9a-f]{32}$) = 파일 이름
  label     str    이름표 글 (≤20자, 한 줄). 나란히: 이름 / 순서: 단계 이름
  note      str    순서형의 짧은 덧붙임 (≤15자, 예: "2명", "30분")
  focus_x   float  0~1, 기본 0.5 — 자르기 가로 위치
  focus_y   float  0~1, 기본 0.5 — 자르기 세로 위치
  width     int    저장본 픽셀(회전 반영·크기 줄임 뒤). 0 = 아직 모름. 서버가 저장소 기록으로 덮는다
  height    int

PhotoGroup
  id        str    묶음 식별자 (^pg[0-9a-z]{4,16}$). ① 에서는 화면이 만들고, 제안서에 추가할 때 비우면 서버가 만든다
  kind      "side" | "sequence"   기본 "side"(나란히)
  caption   str    묶음 설명 (≤120자, 한 줄). "사진 n. " 뒤에 붙는 글. 빈 채로 둘 수 있지만 제안서를 만들 때는 필수
  section   str | null   넣을 항목(섹션 키). null = 앱이 정한다 → 기본 항목
  after     int | null   항목 안 위치 = 이 수만큼의 문단(= 문장) 뒤. 0 = 항목 맨 앞, null = 항목 끝
  photos    Photo[]      1장 이상. side ≤ 4, sequence ≤ 6. 목록 순서 = 이름표 순서

PhotoPlacement   HWPX 에 넣은 결과(run 기록용, 글 없음): number, kind, photos, placement(inline|appendix),
                 width_mm, height_mm, scale, moved
```

- **상한** (`MAX_PER_KIND`, `MAX_PHOTOS_TOTAL`, `check_groups`): 나란히 4장·순서 6장·전체 8장, 묶음 id·사진 id 는 제안서 안에서
  겹치지 않는다. 넘으면 422 (문구 예: "사진은 제안서 전체에서 8장까지입니다 (지금 9장).").
- **글 정리**: 설명·이름표·덧붙임은 한 줄. 줄바꿈·제어 문자·영폭 문자·사용자 영역 문자(U+E000~, HWPX 굵은 글씨 표식)는 공백으로 바꾼다.
- **유형 바꾸기** (`rules/photos.switch_kind`): 사진·이름표 글·덧붙임은 그대로 남는다. 머리 기호만 유형에 따라 붙는다. 순서형 5~6장을
  나란히로 바꾸려 하면 거절("'나란히' 묶음은 사진 4장까지입니다 — 사진을 4장 이하로 줄인 뒤 바꿔 주세요.").
- **이름표** (`rules/photos.label_text`): 저장하는 것은 글뿐이고 머리 기호는 순서에서 나온다 — 순서를 바꾸면 자동으로 다시 붙는다.
  - 나란히: `(가) 이름`, `(나) 이름` … 이름이 없으면 `(가)`. **1장이고 이름이 없으면 이름표 줄이 없다.**
  - 순서: `① 단계 이름 · 덧붙임`, `②` … 덧붙임은 순서형에서만 보인다(값은 유형을 바꿔도 남는다).
- **넣을 항목** (`rules/photos.resolve`): 사진을 넣을 수 있는 항목은 서술형 본문 항목 여섯
  (`tech_importance`·`objective`·`method`·`expected_management`·`expected_technology`·`expected_standing`). 비웠거나 그 밖의 항목이면
  기본 항목 `tech_importance`(2-가-(2) — 양식의 "가. 연구배경 및 필요성" 아래에서 현황·문제를 쓰는 칸). 모델을 부르지 않는다.
  항목이 바뀌면 위치(`after`)는 항목 끝으로 돌아간다.
  목록과 기본값은 `config/photos.yaml sections`·`default_section`.
- **번호** (`rules/photos.numbering`): 저장하지 않는다. 문서 순서 = 항목 순서 → 항목 안 위치(`after` 오름차순, null 이 가장 뒤) →
  목록에 넣은 순서. 그림 번호("그림 n")와 따로 센다. 설명 줄은 `사진 n. 설명`(`caption_line`).
- **자르기** (`rules/photos.cell_aspect`·`crop_box`): 저장본은 자르지 않는다("원본 보관" = 다시 인코딩한 저장본을 그대로 둔다).
  - 묶음 안의 사진은 같은 비율 칸에 놓인다 → 칸 폭이 같으므로 높이가 같다.
  - 칸 비율: 1장은 제 비율(3:4~16:9 밖이면 끝값). 여러 장은 후보 16:9·3:2·4:3·1:1·3:4 가운데 **가장 많이 잘리는 사진의 잘림이 가장
    작은 것**(같으면 잘림 합이 작은 쪽, 그래도 같으면 가로로 넓은 쪽). 크기를 모르면 4:3.
  - 자르는 위치 `focus_x`·`focus_y` 는 CSS `object-position` 과 같은 뜻이다. 0.5 = 가운데(기본). 넘치는 쪽만 자른다.
    `crop_box(w, h, 칸 비율, fx, fy) → (left, top, width, height)`. 화면은 `object-fit: cover; object-position: {fx·100}% {fy·100}%`,
    HWPX 는 같은 상자로 잘라 낸 파생 그림을 넣는다 → 양쪽이 같은 범위를 보인다.

### 1.1 요청·버전에 실리는 방식

- `ProposalRequest.photos: PhotoGroup[]`(기본 `[]`) — `FORM_ONLY_FIELDS` 에 넣었다. `prompt_view()`·`search_text()`·`retrieval_text()`
  가 바뀌지 않으므로 ② 판정 메모·생성 게이트·실시간 검색 키워드 캐시·과제안 세션의 키는 사진과 무관하다. `reference_ids`·
  `problem_card`·`search_terms` 와 같은 방식이다.
- ② 에서 과제안을 고르면 입력의 가제·목표·방법·범위·차별화 방향만 바뀐다(`recommendation.card_request` = 웹 `cardFields`) — `photos` 는
  그대로 남는다(시험 `test_photos_survive_picking_a_recommended_plan`).
- `DraftVersion.photos: PhotoGroup[]`(기본 `[]`) — 넣을 항목이 정해진 상태(`resolve` 뒤)로 저장한다. 옛 버전 파일은 빈 목록으로 읽힌다.
- 제안서를 만들면(v1) `request.photos` → `resolve` → `DraftVersion.photos`. 그 뒤로는 **버전이 기준**이다(입력의 `photos` 는 씨앗).
  입력 변경 다시 쓰기(`regenerate`)·AI 다시 쓰기·직접 수정·복원이 만드는 새 버전은 지금 버전의 `photos` 를 이어받는다.

## 2. 본문 표시 `(사진 n)` (`src/rra/domain/rules/photos.py` — 1단계에서 만듦)

- **정식 꼴**: 문장 끝, 마침표 앞의 괄호 하나 — `…균열이 반복 발생함 (사진 1).` 한 문장이 여러 묶음을 가리키면 `(사진 1) (사진 2)`.
- **정리** `normalize_refs`: `(사진1)`·`[사진 1]`·`〈사진 1〉`·`(사진 1 참조)`·`(사진 1, 2)`·`(사진 1~3)` → 정식 꼴. `(그림 1)` 은 건드리지 않는다.
- **찾기** `find_refs`(괄호 표시의 번호), `bare_refs`(괄호 밖 "사진 1에서 보듯" — 문장 성분으로 쓴 것. "사진 3장" 같은 수량은 아니다).
- **검증·정리** `settle(sections, groups, 항목 순서, input_texts=, evidence_texts=, attach=)` → `(sections, groups, RefReport)`:

  | 경우 | AI 가 쓴 문장 (`llm`·`argon`·`argon_addition`) | 제안자가 쓴 문장 |
  |---|---|---|
  | 없는 번호 `(사진 5)` | 표시를 지운다 (`unknown`) | 그대로 두고 알림 (`flagged`) |
  | 문장 성분 "사진 1에서 보듯 …" | 문장을 버린다 (`dropped`) — 표시만 떼면 문장이 깨진다 | 그대로 두고 알림 |
  | 표시가 붙은 문장에 허용 글에 없는 수치·장소 | 표시를 뗀다 (`unsupported`). 문장은 남아 보통 문장으로 검사받는다 | 그대로 두고 알림 |
  | 제 항목의 본문이 묶음을 가리키지 않음 | `attach=True` 면 묶음 바로 앞 문장부터 가까운 순으로, 걸리지 않는 문장 끝에 앱이 표시를 붙인다 (`attached`). 붙일 문장이 없으면 `unreferenced` | 같음 |

  - **허용 글** = 그 묶음의 설명·이름표·덧붙임 + 제안자 입력 글 + 그 문장이 인용한 근거 글. 수치는 기존 `numbers.unsupported_numbers`
    (단위 환산 포함)를 그대로 쓰고, 장소는 `place_terms`("○○역"·"○○선"·"○○터널"·"○○기지"·"○○사업소"·"○○본부" 꼴 낱말, 일반 명사 제외)
    가 허용 글에 없는지 본다.
  - 문장을 버리면 그 뒤에 있던 묶음의 `after` 를 한 칸 당긴다.
  - 글이 바뀐 문장은 근거·출처를 그대로 갖고, 굵게 할 구절은 새 글에 남은 것만 이어받는다.
- **기존 규칙과의 관계**
  - `clean_sentence`·`split_sentences` 는 표시를 건드리지 않는다(시험으로 묶음).
  - 수치 lint(`lint.number_checked`, `unsupported_number`)는 **표시를 뗀 글**(`strip_refs`)로 검사한다 — 표시의 번호가 "근거 없는 수치"
    로 잡힌다(확인함: `unsupported_numbers("… (사진 1).")` 이 `"1"` 을 돌려준다). (가) 가 `domain/rules/lint.py` 의 수치 검사 앞에 넣는다.
  - 근거 검증(grounding)·`evidence_required` 는 그대로다. 사진 표시는 근거가 아니다(evidence 에 넣지 않는다).
  - 사진 문장의 "지어낸 수치" 는 보통 문장보다 엄하다 — 보통 문장은 알림만(ADR: 수치는 막지 않는다), 사진 표시가 붙으면 표시를 뗀다.
- **언제 부르나**: (1) 초안 생성 마무리(`GenerateProposal.finalize`), (2) 항목 다시 쓰기·입력 변경 다시 쓰기 뒤 — `attach=True`.
  (3) 직접 수정 저장(④) — 제안자 문장은 바꾸지 않으므로 알림 계산만(`attach=False`, `flagged`·`unreferenced` → 알림).
- **알림 코드**(새로 더함 — `domain/rules/problem_labels.py` 와 `web/src/lib/labels.ts` 두 표에 함께):
  `photo_unreferenced`(본문이 사진 n 을 가리키지 않음) · `photo_ref_unknown`(없는 사진 번호) · `photo_ref_form`(문장 끝 괄호로 적을 것) ·
  `photo_claim`(사진 표시가 붙은 문장에 설명·입력에 없는 수치·장소). 알림은 저장·마무리를 막지 않는다.
- **삭제·이동·추가 뒤 재번호** `renumber_sections(sections, 이전 묶음, 새 묶음, 항목 순서)`: 번호 대응표(이전 번호 → 새 번호, 지운 묶음은
  없음)를 만들어 본문의 표시를 한꺼번에 고친다(1↔2 맞바꿈도 안전). 지운 묶음의 표시는 떼고 앞 공백·마침표를 정리한다.
  `remove_group` 은 이것을 쓴다. 바뀌지 않은 문장은 같은 객체다.
- **위치 따라가기** `reanchor(이전 섹션, 새 섹션, after)`: 문장이 바뀌어도 묶음이 "그 문단 뒤" 에 머물게 한다 — 바로 앞 문단이었던 문장을
  새 본문에서 찾고(표시·공백·끝 마침표를 뺀 글로 견줌), 없어졌으면 더 앞 문장, 하나도 없으면 맨 앞.
- **표시 붙이기·빼기** `append_ref`·`strip_refs`: 초안 뒤에 묶음을 넣을 때 화면이 "본문에 표시를 넣을까요" 를 묻고, 넣기로 하면 서버가
  고른 문장(없으면 묶음 바로 앞 문장) 끝에 붙인다. 모델을 부르지 않는다.

## 3. 저장 구조

```
data/photos/                               (700)  ← config_loader `_DATA_LOCATIONS["photos"]`, 기본 data/photos
  <소유자>/                                       run 저장소와 같은 키(auth_policy.run_user: staff-…, guest-…, local)
    staging/<photo_id>.jpg|.png            (600)  ① 에서 올린 저장본 (보관함)
    staging/<photo_id>.json                (600)  기록: width·height·bytes·format·source_format·uploaded_at·sha256
    runs/<run_id>/<photo_id>.jpg|.png      (600)  제안서가 쓰는 저장본
    runs/<run_id>/<photo_id>.json
  tmp/                                     (700)  올리는 동안의 이름 없는 임시 파일 (열자마자 unlink)
data/cache/photo_uploads.json              (600)  사용자별 오늘 올리기 횟수 (가명 키·숫자뿐)
```

- **왜 run 폴더가 아닌가**: run 폴더(`runs/`)는 기본 위치가 `data/` 밖이고(`settings.runs_dir = "runs"`) 새벽 백업에 들어가지 않는다
  (확인함). 요구는 "사진은 data/ 아래에만, 새벽 백업에 포함" 이다. 그래서 사진만 따로 `data/photos` 에 둔다. `.gitignore` 의 `/data/` 가
  이미 막는다.
- **파일 이름**: 서버가 `secrets.token_hex(16)` 으로 만든다. 올린 파일의 이름·확장자는 어디에도 남기지 않는다. 내용 해시가 아니라
  무작위 값이다(주소를 추측할 수 없게).
- **보관함의 소유자 격리**: 보관함 전체를 훑는 목록 경로는 없다. 화면이 id 를 알고 있어야 하고(`idea.request.photos`, sessionStorage),
  서버는 "그 소유자의 보관함에 그 id 가 있는가" 만 본다 → 남의 것·없는 것은 같은 404. 공용 계정은 여럿이 한 계정을 쓰므로, id 를
  모르면 같은 계정의 다른 사람도 남의 보관함 사진을 볼 수 없게 하려는 것이다.
- **제안서로 옮겨지는 시점**: `POST /v1/runs`(제안서 만들기)와 제안서의 묶음 추가·바꾸기 요청. 서버가 묶음의 사진 id 마다 그 소유자의
  보관함(또는 그 제안서 폴더)에 파일이 있는지 보고, 보관함의 것은 제안서 폴더로 **하드 링크**(안 되면 복사)한다. 보관함 사본은
  지우지 않는다 → 같은 ① 입력으로 제안서를 다시 만들어도(72시간 안) 사진이 남아 있다. 하나라도 없으면 422 `photo_missing`.
  이때 `Photo.width`·`height` 를 저장소 기록으로 덮는다.
- **버전과 파일**: 제안서 폴더의 파일은 바꾸거나 지우지 않는다(묶음에서 뺀 사진도 남는다 — 이전 버전이 가리키고, 복원하면 다시 쓴다).
  그림 파일과 같은 방식이다. 대신 제안서 하나가 갖는 파일 수 상한 `run_max_files`(40) 을 둔다.
- **보관함 자동 정리**: 올린 뒤 `staging_hours`(72시간). (1) 올릴 때마다 그 소유자의 보관함을 훑어 지우고, (2) 앱의 하루 한 번
  할 일(`photo_sweep`, ADR 0154)과 백업 명령(`rra db backup`)이 모든 소유자의 보관함을 훑어 지운다. 손으로는 `rra photos sweep [--dry-run]`.
  훑을 때 제안서가 없어진 `runs/<run_id>` 폴더도 지운다(삭제 연결이 빠졌을 때의 안전망).
- **제안서를 지우면 사진도**: 지금 제안서를 지우는 길은 `rra runs purge`(`PurgeRuns`, 보존 기간) 하나다(REST 삭제 경로는 없음 — 확인함).
  `PurgeRuns` 가 run 폴더를 지운 직후 사진 저장소의 `delete_run(소유자, run_id)` 를 부른다. 나중에 삭제 경로가 생기면 같은 유스케이스를 쓴다.
- **백업**: `rra db backup`(자동 백업은 2026-12-31 부터 하지 않는다 — 배포 직전에만, ADR 0154)이 이 계약을 쓸 때 묶는 것은 DB 사본 + 사본 옆의 작은 파일(korail_web 기록·양식 원본)뿐이었다
  (확인함). 사진은 날마다 통째로 7벌 복사하지 않고 이렇게 한다.
  - 사본 폴더에 `photos/` 창고 하나: `data/photos/*/runs/**` 의 파일을 같은 상대 경로로, **없는 것만** 복사(파일은 바뀌지 않는다).
  - DB 사본마다 `<사본 stem>.photos.json` — 그때의 파일 목록(상대 경로·크기). DB 사본과 함께 보관·정리된다(기존 "딸린 파일" 규칙).
  - 오래된 DB 사본을 지울 때, 남은 목록 어디에도 없는 창고 파일을 지운다 → 7벌 동안은 지운 제안서의 사진도 되살릴 수 있다.
  - 보관함(staging)은 백업하지 않는다(임시).
  - plist 는 바꾸지 않는다(같은 명령). `BackupReport.extras` 에 사진 건수만 더한다.
  - **한계**: run 폴더(본문·버전·묶음 기록)는 지금도 백업되지 않는다. 사진 파일만 되살려도 어느 제안서의 어느 묶음인지는 run 폴더가
    있어야 안다 → 12절 미결.

### 3.1 포트 (0단계에서 리드가 만든다 — 10절)

```python
# application/ports/photos.py
class PhotoStorePort(Protocol):            # runtime_checkable, 동기(파일) — RunManager 가 to_thread 로 부른다
    def stage(self, user: str, data: bytes, meta: StoredPhoto) -> StoredPhoto: ...   # 새 id 를 붙여 보관함에 저장
    def staged(self, user: str, photo_ids: Sequence[str]) -> dict[str, StoredPhoto]: ...
    def load_staged(self, user: str, photo_id: str) -> tuple[bytes, str] | None: ...  # (바이트, mime)
    def delete_staged(self, user: str, photo_id: str) -> bool: ...
    def count_staged(self, user: str) -> int: ...
    def adopt(self, user: str, run_id: str, photo_ids: Sequence[str]) -> dict[str, StoredPhoto]: ...  # 없는 id 는 빠진다
    def load(self, user: str, run_id: str, photo_id: str) -> tuple[bytes, str] | None: ...
    def count(self, user: str, run_id: str) -> int: ...
    def delete_run(self, user: str, run_id: str) -> None: ...
    def sweep(self, now: datetime, *, alive: Callable[[str, str], bool]) -> SweepReport: ...
    def backup_files(self) -> list[Path]: ...                # runs/** 의 파일 (백업용)
    def free_bytes(self) -> int | None: ...

class PhotoIntakePort(Protocol):           # async — 격리 자식에서 디코딩·다시 인코딩
    async def process(self, fd: int, source_format: str) -> ProcessedPhoto: ...   # 실패는 PhotoRejected(code)

# application/ports/renderer.py 에 더함
@dataclass(frozen=True)
class PhotoGroupFiles:
    group: PhotoGroup
    number: int
    images: list[tuple[bytes, str]]        # group.photos 순서의 (저장본 바이트, mime)
# RendererPort.render_with_figures(..., figures=(), photos: Sequence[PhotoGroupFiles] = ())
#   → (bytes, list[FigurePlacement], list[PhotoPlacement])   ← 반환이 3개로 늘어난다 (호출하는 곳은 RunManager.finalize 하나)
```

## 4. 이미지 처리 안전장치

흐름: 몸통을 조각으로 받으며 크기를 센다 → 이름 없는 임시 파일(`data/photos/tmp`, 열자마자 unlink) → **앞머리 64바이트로 형식 판별**
(`rules/photo_intake.sniff`) → 제한 검사(`upload_refusal`) → **격리 자식**이 디코딩·회전·줄임·다시 인코딩 → 부모가 결과를 다시 확인하고
저장. 올린 원본 바이트는 이름 있는 파일로 남지 않는다.

- **내용 판별** (1단계에서 만듦, 시험 있음): JPG `FF D8 FF`, PNG `89 50 4E 47 0D 0A 1A 0A`, HEIC = ISO BMFF `ftyp` 의 주 브랜드가
  `heic`·`heix`·`heim`·`heis` 이거나 주 브랜드 `mif1`·`msf1` + 호환 브랜드에 HEIC 계열. AVIF·동영상(mp4·mov)·GIF·WebP·PDF·SVG·글자
  파일은 `None` → 415. 확장자·`Content-Type`·파일 이름은 보지 않는다(이름만 .jpg 인 파일은 여기서 걸린다).
- **격리(보안 B)**: 기존 샌드박스를 그대로 쓴다 — `adapters/sources/_sandbox.run_parser(fd, "photo_intake", limits)` 가
  `python -I` 자식(`_worker.PARSERS["photo_intake"] = "rra.adapters.photos._intake_worker"`)을 띄운다. 입력은 fd(경로 없음), 환경은
  LANG·PATH 뿐(비밀 없음), RLIMIT_DATA·CPU·FSIZE 0·부모의 RSS 감시·벽시계 제한, stderr 버림. Pillow·HEIC 디코더는 자식에서만 import 한다.
  자식 출력: `{"format", "width", "height", "b64"}`(JSON, stdout 상한 안). 실패는 예외 클래스 이름만 올라온다.
- **자식이 하는 일**(순서): `Image.MAX_IMAGE_PIXELS = max_pixels` → 판별한 형식으로만 열기(`Image.open(…, formats=[그 형식])`) →
  첫 프레임만 → `ImageOps.exif_transpose`(회전 정보를 픽셀에 반영) → 색 프로필이 있으면 sRGB 로 바꾼 뒤 버림(실패하면 그냥 버림) →
  RGB 8비트로(투명은 흰 바탕에 합침) → 긴 변 `max_side_px` 로 줄임(`stored_size`, 키우지 않음) → **새로 인코딩**.
  픽셀에서 새로 만든 파일이라 EXIF(촬영 위치·기기)·XMP·주석·미리보기 그림이 따라오지 않는다.
- **저장 형식**: JPG·HEIC → JPG(품질 `jpeg_quality` 88). PNG → PNG. 다만 PNG 저장본이 `png_max_kb`(3,072KB)보다 크면 JPG 로 저장한다
  (사진을 PNG 로 올리면 수 MB 가 된다). 응답의 `format`·`source_format` 이 알려 준다.
- **HEIC 디코더**: `pillow-heif`(선택 의존성 `photos`). 원본 코드는 BSD-3-Clause 이지만 **배포 바이너리(휠)는 GPLv2** 다 — libheif(LGPLv3)·
  libde265(LGPLv3)·x265(GPLv2)를 함께 담는다(1.9.0 휠의 `LICENSES_bundled.txt` 에서 확인). 이 앱은 서버 안에서만 쓰고 휠을 저장소에
  담거나 다시 배포하지 않으며, 자식 프로세스에서만 불러온다. 2026-12-15 소유자 결정으로 그대로 쓴다 — 기록은
  `docs/third-party-licenses.md` 1절(다시 볼 조건·대안 포함). 디코더가 없으면 HEIC 만
  `photo_heic_unavailable`(415)로 거절하고 JPG·PNG 는 그대로 받는다.
  - 주의: `pillow-heif` 1.9.0 은 `pillow>=13` 을 요구한다. 지금 잠금 파일은 Pillow 12.3.0 이다 → (가) 가 의존성을 올릴 때 그림 시험
    (`tests/adapters/test_figure_render.py`·`test_figures_wide.py`·`test_hwpx_figures.py`)을 함께 돌린다.
- **부모의 재확인**: 자식이 준 바이트의 앞머리를 다시 `sniff` 하고(JPG·PNG 만), 크기가 `max_side_px` 이하인지, 바이트 수가 상한 안인지
  본다. 어긋나면 저장하지 않는다(`photo_unreadable`).
- **HWPX 용 파생 그림**(자르기·줄임)은 렌더할 때 저장본으로 만든다. 저장본은 이 앱이 만든 파일이라 부모 프로세스의 Pillow 로 다룬다
  (그림 `adapters/figures/png.py` 와 같은 수준).

### 4.1 설정 `config/photos.yaml` (`domain/rules/photo_intake.PhotoSettings` — 파일이 없으면 이 기본값)

| 키 | 기본 | 뜻 |
|---|---|---|
| `enabled` | true | false 면 올리기·편집 거절(`photos_off`), 화면은 칸을 숨김, 프롬프트 구획·HWPX 삽입 생략 |
| `formats` | [jpeg, png, heic] | 받는 형식 |
| `max_upload_mb` | 10 | 한 장 올리기 상한 |
| `max_side_px` | 2000 | 저장본의 긴 변 |
| `max_pixels` | 60000000 | 디코딩 전 픽셀 수 상한(압축 폭탄). 4,800만 화소 사진까지 받는다 |
| `jpeg_quality` | 88 | |
| `png_max_kb` | 3072 | PNG 저장본이 이보다 크면 JPG 로 |
| `staging_hours` | 72 | 보관함 자동 정리 기간 |
| `staging_max_files` | 40 | 소유자별 보관함 장수 상한 |
| `run_max_files` | 40 | 제안서 하나의 사진 파일 수 상한 |
| `uploads_per_window` / `window_minutes` | 30 / 10 | 소유자별 짧은 시간 올리기 횟수 |
| `uploads_per_day` | 200 | 소유자별 하루 올리기 횟수 |
| `min_free_gb` | 5 | 데이터 폴더 디스크 여유 하한 — 아래면 올리기 차단 |
| `sections` / `default_section` | 여섯 항목 / tech_importance | 사진을 넣을 수 있는 항목·기본 항목 |
| `decode_timeout_sec` / `decode_mem_mb` | 20 / 1024 | 격리 자식 한 장 제한 |
| `store_dir` | data/photos | 저장 위치 — `PhotoSettings` 에는 없고 `config_loader` 위치 표(`photos`)가 읽는다. 도메인·어댑터에 경로 글자를 두지 않는다(`tests/test_data_dir.py`) |
| `hwpx.max_height_share` | 0.85 | 묶음 높이 상한(쪽 본문 높이 대비) |
| `hwpx.min_scale` | 0.7 | 쪽에 맞춰 줄일 때의 최소 배율 — 더 줄여야 하면 다음 쪽으로 |
| `hwpx.dpi` | 200 | 파생 그림 해상도 |
| `hwpx.label_pt` | 9 | 이름표 글자 크기 |

- **올리기 제한** (`upload_refusal`, 값싼 검사부터 — 디코딩 전에): 크기(413) → 횟수(429, 10분 30회·하루 200회, 실패한 올리기도 센다) →
  디스크 여유(507) → 보관함 장수(409). 기준은 **소유자 키**(사번 가명·공용 계정 아이디·관리자)다.
- **몸통 상한**: 전역 `BodyLimitMiddleware` 는 64KB 다(확인함). `POST /v1/photos` 만 `max_upload_mb` + 여유 4KB 로 푼다 — 미들웨어에
  경로별 상한 인자를 더한다(다른 경로는 그대로). `Content-Length` 없는 몸통은 지금처럼 411.

## 5. REST API (모양은 `src/rra/entrypoints/api/schemas_photos.py`, 경로 뼈대는 `photo_routes.py` — 1단계에서 만듦)

공통: 로그인 필수(세션 쿠키 또는 토큰 — 기존 인증 미들웨어). 상태를 바꾸는 요청(POST·PUT·DELETE)은 세션 쿠키면 `X-RRA-CSRF` 필수 +
Origin 검사(기존). 남의 것·없는 것은 같은 404. 오류는 problem+json(`detail` 은 화면에 그대로 보일 한국어 문구, 사진 관련 거절은 `code`
를 함께 준다).

### 5.1 보관함 (① 과 ③ 보강 질문 — 제안서가 생기기 전. ④ 에서 새 사진을 올릴 때도 이 경로로 먼저 올린다)

| 메서드·경로 | 요청 | 응답 | 오류 |
|---|---|---|---|
| `POST /v1/photos` | 몸통 = 파일 바이트. `Content-Type: application/octet-stream`(값은 보지 않는다), `Content-Length` 필수. 한 번에 한 장 | 201 `PhotoUploadOut` | 411, 413 `photo_too_large`, 415 `photo_type`·`photo_heic_unavailable`, 422 `photo_unreadable`, 429 `photo_rate`, 507 `photo_disk`, 409 `photo_staging_full`·`photos_off` |
| `GET /v1/photos/config` | — | 200 `PhotoLimitsOut` | |
| `GET /v1/photos?ids=a,b,c` | 사진 id 최대 16개 | 200 `PhotoListOut` | 422(꼴이 다른 id) |
| `GET /v1/photos/{photo_id}/image` | — | 200 `image/jpeg`·`image/png`, `cache-control: private, max-age=3600` | 404 |
| `DELETE /v1/photos/{photo_id}` | — | 204 (없어도 204) | |

멀티파트를 쓰지 않는 이유: `python-multipart` 는 지금 `mcp` 의 간접 의존성으로만 들어와 있다(확인함). API 의존성에 파서를 하나 더
얹지 않고, 몸통을 그대로 받는다.

```jsonc
// PhotoUploadOut (201)
{"photo": {"id": "3f2a…(32자)", "width": 2000, "height": 1500, "bytes": 412345,
           "format": "jpeg", "source_format": "heic",
           "url": "/v1/photos/3f2a…/image", "expires_at": "2026-12-18T09:00:00+00:00"}}
// PhotoListOut
{"photos": [ {…PhotoMetaOut} ], "missing": ["…"]}
// PhotoLimitsOut
{"enabled": true, "formats": ["JPG", "PNG", "HEIC"], "accept": "image/jpeg,image/png,image/heic,image/heif",
 "max_upload_mb": 10, "max_side_px": 2000, "max_total": 8, "max_side": 4, "max_sequence": 6,
 "max_caption": 120, "max_label": 20, "max_note": 15, "staging_hours": 72,
 "sections": [{"key": "tech_importance", "title": "2-가-(2) 기술적 중요도"}, …], "default_section": "tech_importance",
 "privacy_notice": "얼굴·차량번호·개인정보가 보이는 사진은 올리지 마세요."}
```

- **① 의 "목록"** 은 화면 상태다: 묶음(유형·설명·넣을 항목·사진 id·이름표·자르기 위치)은 `idea.request.photos`(sessionStorage)에 있고
  서버는 세션에 저장하지 않는다(문제 정의 카드와 같은 방식). 새로 고친 뒤에는 `GET /v1/photos?ids=` 로 남아 있는지 본다.
- **① 의 "자르기 조정"·"유형 변경"·"순서 변경"** 은 서버 호출이 없다 — `Photo.focus_x/y`·`PhotoGroup.kind`·`photos` 순서가 요청 몸통에
  실려 간다.
- 요청 몸통의 `photos` 는 `ProposalRequest` 를 받는 모든 경로(precheck·diagnose·recommendations·runs)에 실릴 수 있다. 제안서 만들기
  (`POST /v1/runs`)만 추가로 본다: 사진 파일이 남아 있는가(422 `photo_missing`), 설명이 비지 않았는가(422 `photo_caption` —
  "사진 설명을 적어 주세요 (사진 2)."). 그 밖의 경로는 사진이 불완전해도 거절하지 않는다(설명이 빈 묶음은 프롬프트 구획에서 빠질 뿐).

### 5.2 제안서의 사진 묶음

| 메서드·경로 | 요청 | 응답 | 오류 |
|---|---|---|---|
| `GET /v1/runs/{id}/photos?version=N` | version 없으면 지금 버전 | 200 `RunPhotosOut` | 404 |
| `POST /v1/runs/{id}/photos` | `PhotoGroupAddIn {base_version, group, insert_ref, ref_sentence_id?}` | 200 `PhotoChangeOut` | 404, 409(상태·기준 버전·`photo_unsaved_edits`·`photo_run_full`), 422(`photo_missing`·`photo_caption`·상한) |
| `PUT /v1/runs/{id}/photos/{group_id}` | `PhotoGroupPutIn {base_version, group}` | 200 `PhotoChangeOut` | 같음 |
| `DELETE /v1/runs/{id}/photos/{group_id}?base_version=N` | — | 200 `PhotoChangeOut` | 404, 409 |
| `POST /v1/runs/{id}/photos/order` | `PhotoOrderIn {base_version, order: [group_id…]}`(전체 목록) | 200 `PhotoChangeOut` | 404, 409, 422 |
| `POST /v1/runs/{id}/photos/{group_id}/ref` | `PhotoRefIn {base_version, action: "insert"\|"remove", sentence_id?}` | 200 `PhotoChangeOut` | 404, 409 |
| `GET /v1/runs/{id}/photos/{photo_id}/image?version=N` | — | 200 그림 바이트 | 404 |

요구한 동작과 경로의 대응:

| 동작 | 요청 |
|---|---|
| 묶음 조회 | `GET …/photos` (초안·버전 응답의 `photos` 에도 같은 모양이 실린다 — `views.version_payload`) |
| 묶음 추가 + "본문에 표시 넣기" 선택 | `POST …/photos` (`insert_ref` 는 **필수** — 화면이 물은 답) |
| 사진 교체·추가·삭제(묶음 안) | 새 사진은 `POST /v1/photos` 로 올린 뒤 `PUT …/{group_id}` 의 `group.photos` 에 넣거나 뺀다 |
| 유형 변경 | `PUT` 의 `group.kind` |
| 순서 변경(묶음 안의 사진) | `PUT` 의 `group.photos` 순서 |
| 위치 조정(넣을 항목·문단 앞뒤) | `PUT` 의 `group.section`·`group.after` |
| 설명·이름표 수정, 자르기 위치 | `PUT` 의 `group.caption`·`photos[].label/note/focus_x/focus_y` |
| 같은 자리의 묶음 앞뒤 | `POST …/photos/order` |
| 묶음 삭제(본문 표시 정리·번호 다시 매김) | `DELETE …/{group_id}` |
| 본문 표시를 나중에 넣기·빼기 | `POST …/{group_id}/ref` |

- 묶음을 통째로 보내는 이유: 화면의 묶음 편집기에서 여러 가지를 고친 뒤 [적용] 한 번 = 요청 한 번 = 버전 하나. 자르기를 조금 옮길
  때마다 버전이 늘지 않는다(ADR 0042 "변경 n건").
- `PhotoIn` 은 `id`·`label`·`note`·`focus_x`·`focus_y` 만 받는다(모르는 칸 거부). 픽셀 크기는 서버가 채운다.
- `PUT` 의 사진 id 는 그 제안서 폴더에 이미 있거나 그 소유자의 보관함에 있어야 한다.

```jsonc
// RunPhotosOut
{"run_id": "…", "version": 3, "editable": true, "total": 5,
 "groups": [{
   "id": "pgk3x9a2", "number": 1, "kind": "side", "kind_label": "나란히",
   "caption": "…", "caption_line": "사진 1. …",
   "section": "tech_importance", "section_title": "2-가-(2) 기술적 중요도", "after": null,
   "referenced": true,
   "grid": {"rows": [[0, 1]], "per_row": 2,
            "columns": [["photo", 0.49], ["gap", 0.02], ["photo", 0.49]],
            "cells": [[["photo", 0], ["gap", null], ["photo", 1]]],
            "block_share": 1.0, "photo_share": 0.49, "aspect": 1.333333},
   "photos": [{"id": "…", "label": "…", "note": "", "label_text": "(가) …",
               "focus_x": 0.5, "focus_y": 0.5, "width": 2000, "height": 1500,
               "url": "/v1/runs/…/photos/…/image"}, …]}]}
// PhotoChangeOut
{"run_id": "…", "status": "editing", "version": 4, "created": true,
 "photos": {…RunPhotosOut},
 "ref": {"number": 2, "inserted": true, "sentence_id": "s:method:1", "removed": 0}}
```

- `editable` = 편집할 수 있는 상태이고 저장하지 않은 편집이 없다. `referenced` = 제 항목의 본문이 `(사진 n)` 으로 가리킨다.
- 사진 파일 경로의 소유자 확인은 그림과 같다(`_own` — 관리자 토큰은 전부, 그 외는 자기 것만, 남의 것은 404). 파일은 그 제안서 폴더에
  있는 id 만 준다.

### 5.3 공용 계정 AI 호출 상한 경로 표 (`domain/rules/guest_cap` — 1단계에서 넣음)

새 POST 경로 넷은 모두 `PLAIN_POST`(세지 않는다 — 외부 모델·실시간 검색을 부르지 않는다):
`/v1/photos`, `/v1/runs/{id}/photos`, `/v1/runs/{id}/photos/order`, `/v1/runs/{id}/photos/{group_id}/ref`.
PUT·DELETE 는 표의 대상이 아니다(POST 만 센다). 뼈대 시험 `tests/entrypoints/test_photo_routes_skeleton.py` 가 넷이 표에 있는지 본다.
경로를 앱에 붙이면 기존 `tests/entrypoints/test_api_guest_cap.py` 가 다시 본다.

## 6. 버전 연동

- **그림과 같은 방식** (`RunManager.figure_action` → `_store_figures`): 사진을 바꾸는 요청마다 **새 버전**(origin `edit`, note
  "사진 추가"·"사진 변경 — 사진 2"·"사진 삭제 — 사진 2", `changed_sections` = 영향받은 항목). 묶음 삭제·이동·표시 넣기는 본문
  문장도 함께 바뀐다(표시 정리·재번호) — 같은 버전 하나에 담는다.
- **같은 내용이면 새 버전 없음**: 바뀐 것이 없으면 지금 버전을 돌려주고 `created: false`.
- **기준 버전**: `base_version` 이 지금 버전과 다르면 409(`VersionConflict`, 기존 문구).
- **임시 저장(`draft_working.json`)과의 관계**: 사진은 임시 저장에 들어가지 않는다 — `working_changes_nothing` 은 고치지 않는다.
  `_store_version` 은 임시 저장을 지우므로(확인함), 저장하지 않은 글 편집이 있을 때 사진을 바꾸면 그 편집이 사라진다. 그래서
  **임시 저장이 있으면 사진 변경을 409 `photo_unsaved_edits` 로 거절**한다("저장하지 않은 편집이 있습니다. 먼저 저장하거나 버린 뒤
  사진을 바꿔 주세요."). 화면은 편집 중이면 사진 버튼을 잠그고 "사진은 편집을 저장한 뒤 바꿀 수 있습니다." 를 보인다(그림과 같은 문구 틀).
  → ⑤ 최종 검토의 "저장하지 않은 편집" 판정(`flow.has_working`)은 지금처럼 글 편집만 뜻하고, 사진 변경은 늘 저장된 버전이다.
- **최종 검토 이후 수정** (`stale_edits`): `_store_version` 이 `count_changed_sentences` 에 `rules/photos.count_changed(검토한 버전의
  photos, 새 버전의 photos)`(추가·삭제·내용 변경·순서 변경 묶음 수)를 더한다 → ⑥ 의 "최종 검토 이후 수정 n건" 에 사진 변경이 들어간다.
- **글 편집 저장**(`apply_edits`)·**AI 다시 쓰기**·**입력 변경 다시 쓰기**: 새 버전이 `photos` 를 이어받되 `reanchor` 로 위치를 따라가게
  하고, 다시 쓴 항목은 `settle(attach=True)`. 제안자가 문장을 지워 표시가 사라지면 알림(`photo_unreferenced`)만 낸다.
- **복원**(`revert`): 그 버전의 `photos` 와 본문으로(파일은 남아 있다). **비교**(`diff_versions`): `photos_changed`(묶음 추가·삭제·변경)
  를 더한다 — 그림의 `figures_changed` 와 같은 자리.
- **그림 백그라운드 작업**(ADR 0045)과는 독립이다. 그리는 동안에도 사진을 바꿀 수 있다(글 편집과 같은 취급).
- **상태**: 편집할 수 있는 상태(`review_flow.transition(status, "edit")`)에서만. 검토 중·마무리 뒤에는 409(기존 안내 문구).
- **run 기록(manifest)**: 본문이 없는 요약만 — `photos: {groups, photos}`, 표시 정리 `photo_refs: {unknown, unsupported, dropped,
  attached, unreferenced}`(건수), HWPX `photo_placements`(`PhotoPlacement`). 새 키는 `adapters/logging/file_run_log` 허용목록에 함께
  넣는다(가짜 모드도 검사를 지난다, ADR 0078).

## 7. 프롬프트 전달 — 설명 글만

`rules/photos.prompt_block(groups, 항목 순서, section=, cite=)` 이 만드는 구획 하나만 쓴다:

```
[현황 사진 설명]
제안자가 현장에서 직접 찍은 사진에 붙인 설명이다. 사진은 볼 수 없다 — 아래 글에 적힌 것만 사실로 쓰고, 사진에 무엇이 보이는지 지어내지 않는다.
사진 1 (나란히 2장): <설명> — (가) <이름>, (나) <이름>
사진 2 (순서 3장): <설명> — ① <단계> · <덧붙임>, ② <단계>, ③ <단계>
(cite=True 일 때) 이 항목에는 사진 1 이(가) 들어간다. 그 사진이 보여 주는 현황을 말하는 문장 끝에 (사진 1) 처럼 괄호 표시를 붙인다(마침표 앞, 사진마다 한 번 이상). "사진 1에서 보듯"처럼 문장 속 말로 쓰지 않는다. 목록에 없는 사진 번호를 쓰지 않는다. 설명에 없는 수량·장소·시점을 사진에서 본 것처럼 쓰지 않는다.
```

| 어디 | 무엇을 | 비고 |
|---|---|---|
| 문제 정의 카드 진단 (`usecases/diagnose_problem`) | 전체 묶음, `cite=False` | 사진 설명이 있으면 **공용 캐시를 읽지도 쓰지도 않는다** — 캐시 키(입력 글)는 그대로 두고, 한 사람의 설명이 같은 네 칸을 쓴 다른 사람의 카드에 섞이지 않게. 본인 고정 카드는 그대로 |
| 과제안 추천 (`recommend_projects`·`recommend_novel`) | 전체 묶음, `cite=False` | 세션·메모 키는 그대로 |
| 초안 작성 (`GenerateProposal._prompt`) · 항목 다시 쓰기 · 입력 변경 다시 쓰기 | **그 항목에 넣는 묶음만**, `cite=True` | 다른 항목의 프롬프트에는 구획이 없다 → 그 항목은 사진을 인용할 이유가 없다 |
| 최종 검토 (`review_draft`) | 전체 묶음, `cite=False` | 본문의 `(사진 n)` 을 검토가 오류로 지적하지 않게. 글만 간다 |
| 그림 명세·실시간 검색·유사과제 판정·비교표 | 넣지 않는다 | |

- 설명이 빈 묶음은 구획에서 빠진다. 넣을 것이 없으면 구획 자체가 없다(사진이 없는 제안서의 프롬프트는 지금과 글자 하나 다르지 않다).
- 설명·이름표는 제안자 입력과 같은 신뢰 수준이다(다른 입력 칸과 같은 정리를 거친다).
- **사진 파일이 밖으로 나가지 않음을 보장하는 곳**
  1. 구조: 도메인 모델에는 식별자와 글뿐이다. 프롬프트를 만드는 유스케이스는 `PhotoStorePort` 를 받지 않는다 — 파일을 읽는 것은
     올리기 유스케이스·파일 내려주기·`RunManager.finalize`(HWPX)뿐이다.
  2. 계약(import-linter, (가) 가 더함): `rra.adapters.llm` 은 `rra.adapters.photos` 를, `rra.adapters.photos` 는 `rra.adapters.llm`·
     `httpx` 를 import 하지 않는다.
  3. 시험((가)): 사진 저장소 대역이 `load`·`load_staged` 가 불리면 실패하게 해 두고 진단·추천·생성·다시 쓰기·검토를 끝까지 돌린다.
     가짜 LLM 이 받은 프롬프트 전체에 설명 글은 있고 사진 id·`data/photos`·`/v1/photos` 는 없는지 본다.
  4. 규칙 시험(1단계에 있음): `prompt_block` 출력에 묶음 id·사진 id 가 없다.

## 8. HWPX 배치 ((나) 갈래)

### 8.1 격자 (`rules/photos.layout` — 1단계에서 만듦, 화면과 공용)

폭은 본문 폭(양식 153.8mm = 43,606 HWPUNIT) 대비 비율. 나란히의 사진 사이는 빈 칸 0.02, 순서의 화살표 칸은 0.05.

| 유형·장수 | 줄 | 표의 가로 칸 (왼쪽부터) | 사진 한 칸 폭 |
|---|---|---|---|
| 나란히 1 | 1 | 사진 | 0.70 (107.7mm), 가운데 |
| 나란히 2 | 1 | 사진·빈칸·사진 | 0.49 (75.4mm) |
| 나란히 3 | 1 | 사진·빈칸·사진·빈칸·사진 | 0.32 (49.2mm) |
| 나란히 4 | 2 (2×2) | 사진·빈칸·사진 | 0.49 |
| 순서 1 | 1 | 사진 | 0.70, 가운데 |
| 순서 2 | 1 | 사진·→·사진 | 0.475 |
| 순서 3 | 1 | 사진·→·사진·→·사진 | 0.30 (46.1mm) |
| 순서 4 | 2 (2+2) | 사진·→·사진·→ | 0.45 |
| 순서 5 | 2 (3+2) | 사진·→·사진·→·사진·→ | 0.2833 (43.6mm) |
| 순서 6 | 2 (3+3) | 사진·→·사진·→·사진·→ | 0.2833 |

- 한 줄 최대 3장. 순서형이 두 줄이면 **윗줄 끝의 화살표 칸**이 "다음 줄로 이어짐" 을 뜻하고, 아랫줄은 왼쪽부터 다시 시작한다. 번호
  이름표(①~⑥)가 읽는 순서를 한 번 더 분명히 한다. 아랫줄의 남는 칸은 빈 칸.
- `GroupLayout.cells` 가 줄마다 칸 내용을 준다: `photo(순번)`·`arrow`·`gap`·`empty`.
- `measure(격자, 칸 비율, 본문 폭, scale=, label_height=, row_gap=)` → 묶음 폭·높이·사진 칸 크기·가로 칸 폭들.
  높이 = 줄 수 × (사진 높이 + 이름표 줄 높이) + (줄 수 − 1) × 줄 간격.

### 8.2 문서 구조

1. **표식**: `slot_values` 가 항목의 문장 줄 사이, 묶음의 위치(`after`)에 표식 줄 `​[photo:<group_id>]` 를 끼운다(그림 표식
   `​[fig:…]` 과 같은 방식 — 그림 표식은 지금처럼 항목 끝). 같은 자리에 그림과 사진이 함께면 사진 묶음이 먼저.
2. **표로 바꾸기**: 표식 단락의 글을 지우고 그 단락에 표를 넣는다(`paragraph.add_table`, 글자처럼 취급 — 단락 가운데 정렬로 표가
   가운데 온다).
   - 가로 칸 = 8.1 의 칸. 세로 줄 = 격자 줄마다 **사진 줄** 하나 + (이름표가 있으면) **이름표 줄** 하나.
   - 사진 칸: 그림 하나(`add_picture`, 칸 폭 × 사진 높이). 화살표 칸: 글자 `→`(가운데 정렬·세로 가운데). 빈 칸: 비움.
   - **테두리 없음**: 표·모든 칸의 테두리/배경을 선 없음으로. python-hwpx 6.8 의 `ensure_border_fill` 이 받는 선 종류 목록에
     `NONE` 이 없다(확인함) → 선 없음 테두리 모양은 header.xml 에 직접 더한다((나) 가 확인할 것).
   - 칸 안 여백 0, 사진 사이 간격은 빈 칸·화살표 칸이 만든다. 줄 사이는 이름표 줄(없으면 얇은 빈 줄).
   - **쪽이 나뉘어도 갈라지지 않게**: 표의 쪽 나눔 속성을 "나누지 않음"(`pageBreak="NONE"`, python-hwpx 기본은 `CELL` — 확인함),
     표가 든 단락과 설명 줄에 "다음 단락과 함께"(`keepWithNext`, ADR 0079 가 그림에 쓰는 것과 같은 속성).
3. **설명 줄**: 표 단락 바로 뒤에 `사진 n. 설명` 단락(가운데 정렬, 그림 설명 줄과 같은 글자 모양). `hwpx_format` 의 설명 줄
   판별(`^그림 \d{1,3}\. `)에 `^사진 \d{1,2}\. ` 를 더한다.
4. **그림 파일**: 사진마다 저장본에서 `crop_box` 로 잘라 칸 크기 × `hwpx.dpi`(200) 로 줄인 JPG 를 만들어 BinData 로 넣는다(저장본보다
   키우지 않는다). 묶음 8장 전체가 대개 1MB 안이다.
5. **못 찾으면**: 표식이 없거나(항목이 양식에 없음) 설정이 별첨이면 그림과 같이 "(별첨 사진 n 참조)" + 문서 끝 "별첨 사진".
6. 보안 F: 설명·이름표는 `sanitize` → XML escape 를 거쳐 넣고, 끝에 `verify_hwpx`(defusedxml 재파싱). 템플릿 구조 검사는 BinData 를
   더하기 전에(지금 그림과 같은 순서).

### 8.3 쪽 채우기 (ADR 0079 를 묶음 높이로)

- 묶음 하나 = **표 + 설명 줄** 한 덩어리. `hwpx_layout.plan_figures` 에 그림과 사진 묶음을 문서 순서대로 함께 넣는다.
- `FigureRequest` 에 **줄어들지 않는 높이** `fixed_height`(이름표 줄·줄 간격)를 더한다: 덩어리 높이 = 폭 × `ratio` + `fixed_height` +
  설명 줄. 묶음의 `ratio` = (줄 수 × 사진 높이) ÷ 묶음 폭, `max_width` = 묶음 폭(1장은 본문 폭의 70%), `min_width_share` =
  `photos.yaml hwpx.min_scale`(0.7).
- 판정은 그림과 같다: 남은 높이 − 허용 오차에 (1) 그대로 들어가면 그대로, (2) 0.7 배까지 줄여 들어가면 줄임(사진 칸·화살표 칸을 같은
  배율로, 이름표 글자 크기는 그대로), (3) 아니면 줄이지 않고 다음 쪽 맨 위(쪽 나눔은 적지 않는다). 계산은 `rules/photos.fit_scale`·
  `measure` 를 쓴다.
- 묶음 높이 상한은 그림(쪽 본문 높이의 45%)과 따로 `hwpx.max_height_share` 0.85 다 — 세로 사진 2×2(본문 폭에서 약 211mm)처럼 묶음은
  쪽의 대부분을 쓸 수 있어야 한다. 상한을 넘으면 0.7 아래로라도 상한에 맞춘다(쪽을 넘는 표는 만들지 않는다).
- 표식 접두어: 지금은 `​[fig:` 하나다 → `plan_figures(marker_prefix=)` 가 두 접두어를 받게 한다. 조합 탐색은 지금처럼 6덩어리까지
  (넘으면 앞에서부터 차례로 — 지금 코드의 동작, 확인함).
- 쪽 배치 어림(`hwpx_layout.blocks`)에서 이 표는 **쪼개지지 않는 한 덩어리**로 센다(지금 표는 가로줄마다 나뉠 수 있는 덩어리).
- 적용 범위는 ADR 0079 와 같다: 양식 원본을 채울 때(템플릿 모드)·본문 자리. 끄기는 `figures.yaml page_fill.enabled`.

### 8.4 양식 원본 방식과 생성 모드

- **템플릿 모드**(양식 원본, ADR 0077): 표식 단락은 `expand_paragraphs` 가 본문 "○ " 단락을 복제해 만든다 → 글을 지우고 표를 넣는다.
  `hwpx_format keep_form` 은 양식 자체의 단락을 건드리지 않고 앱이 넣은 단락만 손본다 — 사진 표 단락은 **내어쓰기·왼쪽 여백 없이
  가운데 정렬**, 표 안의 단락(이름표·화살표)은 서식 점검 대상에서 뺀다, 설명 줄은 그림 설명 줄과 같은 취급.
- **생성 모드**(양식 원본이 없을 때): 같은 표식 → 같은 표. 쪽 채우기는 하지 않는다(그림과 같음) — 묶음 폭은 8.1, 높이 상한만 적용.
- 굵은 글씨(`hwpx_bold`): 표식 줄·설명 줄에는 굵은 글씨 표식을 넣지 않는다. 그림 표식이 본문과 다른 단락이어야 하는 규칙(§4.26)은
  사진 표식에도 같다.
- 화면 미리보기는 8.1 의 격자·칸 비율·자르기를 그대로 쓴다. 쪽 채우기로 줄이는 것은 HWPX 에만 있다(그림과 같음).

### 8.5 (나) 가 확인할 것

- 한/글에서 직접 열어 본 적이 없다(서버에 한/글 없음 — ADR 0077·0079 와 같은 한계). 표 구조는 `tools/hwpx_layout_check.py` 와 한/글이
  저장한 표 표본으로 어림을 견준다. 3단계 확인에서 사람이 한/글로 연다.
- 표를 "글자처럼 취급" 으로 넣었을 때 `pageBreak="NONE"` 이 실제로 표를 통째로 넘기는지.
- 시험용 사진은 코드로 만든 무늬 그림(줄무늬·바둑판·색 띠 — 잘린 범위와 회전을 눈으로 알 수 있게)만 쓴다.

## 9. 웹 화면 ((다) 갈래)

### 9.1 화면 흐름

- **① 아이디어 입력** — 상세 입력 아래 `<details>` **"현황 사진 (선택)"**. 기본은 접혀 있고, 사진이 하나라도 있으면 펼친다.
  사진 없이 [다음] 은 지금과 같다(요청에 `photos: []`).
  - 맨 위 안내: **"얼굴·차량번호·개인정보가 보이는 사진은 올리지 마세요."** (`PhotoLimitsOut.privacy_notice`), 그 아래 "JPG·PNG·HEIC,
    한 장 10MB 까지 · 제안서 전체 8장 · 올린 사진은 3일 안에 제안서를 만들지 않으면 지워집니다."
  - [사진 묶음 추가] → 묶음 편집기(9.2). 묶음마다 유형(기본 나란히)·설명·넣을 항목(비움 = "앱이 정함 — 기본: 2-가-(2) 기술적 중요도").
  - 값은 `idea.request.photos`(sessionStorage). ② 에서 과제안을 골라도 남는다(`cardFields` 는 사진을 건드리지 않는다).
  - 들어올 때·[다음] 때 `GET /v1/photos?ids=` 로 남아 있는지 본다. 없어진 사진은 "지워진 사진입니다. 다시 올려 주세요." 로 표시.
- **③ 보강 질문**(`routes/Clarify.tsx`, 제안서가 생기기 전) — 같은 "현황 사진 (선택)" 칸(같은 컴포넌트·같은 상태). 추가·교체·삭제·
  위치(넣을 항목) 조정. [초안 생성] 때 설명이 빈 묶음이 있으면 그 묶음으로 초점을 옮기고 "사진 설명을 적어 주세요 (사진 2)."
- **③ 초안 보기**(`routes/run/Draft.tsx`) — 항목 본문의 제자리에 묶음 미리보기(읽기 전용).
- **④ 직접 수정**(`routes/run/Edit.tsx`) — 항목 본문의 제자리에 묶음 미리보기 + [사진 고치기]·[위로]·[아래로]·[삭제], 항목마다
  [사진 묶음 추가]. 편집 중(저장하지 않은 글 편집)이면 버튼을 잠그고 "사진은 편집을 저장한 뒤 바꿀 수 있습니다."
  - **추가**: 편집기에서 묶음을 만든 뒤 확인 창 — **"본문에 '(사진 n)' 표시를 넣을까요?"** [넣기]·[넣지 않기]. [넣기] 면 붙일 문장을
    고를 수 있다(기본: 묶음 바로 앞 문장). → `POST …/photos` (`insert_ref`).
  - **삭제**: 확인 창 "사진 2 를 지우면 본문의 '(사진 2)' 표시도 함께 지워지고 뒤 번호가 당겨집니다." → `DELETE`.
  - **위치 조정**: [위로]·[아래로] = `after` 를 한 문단씩(항목 맨 앞~끝), 넣을 항목은 편집기에서.
  - 본문이 가리키지 않는 묶음에는 알림 줄 "본문이 이 사진을 가리키지 않습니다." + [본문에 표시 넣기] → `POST …/ref`.
- **⑤·⑥** — 본문을 보이지 않는 화면이다(지금과 같음). ⑥ 제출 전 점검에 "사진 설명 없음"·"본문이 가리키지 않는 사진 n개" 항목.
- **버전 비교** — "사진 변경" 줄(추가·삭제·변경 묶음).

### 9.2 묶음 편집기

- **올리기** (`PhotoUploader`): 파일 입력 둘 —
  - 터치 기기(`matchMedia('(pointer: coarse)')`): [사진 찍기] `<input type="file" accept="image/*" capture="environment">`,
    [앨범에서 고르기] `<input type="file" accept="{config.accept}" multiple>`.
  - PC: 끌어다 놓는 자리(dragover·drop) + [파일 선택](같은 `accept`, `multiple`).
  - 한 장씩 차례로 `POST /v1/photos`(몸통 = `File` 그대로, `content-type: application/octet-stream`, CSRF 헤더). 장마다 진행·실패 사유
    (서버 `detail` 그대로). 올리기 전에 화면에서도 크기(10MB)·남은 자리(묶음 상한·전체 8장)를 본다.
- **유형 전환**: [나란히]·[순서] 두 단추. 순서 5~6장 → 나란히는 잠그고 사유를 보인다. 이름표 글은 그대로 남는다.
- **순서 바꾸기**: 사진마다 [앞으로]·[뒤로](끌기는 선택). 머리 기호((가)… / ①…)는 순서에서 다시 붙는다.
- **이름표**: 사진마다 이름(≤20자), 순서형은 덧붙임(≤15자, "예: 2명, 30분").
- **자르기** (`PhotoCropDialog`): 사진 전체를 보이고 칸 비율의 틀을 겹친다 — 틀 밖(잘리는 범위)은 어둡게. 끌어서(포인터·터치) 옮기고
  화살표 키로도 옮긴다. [가운데로]. 값은 `focus_x`·`focus_y`. 칸과 비율이 같은 사진은 "잘리는 곳이 없습니다."
- **미리보기** (`PhotoGroupView`): HWPX 와 같은 격자 — CSS grid 의 `grid-template-columns` 를 `grid.columns` 의 비율(`fr`)로,
  사진 칸은 `aspect-ratio: {aspect}` + `object-fit: cover` + `object-position: {fx·100}% {fy·100}%`, 화살표 칸은 `→`, 아래 이름표 줄,
  맨 아래 "사진 n. 설명". 1장 묶음은 폭 70% 가운데.
- ④ 에서는 편집기가 대화 상자다: 고친 것은 화면에만 있다가 [적용] 한 번에 `PUT`(요청 하나 = 버전 하나).

### 9.3 같은 격자 보장

화면은 ① 에서 서버 없이 미리보기를 그려야 하므로 격자·이름표·칸 비율·자르기·번호 규칙을 `web/src/features/photos/model.ts` 에 그대로
둔다. 양쪽이 어긋나지 않게 **공용 시험 표** `tests/fixtures/photos/layout_cases.json`(규칙의 출력: 유형·장수별 격자·칸·이름표·칸 비율·
크기, 자르기 상자, 번호 매기기)을 pytest(`tests/domain/test_photos_layout_fixture.py`)와 vitest(`model.test.ts` — 파일을 읽어 같은 값이
나오는지)가 함께 쓴다. 규칙을 바꾸면 `python -m tests.tools.photo_layout_cases` 로 표를 다시 만든다.

### 9.4 390px

- 묶음 편집기는 한 줄에 사진 2장씩, 버튼 높이 44px 이상, 자르기 대화 상자는 화면 전체.
- 미리보기는 폭에 맞춰 같은 비율로 줄어든다(격자는 그대로 — 3장 한 줄도 3장 한 줄).
- 아래 이동 막대(`StepNavBar`, `--stepnav-h`)에 가리지 않게 여백을 둔다.
- e2e 는 390px 화면에서 올리기·묶음 만들기·[다음] 까지.

### 9.5 파일

새 파일 (`web/src/features/photos/`):

| 파일 | 내용 |
|---|---|
| `model.ts` · `model.test.ts` | 격자·이름표·칸 비율·자르기·번호(도메인 규칙과 같은 계산), 공용 시험 표 |
| `api.ts` | 올리기(이진 몸통)·보관함 확인·삭제, 제안서 묶음 조회·추가·바꾸기·삭제·순서·표시, 훅 |
| `PhotoSection.tsx` (+ test) | ①·③ 의 "현황 사진 (선택)" 접힌 칸 |
| `PhotoUploader.tsx` (+ test) | 찍기·앨범·파일 선택·끌어다 놓기, 장마다 진행·실패 |
| `PhotoGroupEditor.tsx` (+ test) | 유형·설명·넣을 항목·사진 순서·이름표·삭제 |
| `PhotoCropDialog.tsx` (+ test) | 잘리는 범위 미리보기·위치 옮기기 |
| `PhotoGroupView.tsx` (+ test) | 읽기 전용 미리보기(격자) |
| `RunPhotos.tsx` (+ test) | ④ 항목 안 묶음 줄·버튼, 추가 대화 상자와 "본문에 표시를 넣을까요" 확인, 삭제 확인 |
| `usePhotoStaging.ts` | ① 상태(`idea.request.photos`)·보관함 확인 |

새 파일 (그 밖): `web/src/api/types-photos.ts`(0단계에서 리드가 만든다), `web/e2e/photos.spec.ts`.

고칠 기존 파일: `features/idea/IdeaForm.tsx`(칸 넣기), `features/idea/store.ts`·`lib/validation.ts`(`photos` 기본값·보존),
`routes/Clarify.tsx`, `routes/run/Draft.tsx`, `routes/run/Edit.tsx`, `features/draft/DraftEditor.tsx`(문장 사이 묶음 자리),
`features/versions/DiffView.tsx`, `features/submit/SubmitCheckList.tsx`·`targets.ts`, `lib/labels.ts`(새 알림 코드),
`features/guide/content.tsx`(작성 가이드 — `docs/pilot-guide.md` 와 함께), `api/types.ts`(다시 내보내기).
`web/src/api/schema.d.ts` 는 통합 담당이 `npm run gen:api` 로 다시 만든다.

## 10. 파일 경계표 (2단계)

**0단계 — 리드가 갈래를 시작하기 전에 커밋 하나로** (세 갈래가 함께 기대는 것):

| 파일 | 내용 |
|---|---|
| `src/rra/application/ports/photos.py` (새) | `PhotoStorePort`·`PhotoIntakePort`·`StoredPhoto`·`ProcessedPhoto`·`PhotoRejected` (3.1) |
| `src/rra/application/ports/renderer.py` | `PhotoGroupFiles`, `render_with_figures(…, photos=)` 와 반환 3개 |
| `config/photos.yaml` (새) · `src/rra/config_loader.py` | 4.1 의 키, `photos_config()`, 위치 표 `photos`·`photo_uploads` |
| `web/src/api/types-photos.ts` (새) | `schemas_photos.py` 와 같은 모양의 타입 |
| `tests/fakes.py` | `FakePhotoStore`·`FakePhotoIntake` |
| `pyproject.toml` · `uv.lock` | 선택 의존성 `photos = ["pillow>=…", "pillow-heif>=…"]`, `dev` 에 포함 |

**(가) 백엔드** — 도메인 마무리·유스케이스·저장·API·프롬프트:

| 구분 | 파일 |
|---|---|
| 새 파일 | `src/rra/adapters/photos/{__init__,file_store,intake,_intake_worker}.py`, `src/rra/application/usecases/photos.py`(올리기·정리), `src/rra/application/services/photo_mixin.py`(RunManager 의 사진 동작 — `FigureJobMixin` 처럼 섞는다), `src/rra/entrypoints/views_photos.py`, 시험 `tests/adapters/test_photo_*.py`·`tests/application/test_photo_*.py`·`tests/entrypoints/test_photos_api.py` |
| 1단계 파일(이어서) | `domain/models/photo.py`, `domain/rules/photos.py`, `domain/rules/photo_intake.py`, `entrypoints/api/schemas_photos.py`, `entrypoints/api/photo_routes.py` |
| 고칠 기존 파일 | `application/services/run_manager.py`(submit 의 사진 연결, `_store_version` 의 stale·이어받기, finalize 가 사진 파일을 렌더러에 넘김, manifest 요약), `application/usecases/generate_proposal.py`(프롬프트 구획·`settle`), `diagnose_problem.py`·`card_reuse.py`·`recommend_projects.py`·`recommend_novel.py`·`review_draft.py`(구획), `purge_runs.py`·`maintain_db.py`(삭제 연결·백업), `domain/rules/lint.py`(표시를 뗀 글로 수치 검사)·`problem_labels.py`·`versions.py`(diff), `domain/models/run.py`(요약 칸), `adapters/sources/_worker.py`(파서 등록 한 줄), `adapters/security/middleware.py`(경로별 몸통 상한), `adapters/logging/file_run_log.py`(허용목록), `adapters/fake/stores.py`, `composition.py`(`build_photo_*`·조립), `entrypoints/api/app.py`(경로 붙이기·`RunIn`), `entrypoints/views.py`(`version_payload` 에 `photos`), `entrypoints/cli.py`(`rra photos sweep`), `pyproject.toml`(import-linter 계약) |

**(나) HWPX 배치**:

| 구분 | 파일 |
|---|---|
| 새 파일 | `src/rra/adapters/rendering/hwpx_photos.py`(표식·표 만들기·설명 줄), `src/rra/adapters/rendering/photo_crop.py`(저장본 → 파생 그림), 시험 `tests/adapters/test_hwpx_photos.py`, 시험용 무늬 그림 만들기 `tests/tools/make_pattern_photo.py` |
| 고칠 기존 파일 | `adapters/rendering/hwpx.py`(`slot_values` 의 표식 줄, `render_with_figures` 의 `photos=`), `hwpx_layout.py`(`fixed_height`·접두어 둘·쪼개지지 않는 표), `hwpx_format.py`(설명 줄 판별·표 단락 가운데 정렬·`keepWithNext`), `hwpx_geometry.py`(필요하면), `tools/hwpx_layout_check.py`, 기존 시험 `tests/adapters/test_hwpx*.py` |

**(다) 웹 화면**: `web/` 아래 전부(9.5). `web/src/api/types-photos.ts` 는 0단계 것을 받아 쓰고, 모양이 모자라면 리드에게 올린다.

**겹치는 곳과 순서**:

| 파일 | 누가 | 순서 |
|---|---|---|
| `application/ports/renderer.py` | 리드(0단계) | (가)·(나) 는 고치지 않는다 |
| `adapters/rendering/hwpx.py` | (나) 만 | (가) 는 `RunManager.finalize` 에서 `photos=` 를 넘기기만 한다 — 0단계의 포트 모양으로 |
| `domain/rules/photos.py`·`domain/models/photo.py` | (가) 만 | (나)·(다) 는 읽기만. 격자 규칙을 바꿔야 하면 리드에게 — 공용 시험 표가 함께 바뀐다 |
| `tests/fixtures/photos/layout_cases.json` | (가) 만(도구로 다시 만듦) | (다) 는 읽기만 |
| `domain/rules/problem_labels.py` ↔ `web/src/lib/labels.ts` | (가) / (다) | 코드 이름은 2절에 고정 — 각자 제 파일에 |
| `config/photos.yaml` | 리드(0단계) | (나) 는 `hwpx.*` 키를 읽기만 |
| `docs/pilot-guide.md` ↔ `features/guide/content.tsx` | (다) | 함께 고친다(기존 규칙) |
| 공유 문서(`docs/openapi.json`·`status.md`·`timeline.md`·`README.md`·`CONTRIBUTING.md`) | 통합 담당 | 갈래는 조각 파일만(`docs/history/*.d/feat-site-photos*.md`) |
| `tests/fakes.py` | 리드(0단계) | 갈래가 더 필요하면 제 시험 파일 안에 둔다 |

Streamlit·CLI·MCP 진입점은 사진을 다루지 않는다(웹만). 그 진입점으로 만든 제안서는 `photos` 가 빈 목록이다.

## 11. 정한 값과 이유

| 값 | 정한 것 | 이유 |
|---|---|---|
| 보관함 정리 기간 | **72시간** | ① 의 묶음은 탭의 sessionStorage 에 있다 — 탭을 닫으면 어차피 이어 쓸 수 없다. 금요일 저녁에 올리고 월요일 아침에 이어 쓰는 경우(약 64시간)까지는 살린다. 개인정보가 찍혔을 수 있는 파일을 오래 두지 않는다 |
| 올리기 횟수 | 소유자별 **10분 30회 · 하루 200회** | 한 제안서가 8장이다. 고쳐 올리기를 넉넉히 잡아도 10분에 30장이면 충분하고, 하루 200장은 제안서 20건(사번 하루 생성 상한)분. 공용 계정은 여럿이 쓰지만 같은 값으로 시작한다(설정). 실패한 올리기도 센다 — 디코딩이 가장 비싸다 |
| 디스크 하한 | **5GB** | 이 서버의 데이터 디스크는 228GB 중 95GB 가 비어 있다(2026-12-15 확인). DB 백업 7벌·모델 파일과 같이 쓰므로, 꽉 차기 전에 사진부터 멈춘다. 사진 한 장은 저장본 기준 1MB 안팎 — 5GB 는 한참 전에 알리는 선 |
| 보관함 장수 | 소유자별 **40장** | 제안서 5건분. 72시간 정리와 함께 디스크를 묶는다 |
| 제안서 사진 파일 | **40개** | 한 버전은 8장까지지만 바꾼 사진이 이전 버전을 위해 남는다 — 다섯 번 통째로 바꿔도 되는 선 |
| 저장 품질 | JPG 88 · 긴 변 2,000px(요구) | 2,000px 는 본문 폭(153.8mm)에서 330dpi. 88 은 사진에서 눈에 띄는 손실이 없고 장당 0.4~1MB |
| 픽셀 상한 | 6,000만 | 4,800만 화소 휴대전화 사진(8064×6048)을 받되 그 이상은 압축 폭탄으로 본다. 디코딩 메모리 약 150MB < 자식 상한 1GB |
| 격리 자식 제한 | 20초 · 1GB | 4,800만 화소 HEIC 디코딩 + 줄임이 수 초(어림 — (가) 가 재서 조정) |
| 나란히 간격 / 화살표 칸 | 본문 폭의 2% / 5% | 3.1mm 간격, 7.7mm 화살표 칸(10pt "→" 가 들어간다) |
| 1장 폭 | 70%(요구) | |
| 묶음 높이 상한 | 쪽 본문 높이의 85% | 세로 사진 2×2 가 본문 폭에서 약 211mm — 그림의 45% 로는 0.5 배까지 줄어 읽을 수 없다 |
| 묶음 최소 배율 | 0.7 | 순서 5~6장의 사진 칸이 43.6mm → 30.5mm. 그 아래는 현황 사진으로 알아보기 어렵다 |
| 기본 항목 | `tech_importance`(2-가-(2)) | 양식의 "가. 연구배경 및 필요성" 은 제목이고 글 칸은 (1) 정책적 중요도 (2) 기술적 중요도 (3) 경영전략 정합성이다. (1) 은 제안자 입력만 근거이고 (3) 은 선택형이라, 현황·문제를 쓰는 (2) 가 맞다 |
| 사진 문장의 허용 글 | 설명·이름표 + **제안자 입력** + 인용 근거 | "설명에 없는 사실" 을 글자 그대로 설명만으로 좁히면 제안자가 입력에 적은 수치("연 12건")가 든 문장에 표시를 못 붙인다. 지어낸 것만 거르면 된다 |
| 앱이 표시를 붙임 | 생성·다시 쓰기 때만 | 표시는 "이 사진을 보라" 는 가리킴일 뿐 새 사실을 더하지 않는다. ④ 에서는 제안자 글을 바꾸지 않고 묻는다 |

## 12. 아직 정하지 못한 것 · 위험

1. **pillow-heif 의 라이선스** — 휠이 GPLv2(x265 포함). 서버 내부 사용·재배포 없음. **2026-12-15 소유자 결정: 그대로 쓴다**
   (`docs/third-party-licenses.md` 1절 — 앱을 외부에 나눠 줄 때는 다시 본다). 운영 설치는 `server` 묶음(`deploy/README.md` §1). 대안:
   macOS 내장 `sips`(추가 설치·GPL 없음, 다만 macOS 전용이라 CI·WSL 에서 HEIC 시험을 못 돌리고, 경로를 넘겨야 해 fd 격리 방식과
   다르다).
2. ~~run 폴더는 백업되지 않는다~~ → **해결(2026-12-15, ADR 0087)**: 백업이 run 폴더(묶음 설명·위치 기록 포함)를 사본마다
   `<stem>.runs.tar.gz` 로 함께 묶고, `rra db restore` 가 백업 하나로 DB·run 기록·사진을 함께 되살린다.
3. **묶음에서 뺀 사진의 파일**은 제안서가 지워질 때까지 남는다(이전 버전 복원을 위해). "지웠으면 바로 없어져야 한다" 면 버전 복원과
   부딪친다 — 지금은 그림과 같은 방식(남김)으로 했다.
4. **장소 판별은 어림 규칙**이다(끝말 + 일반 명사 제외). 놓치거나 잘못 거를 수 있다 — 잘못 걸러도 표시가 다른 문장으로 옮겨 붙을 뿐
   문장은 남는다. 표본이 쌓이면 낱말 목록을 설정으로 옮긴다.
5. **한/글에서의 실제 모양**을 확인할 수 없다(서버에 한/글 없음). 테두리 없는 표·쪽 나눔 금지·쪽 채우기는 XML 과 어림으로만 본다.
   3단계 확인에서 사람이 연다.
6. **공용 계정**은 한 계정을 여럿이 쓴다. 제안서와 그 사진은 지금도 같은 계정이면 서로 보인다(제안서 소유자 격리의 기존 범위). 보관함만
   id 를 알아야 보이게 했다.
7. **문제 정의 카드 캐시** — 사진 설명이 있으면 공용 캐시를 건너뛰게 했다(AI 호출이 한 번 는다). 설명만 고쳤을 때 카드를 자동으로 다시
   만들지는 않는다([다시 정리] 로 받는다).
8. **architecture 절 번호** — 지시는 §4.29 였지만 §4.29~§4.31 은 이미 있다(ADR 0081~0083). 다음 빈 번호는 §4.32 인데 A 작업도 절을
   더할 수 있다 → 통합 때 정한다. 1단계에서는 architecture.md 를 고치지 않았다.
9. **HEIC 의 색**(Display P3) → sRGB 변환은 자식에서 한다고 정했지만 실물 아이폰 사진으로 본 적은 없다.
10. `pillow-heif` 를 넣으면 Pillow 가 12 → 13 으로 오른다. 그림 밑그림·축소 코드가 그대로 도는지 (가) 가 본다.

## 13. 확인한 것과 추측한 것

**코드·파일에서 확인**: `FORM_ONLY_FIELDS`·`prompt_view`·`search_text` 의 동작, `card_request` 가 사진을 남기는 것(시험),
`RunManager.figure_action`·`_store_figures`·`_store_version`(임시 저장을 지움, stale 은 문장만 셈), `working_changes_nothing`,
run 폴더 기본 위치와 `.gitignore`, `rra db backup` 이 묶는 것, `PurgeRuns`, REST 에 제안서 삭제 경로가 없는 것, 샌드박스
(`_sandbox`·`_worker`)의 fd·환경·제한, `BodyLimitMiddleware` 64KB, `python-multipart` 가 `mcp` 의 간접 의존성인 것, 인증·CSRF·소유자
확인(`_own`), `guest_cap` 표와 시험, `render_with_figures`·`figure_marker`·`expand_paragraphs`·`_insert_figures`·`plan_figures`
(6개까지 조합 탐색), python-hwpx 의 `add_table`·`add_picture`·표 기본 `pageBreak="CELL"`·테두리 선 종류 목록, 양식 항목 키와 이름,
pillow-heif 1.9.0 휠의 라이선스 파일과 `pillow>=13` 요구, 이 서버의 디스크 여유, 수치 검사가 표시의 번호를 잡는 것.

**추측·어림(2단계에서 확인)**: 한/글이 `pageBreak="NONE"` 표를 통째로 넘기는지, 테두리 없는 테두리 모양을 직접 더했을 때의 모양,
HEIC 디코딩 시간·메모리, 저장본 크기(장당 0.4~1MB), 터치 기기 판별(`pointer: coarse`)과 iOS 의 `capture` 동작, 장소 끝말 규칙의
정확도, 운영 서버의 run 폴더 위치(운영 폴더는 읽지 않았다 — 코드의 기본값으로 판단).
