# 외부 구성 요소 라이선스 기록

이 앱이 쓰는 외부 라이브러리·모델 가운데 **라이선스 조건을 따로 적어 둘 것**만 모은다. 나머지 파이썬 의존성은
`pyproject.toml`·`uv.lock` 에 있고, 대부분 MIT·BSD·Apache-2.0 이다. 새 의존성이 GPL 계열이거나 배포 조건이 붙으면
여기에 한 절을 더한다.

## 1. pillow-heif — HEIC 사진 해독 (현황 사진, ADR 0086)

| 항목 | 내용 |
|---|---|
| 쓰는 곳 | 현황 사진 올리기에서 아이폰 HEIC 사진을 JPG 로 바꿀 때. 격리 자식 프로세스(`src/rra/adapters/photos/_intake_worker.py`)에서만 불러온다 |
| 설치 | 선택 의존성 `photos` → 운영 설치 묶음 `server`(`pyproject.toml`). 운영 `.venv` 에는 1.9.0(2026-12-15 설치) |
| 소스 코드 라이선스 | BSD-3-Clause (`pillow_heif-1.9.0.dist-info/licenses/LICENSE.txt`) |
| **설치 파일(휠) 라이선스** | **GPLv2** — 함께 담긴 라이브러리 때문. libheif(LGPLv3), libde265(LGPLv3), x265(GPLv2). 출처: 휠 안의 `LICENSES_bundled.txt` |
| 결정 | **그대로 쓴다** (2026-12-15 소유자 결정) |

### 쓰는 방식과 그 근거

- **배포하지 않는다.** 이 앱은 연구원 서버(Mac mini) 한 대에서만 돌고, 프로그램 파일을 다른 사람·기관에 나눠 주지 않는다.
  사용자는 웹 브라우저로 화면만 쓰며, 받는 파일은 앱이 만든 결과물(JPG·HWPX)뿐이다 — pillow-heif 의 코드나 라이브러리는
  사용자에게 가지 않는다.
- **저장소에 담지 않는다.** 공개 저장소에는 의존성 이름(`pillow-heif>=1.0`)만 있고, 휠·라이브러리 파일은 없다. 설치할 때
  PyPI 에서 받는다.
- GPLv2 의 소스 공개 의무는 프로그램을 **배포할 때** 생긴다. 서버 안에서만 실행하는 지금 방식에는 해당하지 않는다.

### 이 결정을 다시 봐야 하는 경우

- 앱을 설치 파일·이미지·장비에 담아 **다른 기관이나 외부에 나눠 줄 때** (예: 다른 본부 서버에 복사해 주기, 설치 패키지 배포).
  그때는 GPLv2 조건(소스 제공 등)을 지키거나, 아래 대안으로 바꾼다.
- pillow-heif 가 휠 구성(라이선스)을 바꿨을 때 — 버전을 올릴 때 `LICENSES_bundled.txt` 를 다시 본다.

### 대안 (바꿔야 할 때)

- macOS 내장 `sips` 로 HEIC → JPG 변환: 추가 설치·GPL 없음. 다만 macOS 전용이라 CI·WSL 에서 HEIC 시험을 못 돌리고, 파일
  경로를 넘겨야 해 지금의 격리 방식(fd 전달)과 다르다 (계약 `docs/contracts/site-photos.md` 12절).
- HEIC 를 받지 않기: pillow-heif 를 빼면 HEIC 만 `photo_heic_unavailable`(415)로 거절하고 JPG·PNG 는 그대로 받는다
  (아이폰은 "가장 호환성 높은" 설정이면 JPG 로 찍는다).

## 2. 로컬 모델 (참고)

운영 로컬 모델 Qwen2.5-7B-Instruct-4bit, 재순위 모델 bge-reranker-v2-m3, 임베딩 multilingual-e5-base 는 모두 Apache-2.0·MIT
계열이다. 비교용으로 받아 둔 Qwen2.5-14B-Instruct-4bit 도 Apache-2.0 이다(2026-12-15 점검, 운영에는 쓰지 않음).

## 3. python-pptx · XlsxWriter — 보고회 발표자료 PPTX (C3, ADR 0105, 2026-12-21)

| 항목 | python-pptx | XlsxWriter |
|---|---|---|
| 버전 (`uv.lock`) | 1.0.2 | 3.3.7 |
| 라이선스 | MIT (`python_pptx-1.0.2.dist-info` METADATA `License: MIT`) | BSD-2-Clause (`xlsxwriter-3.3.7.dist-info` METADATA `License-Expression: BSD-2-Clause`) |
| 쓰는 곳 | 과제 폴더 [보고회 발표자료 만들기] → [PPTX 내려받기]. 어댑터 `src/rra/adapters/rendering/slides_pptx.py` 에서만 불러온다(import-linter 계약 "slides renderer never reads documents or calls AI") | 앱이 직접 쓰지 않는다 — python-pptx 의 의존성으로 함께 설치된다(`uv.lock` python-pptx `dependencies`) |
| 설치 | 선택 의존성 `render`(→ 운영 묶음 `server`), `pyproject.toml`. 운영 `.venv` 에는 2026-12-21 07:05 배포 전에 설치함(`deploy/README.md` §1 "새 의존성 python-pptx") | python-pptx 와 함께 |
| 조건 | 저작권·허가 문구 보존(MIT·BSD-2). 이 앱은 서버 안에서만 실행하고 프로그램을 배포하지 않는다 — 사용자가 받는 것은 앱이 만든 PPTX 뿐 | 같음 |

python-pptx 의 나머지 의존성(lxml·pillow·typing-extensions)은 C단계 전부터 `uv.lock` 에 있던 것이다(새로 들어온 것은 python-pptx·XlsxWriter 둘).


