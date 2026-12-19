# feat/menu-registry (2026-12-19) 전달 사항 — A2 메뉴 개편 + 웹 기능 등록 틀 (ADR 0091)

## 전달한 것
- **기능 등록 틀** `web/src/app/` — `feature.ts`(manifest 타입), `registry.ts`(모으기·메뉴 자리와 묶음·충돌 검사·고르는 순수 함수),
  `useFeatures.ts`(`useMenu`·`useServerFeatures`·`useDocKinds`·`useProjectActions`·`useAdminTabs`·`useGlobalButtons`·`useTopBarItems`),
  `access.tsx`(`Guard`·사번 계정 전용/관리자 전용/꺼진 기능 안내), `routes.tsx`·`FeatureScreen.tsx`(등록된 화면 → 라우트),
  `menuCollapse.ts`(묶음 접힘, localStorage `rra-menu-collapsed`), `crumbTitle.ts`(`useCrumbTitle`), `RegistryProvider.tsx`(시험에서 가짜 기능 주입).
- **메뉴** `components/frame/Sidebar.tsx` — 묶음 머리글(글자 = 이동, 옆 단추 = 접기·펴기 `aria-expanded`), 자리 순서대로 항목, 공통 메뉴는 아래쪽.
  좁은 화면 접는 메뉴(`MobileMenu`)는 같은 `Sidebar` 를 그린다. 자리 기본 아이콘 `frame/menuIcons.ts`.
- **지금 있는 화면의 manifest** — `features/idea/feature.tsx`(새 제안서, 메뉴만), `features/runs/feature.tsx`(내 제안서: 메뉴·건수·`/runs`),
  `features/guide/feature.tsx`(`/guide`, 로그인 없이), `features/sources/feature.tsx`(`/sources`).
  `App.tsx` 에는 제안서 작성 흐름(`/new…`, `/runs/:id/…`)·홈·자료 검색만 남고, 나머지는 `featureRoutes(registry.routes)` 한 줄(서버 스위치는 화면마다 `FeatureScreen` 이 읽는다).
- **경로 표시** `frame/crumbs.ts` — 등록된 화면은 "묶음 › 그 기능의 메뉴 › 화면", 제안서 안의 목록 칸은 `projects` 자리를 차지한 메뉴를 따른다.
  홈 이름은 "연구작업실"(붙여 씀).
- **서버 스위치** — `HealthOut.features`(`api/types.ts`)를 읽는다. 지금 서버 응답에는 없다 → 전부 켜짐. `/healthz` 호출 수는 그대로(같은 캐시 키).
- **e2e 포트** — `RRA_E2E_PORT`(기본 8010)는 이미 있었다. 설정 파일 설명과 README 에 "worktree 마다 다른 포트" 를 적었다. 다른 곳에 박힌 포트는 없다.

## 지금 보이는 메뉴 (이 PR 만 합친 상태)
연구작업실(새 제안서 · 내 제안서 n건) / 공통(작성 가이드 · 자료 현황). 연구정보실 묶음·제안서 검토·문서 다듬기·특허 문서·오류·건의는
그 기능의 `feature.tsx` 가 들어오면 보인다.

## 시험
- vitest 471 → 508(+37): `src/app/registry.test.ts`(13)·`menu.test.tsx`(11)·`access.test.tsx`(13) — 가짜 manifest 주입. `frame.test.tsx` 는 새 메뉴에 맞춤.
- e2e +6: `e2e/menu.spec.ts`(넓은 화면 3 + 390px 1), `e2e/mobile-layout.spec.ts`(390·360px 접는 메뉴 각 1). `frame.spec.ts` 는 "연구작업실" 표기에 맞춤,
  `keyboard.spec.ts` 는 제안서 0건일 때 통합 검색 창의 같은 글자와 겹치던 찾기를 본문으로 좁힘(따로 돌려도 통과).
- 캡처: `docs/history/screens/2026-12-19-menu-desktop.png`·`2026-12-19-menu-mobile.png`(가짜 모드).

## 다음 작업이 알아 둘 것
- **과제 폴더(A3)** — "내 제안서 → 내 과제": `features/runs/feature.tsx` 의 `menu` 를 지우고 `/runs` 를 `/projects` 로 넘기는 화면으로 바꾼다.
  `features/projects/feature.tsx` 가 `slot: "projects"`(`/projects`, "내 과제")를 차지한다. 과제 폴더 화면은 `useDocKinds()`·`useProjectActions(project)` 를 읽고,
  `DocRef`·`ProjectRef`(`app/feature.ts`)를 실제 응답 타입에 맞춰 넓힌다. 제안서(`proposal`) 문서 종류는 A3 가 `docKinds` 로 등록한다.
- **서버(A3)** — `/healthz` 에 `features: {<기능 이름>: boolean}` 를 더하면 웹이 바로 따른다(웹 변경 없음). 이름은 manifest `id` 와 같게.
- **관리자 화면(A4)** — `/admin` 은 `auth: "admin"` 으로 등록하고 탭은 `useAdminTabs()`. 알림 종은 `topBarItems`.
- 작성 가이드 화면(`features/guide/content.tsx`)과 `docs/pilot-guide.md` 의 메뉴 설명("연구 작업실", "내 제안서")은 고치지 않았다 — 마무리 단계에서 한 번에.

- **`App.tsx` 에 `/healthz` 를 읽는 훅을 두지 말 것** — `App` 이 응답마다 다시 그려지면 나눠 받는 첫 화면이 일찍 나타나, 옛 `/login` 주소가
  홈으로 넘어가는 시점이 약 330ms → 30ms 로 당겨진다(`e2e/globalsearch.spec.ts` "로그인 전에는…" 이 그 시점에 기대고 있어 CI 에서 깨졌다).
  서버 스위치는 `FeatureScreen`·메뉴가 읽는다.

## 남은 것·확인하지 못한 것
- `e2e/globalsearch.spec.ts` "로그인 전에는 결과를 열지 않고…" 는 `/login` 을 연 직후 주소가 아직 `/login` 인 것을 확인한다 — 주소는 곧 `/` 로 바뀌므로
  시점에 기대는 시험이다(이 PR 은 종전 시점을 유지해 통과시켰고 시험은 고치지 않았다). 기계가 바쁘면 깨질 수 있다.
- `e2e/keyboard.spec.ts` "Esc 로 대화상자 닫기" 는 종전부터 늘 건너뛴다(작성 번호 링크를 찾는 조건이 지금 목록 모양과 맞지 않는다) — 고치지 않았다.
- 연구정보실 묶음과 사번 계정 전용 항목이 실제 브라우저에서 보이는 모습은 e2e 로 보지 못했다(그 자리를 차지한 기능이 아직 없다) — 단위 시험(jsdom)만.
- 묶음이 둘 다 차고 공통 메뉴 셋이 다 보일 때의 세로 길이는 계산만 했다(항목 높이 36px 기준 720px 화면에 들어감, 넘치면 메뉴 안에서 스크롤).
- 스마트폰 실물은 보지 않았다(Playwright 390·360px 만).
