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