## 4. Tiptap · ProseMirror — 보면서 고치는 편집 화면 (K1, ADR 0133, 2026-12-30)

웹 화면(`web/`)의 편집기 라이브러리다. 직접 쓰는 것은 `@tiptap/core`·`@tiptap/pm` 둘이고 나머지는 그 의존성이다. 모두 **MIT**(각 꾸러미 `package.json`
`license`), 공식 npm 저장소에서 받은 고정 버전(`web/package-lock.json`)이다.

| 꾸러미 | 버전 | 라이선스 |
|---|---|---|
| @tiptap/core | 3.35.3 | MIT |
| @tiptap/pm | 3.35.3 | MIT |
| orderedmap | 2.1.1 | MIT |
| prosemirror-changeset | 2.5.1 | MIT |
| prosemirror-commands | 1.7.3 | MIT |
| prosemirror-dropcursor | 1.8.4 | MIT |
| prosemirror-gapcursor | 1.4.1 | MIT |
| prosemirror-history | 1.5.3 | MIT |
| prosemirror-inputrules | 1.7.0 | MIT |
| prosemirror-keymap | 1.2.3 | MIT |
| prosemirror-model | 1.26.0 | MIT |
| prosemirror-schema-list | 1.6.1 | MIT |
| prosemirror-state | 1.4.4 | MIT |
| prosemirror-tables | 1.8.5 | MIT |
| prosemirror-transform | 1.14.0 | MIT |
| prosemirror-view | 1.46.0 | MIT |
| rope-sequence | 1.3.4 | MIT |
| w3c-keyname | 2.2.8 | MIT |

- 쓰는 곳: `web/src/features/editor/` 뿐이다(eslint `no-restricted-imports`). 편집 화면을 열 때만 받는 파일에 들어가고, 첫 화면에는 없다.
- 조건: 저작권·허가 문구 보존(MIT). 브라우저로 나가는 묶음 파일에 들어간다.
- 쓰지 않는 것: Tiptap 의 유료(Pro)·클라우드·AI·함께 고치기 꾸러미. 글은 이 앱 서버로만 가고 Tiptap 회사의 서비스에 연결하지 않는다. 이런 꾸러미가 들어오거나, 버전이
  이 표와 어긋나거나, MIT 가 아닌 것이 섞이면 `web/src/features/editor/packages.test.ts` 가 실패한다 — **버전을 올릴 때 이 표를 함께 고친다.**

## 5. 정기 보고서의 PDF — Playwright·크로미움·Noto 글꼴·fontTools (ADR 0147)

| 항목 | 버전 | 라이선스 | 쓰는 곳 |
|---|---|---|---|
| playwright (파이썬) | 1.64.1 (`uv.lock`) | Apache-2.0 | 인쇄 자식 프로세스 `src/rra/adapters/printing/_print_worker.py` 에서만 |
| ↳ greenlet · pyee | 3.5.6 · 14.0.0 | MIT AND PSF-2.0 · MIT | playwright 의 의존성 |
| Chrome Headless Shell | Playwright 1.64.1 이 받는 판(1248) | BSD-3-Clause 와 함께 담긴 여러 라이선스(설치 폴더의 `LICENSE.headless_shell`) | PDF 를 찍을 때만 뜬다 |
| fontTools | 4.67.0 (`uv.lock`) | MIT | 쓰는 글자만 떼어 넣기, `tools/build_periodical_fonts.py` |
| Noto Sans KR 400·500·700·900 | google/fonts `ofl/notosanskr` | OFL-1.1 (`config/periodicals/fonts/OFL-notosanskr.txt`) | PDF·화면·도해 |
| Noto Serif KR 900 | google/fonts `ofl/notoserifkr` | OFL-1.1 (`config/periodicals/fonts/OFL-notoserifkr.txt`) | 제목·큰 숫자 |

- **저장소에 담는 것은 글꼴뿐이다.** 굵기를 고정하고 글자를 줄인 것이라 원본과 다르다. OFL 전문을 옆에 두었고, 글꼴만 따로
  팔지 않는다. Noto Sans KR 의 글꼴 정보에는 "Reserved Font Name 'Source'" 가 적혀 있다 — 이름에 Source 를 쓰지 않는다.
- PDF 에 글꼴을 넣는 것은 OFL 이 허락한다. PDF 자체는 OFL 의 대상이 아니다.
- 크로미움은 서버에 받아 두고 실행만 한다. 저장소에도, 사용자가 받는 파일에도 들어가지 않는다.

## 6. PyMuPDF — PDF 읽기

| 항목 | 내용 |
|---|---|
| 쓰는 곳 | 올린 PDF 와 공시 원문의 글 읽기(`src/rra/adapters/parsing/`·`adapters/sources/`)와 PDF 속 그림 꺼내기(`adapters/vision/`), 시험에서 만든 PDF 확인. 정기 보고서의 PDF 를 **만드는 데에는 쓰지 않는다** |
| 라이선스 | **AGPL-3.0 또는 Artifex 상용** 가운데 하나(꾸러미 METADATA "Dual Licensed") |
| 설치 | 선택 의존성 `sources`(→ 운영 묶음 `server`). 저장소에는 이름만 있다 |

- 전부터 쓰고 있었으나 이 문서에 빠져 있어 2026-12-31 에 적는다.
- AGPL 은 프로그램을 나눠 주지 않아도 **네트워크로 쓰게 하면** 그 사용자에게 소스를 받을 길을 주라고 한다(제13조). 이 앱의
  소스는 공개 저장소에 있다. 이 조건을 다 채우는지, 상용 라이선스가 필요한지는 **소유자가 아직 정하지 않았다.**
