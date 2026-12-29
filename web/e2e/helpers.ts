import { expect, type Page } from "@playwright/test";

export const TOKEN = process.env.RRA_E2E_TOKEN ?? "e2e-token-1234";
/** 가짜 모드(adapters/fake/auth.py)의 고정 계정 — e2e 전용 */
export const STAFF_NO = "E2E-0001";
export const GUEST = { id: "e2e", password: "e2e-password-1" };

/** 로그인 창 — 로그인 페이지는 따로 없다. 로그인 전 보호 화면(/new)을 열면 그 자리에 창이 뜨고,
 *  로그인하면 같은 주소(① 입력)로 이어진다. */
export async function openLoginDialog(page: Page, path = "/new") {
  await page.goto(path);
  const dialog = page.getByRole("dialog", { name: "로그인" });
  await expect(dialog).toBeVisible();
  return dialog;
}

async function submitAndExpectNew(page: Page, dialog: ReturnType<Page["getByRole"]>) {
  await dialog.getByRole("button", { name: "로그인", exact: true }).click();
  await expect(dialog).toBeHidden();
  await expect(page).toHaveURL(/\/new$/);
}

/** 관리자 토큰 로그인 — "관리자" 링크 아래 토큰 칸 */
export async function login(page: Page) {
  const dialog = await openLoginDialog(page);
  await dialog.getByRole("button", { name: "관리자" }).click();
  await dialog.getByLabel("관리자 접속 토큰").fill(TOKEN);
  await submitAndExpectNew(page, dialog);
}

export async function loginStaff(page: Page, staffNo = STAFF_NO) {
  const dialog = await openLoginDialog(page);
  await dialog.getByRole("tab", { name: "철도연구원 직원(사번)" }).click();
  await dialog.getByLabel("사번", { exact: true }).fill(staffNo);
  await submitAndExpectNew(page, dialog);
}

export async function loginGuest(page: Page, id = GUEST.id, password = GUEST.password) {
  const dialog = await openLoginDialog(page);
  await dialog.getByRole("tab", { name: "그 외 사용자(아이디·비밀번호)" }).click();
  await dialog.getByLabel("아이디", { exact: true }).fill(id);
  await dialog.getByLabel("비밀번호", { exact: true }).fill(password);
  await submitAndExpectNew(page, dialog);
}

/** 왼쪽 사이드바 주 메뉴 (좁은 화면에서는 접는 메뉴를 먼저 연다) */
export function mainNav(page: Page) {
  return page.getByRole("navigation", { name: "주 메뉴", exact: true });
}

/** 자료 검색 화면 열기 — 사이드바 항목은 없고 위쪽 통합 검색에서 연다 (통합 검색이 바뀌면 여기 한 곳만 고친다) */
/** 자료 검색 화면 — 위쪽 통합 검색에 적고 [자료 전체 결과 보기] (사이드바에는 자료 검색 메뉴가 없다) */
export async function openSourceSearch(page: Page, q = "궤도") {
  const box = page.getByRole("combobox", { name: "제안서·자료 통합 검색" });
  await box.fill(q);
  await page.getByRole("listbox", { name: "통합 검색 결과" }).getByRole("option", { name: "자료 전체 결과 보기" }).click();
  await expect(page).toHaveURL(/\/search\?/);
}

/** ① 입력 방식을 상세(4칸)로 — 기본은 간편 입력 */
export async function detailMode(page: Page) {
  const radio = page.getByRole("radio", { name: "상세 입력(4칸)" });
  if (!(await radio.isChecked())) await radio.check({ force: true });
  await expect(page.getByLabel(/현재 상황·문제/)).toBeVisible();
}

export async function fillIdea(page: Page, suffix = "") {
  await detailMode(page);
  await page.getByLabel(/현재 상황·문제/).fill(`궤도 틀림이 반복 발생함${suffix}`);
  await page.getByLabel(/발생 원인/).fill("다짐 효과가 오래 가지 않음");
  await page.getByLabel(/현행 대응의 한계/).fill("주기적 보수로는 진행 속도를 반영하지 못함");
  await page.getByLabel(/해결 목표/).fill("검측 이력 기반 보수 우선순위 산정");
}

/** ① 정책 근거 추천 팝업 (ADR 0052) */
export function policyPopup(page: Page) {
  return page.getByRole("dialog", { name: "정책 근거 추천" });
}

/** ① [다음: 유사과제 확인] — 정책 근거가 비어 있으면 먼저 뜨는 정책 근거 추천 팝업은 [나중에 넣기] 로 넘긴다 */
export async function goPrecheck(page: Page, button = page.getByRole("button", { name: "유사과제 확인" })) {
  await button.click();
  const popup = policyPopup(page);
  await expect(popup.or(page.getByRole("heading", { name: /유사과제 확인/ }).first())).toBeVisible();
  if (await popup.isVisible()) await popup.getByRole("button", { name: "나중에 넣기" }).click();
  // 갓 뜬 서버의 첫 확인은 재순위 모델을 읽느라 10초를 넘길 수 있다(화면은 "유사과제를 찾는 중입니다")
  await expect(page).toHaveURL(/\/new\/precheck$/, { timeout: 60_000 });
}

/** 그림 백그라운드 작업(ADR 0045)이 끝날 때까지 기다린다 — 가짜 그림은 장마다 RRA_FAKE_FIGURE_DELAY 초라,
 *  그림 도착 시점에 따라 ④ "변경 n건"(그림 추가)·저장 창(변경 없음 ↔ 이미 vN 까지 저장)·버전 번호가 달라진다.
 *  ④ 이후를 시험하는 흐름은 ④ 에 들어가기 전에 부른다(CI 처럼 느린 곳에서도 같은 상태). 끝나면 done·failed, 그림이 꺼졌으면 null. */
export async function waitFiguresDone(page: Page, runId: string, timeout = 60_000) {
  await expect
    .poll(
      async () => {
        const r = await page.request.get(`/v1/runs/${runId}`);
        if (!r.ok()) return `http ${r.status()}`;
        const body = (await r.json()) as { figures_status?: string | null };
        return body.figures_status ?? "none";
      },
      { timeout, intervals: [500, 1000, 1000] },
    )
    .toMatch(/^(done|failed|none)$/);
}

/** ①→②→③ 을 지나 run 이 drafted 가 될 때까지. run id 를 돌려준다. */
export async function createRun(page: Page): Promise<string> {
  await fillIdea(page);
  await goPrecheck(page);
  await page.getByRole("button", { name: /다음: 선행연구 브리핑/ }).click();
  await expect(page).toHaveURL(/\/new\/brief$/);
  await page.getByRole("button", { name: /다음: 보강 질문/ }).click();
  await expect(page).toHaveURL(/\/new\/clarify$/);
  await page.getByRole("button", { name: /초안 생성 시작|답하고 생성 시작/ }).click();
  await expect(page).toHaveURL(/\/runs\/[0-9a-f-]+(\/draft)?$/, { timeout: 30_000 });
  await expect(page.getByRole("heading", { name: "초안 본문" })).toBeVisible({ timeout: 30_000 });
  const m = /\/runs\/([0-9a-f-]+)/.exec(page.url());
  return m![1]!;
}

/** run 하위 메뉴(진행·초안 보기·직접 수정·버전·비교·최종 검토·최종 마무리) 링크 */
export function subnav(page: Page, name: string) {
  return page.getByRole("navigation", { name: "제안서 화면 메뉴" }).getByRole("link", { name });
}

/** 항목 25 — 보이는 화면 글자에 "run" 낱말이 없다 (대소문자 무시, 낱말 단위). 숨은 속성·주소는 보지 않는다
 *  (innerText 는 보이는 글자만). 작성 번호(숫자-영문 해시)는 낱말 "run" 이 아니다. */
export async function expectNoRunWord(page: Page) {
  const text = await page.locator("body").innerText();
  const hits = text.split("\n").filter((line) => /(^|[^A-Za-z0-9_-])run([^A-Za-z0-9_-]|$)/i.test(line));
  expect(hits, `화면에 "run" 이 보입니다: ${hits.join(" | ")}`).toEqual([]);
}
