/** 제안서 "예상 연구비(안)" (ADR 0115) — 가짜 모드.
 *  - 과제 폴더 "예상 연구비(안)" 패널 → [산출내역 쓰기] → 편집기: 한 자씩 쳐도 저장 요청은 없다 → 멈추면 계산 →
 *    내부인건비 "미지급", 두 금액(실제 소요예산·총계) 나란히 → 본문에 넣을 금액 고르기 → [저장] 한 번 →
 *    제안서 입력 화면의 소요예산 금액 칸에 들어가 있다
 *  - 모르는 값은 빈칸("—")이고 0 으로 바뀌지 않는다, 좁은 화면(390·360px)에서 넘치지 않는다
 *  RRA_BUDGET_SHOTS=<폴더> 이면 화면을 캡처한다(docs/history/screens). 숫자는 지어낸 것이다. */
import { expect, test, type Page } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";
import { createRun, expectNoRunWord, loginGuest, loginStaff } from "./helpers";
import { expectNoInternalIds } from "./helpers-text";

const SHOTS = process.env.RRA_BUDGET_SHOTS ?? "";

async function shot(page: Page, name: string) {
  if (!SHOTS) return;
  fs.mkdirSync(SHOTS, { recursive: true });
  await page.screenshot({ path: path.join(SHOTS, `${name}.png`), fullPage: true });
}

async function noOverflow(page: Page) {
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  expect(overflow, "가로 넘침").toBeLessThanOrEqual(0);
}

async function projectOf(page: Page, runId: string): Promise<string> {
  const r = await page.request.get(`/v1/runs/${runId}/project`);
  expect(r.ok()).toBeTruthy();
  return ((await r.json()) as { project: { id: string } }).project.id;
}

async function slowType(page: Page, label: string, text: string) {
  const box = page.getByLabel(label, { exact: true });
  await box.click();
  await box.pressSequentially(text, { delay: 15 });
}

async function openEditor(page: Page, projectId: string) {
  await page.goto(`/projects/${projectId}`);
  await expect(page.getByRole("heading", { name: "예상 연구비(안)" })).toBeVisible();
  await expect(page.getByText("아직 산출내역이 없습니다.")).toBeVisible();
  await page.getByRole("button", { name: "산출내역 쓰기" }).click();
  await expect(page).toHaveURL(/\/budget\/d-[a-z0-9]+$/);
  await expect(page.getByRole("heading", { level: 1, name: "예상 연구비(안)" })).toBeVisible();
}

test("과제 폴더 → 산출내역 → 한 자씩 입력 → 두 금액 → 본문 금액 고르기 → 저장 → 제안서의 소요예산 금액", async ({ page }) => {
  test.setTimeout(180_000);
  await loginStaff(page);
  const runId = await createRun(page);
  const projectId = await projectOf(page, runId);
  await openEditor(page, projectId);

  // 근거 한 줄(조항·개정일)과 비목 여섯 — 내부인건비에 "미지급"
  await expect(page.getByTestId("budget-basis")).toContainText("제18조 제2항·별표 5");
  await expect(page.getByTestId("budget-basis")).toContainText("최종 개정");
  await expect(page.getByTestId("badge-internal")).toHaveText("미지급");
  for (const name of ["내부인건비", "외부인건비", "연구시설·장비·재료비", "연구활동비", "위탁연구비", "과학문화활동비"]) {
    await expect(page.getByRole("group", { name: new RegExp(`^${name}`) })).toBeVisible();
  }
  await expect(page.getByTestId("budget-net")).toContainText("—"); // 아직 모른다 — 0 이 아니다
  await expect(page.getByTestId("budget-gross")).toContainText("—");
  await expect(page.getByRole("radio", { name: /실제 소요예산\(내부인건비 제외\)/ })).toBeChecked();

  // 한 자씩 쳐도 저장 요청은 나가지 않는다 — 계산 요청만(멈춘 뒤)
  const puts: string[] = [];
  const computes: string[] = [];
  page.on("request", (req) => {
    if (req.method() === "PUT" && req.url().includes("/v1/budget/")) puts.push(req.url());
    if (req.method() === "POST" && req.url().endsWith("/compute")) computes.push(req.url());
  });
  await slowType(page, "연구기간(개월)", "12");
  await page.getByRole("button", { name: "내부인건비 줄 더하기" }).click();
  await slowType(page, "내부인건비 1 구분", "책임연구원");
  await slowType(page, "내부인건비 1 대표호봉(월, 천원)", "5000");
  await slowType(page, "내부인건비 1 참여율(%)", "30");
  await page.getByRole("button", { name: "외부인건비 줄 더하기" }).click();
  await slowType(page, "외부인건비 1 구분", "공동연구원");
  await slowType(page, "외부인건비 1 대표호봉(월, 천원)", "3000");
  await slowType(page, "외부인건비 1 참여율(%)", "50");
  await page.getByRole("button", { name: "연구시설·장비·재료비 줄 더하기" }).click();
  await slowType(page, "연구시설·장비·재료비 1 품명", "진동 센서");
  await slowType(page, "연구시설·장비·재료비 1 수량", "3");
  await slowType(page, "연구시설·장비·재료비 1 단가(천원)", "1250");
  await slowType(page, "국내여비 산출근거", "현장 조사 4회");
  await slowType(page, "국내여비 금액(천원)", "1500");
  await page.getByLabel("위탁연구비 해당 없음").check();
  await page.getByRole("button", { name: "과학문화활동비 줄 더하기" }).click();
  await slowType(page, "과학문화활동비 1 내역", "성과 홍보물");
  await slowType(page, "과학문화활동비 1 금액(천원)", "1800");
  await slowType(page, "예산과목", "연구개발비");
  expect(puts).toHaveLength(0);

  // 손 계산: 내부 5,000×12×30% = 18,000 / 외부 3,000×12×50% = 18,000 / 장비 3×1,250 = 3,750 / 여비 1,500 / 과학문화 1,800
  // 실제 소요예산 = 18,000 + 3,750 + 1,500 + 0 + 1,800 = 25,050 · 총계 = 43,050 · 상한 36,000×5% = 1,800
  await expect(page.getByTestId("internal-amount-0")).toHaveText("18,000천원");
  await expect(page.getByTestId("external-amount-0")).toHaveText("18,000천원");
  await expect(page.getByTestId("equipment-amount-0")).toHaveText("3,750천원");
  await expect(page.getByTestId("budget-net")).toContainText("25,050천원");
  await expect(page.getByTestId("budget-gross")).toContainText("43,050천원");
  await expect(page.getByTestId("indirect-cap")).toContainText("1,800천원");
  await expect(page.getByTestId("budget-warnings")).toHaveCount(0); // 정확히 5% 는 통과
  const total = page.getByTestId("budget-total");
  await expect(total.getByRole("row", { name: /^내부인건비/ })).toContainText("미지급");
  expect(computes.length).toBeGreaterThan(0);
  expect(puts).toHaveLength(0);
  // 두 금액 칸이 나란히 있다
  const net = await page.getByTestId("budget-net").boundingBox();
  const gross = await page.getByTestId("budget-gross").boundingBox();
  expect(Math.abs((net?.y ?? 0) - (gross?.y ?? 99))).toBeLessThan(2);
  await expectNoRunWord(page);
  await expectNoInternalIds(page);
  await shot(page, "budget-editor");

  // 본문에 넣을 금액 — 총계를 골랐다가 실제 소요예산으로
  await page.getByRole("radio", { name: /총계\(내부인건비 포함\)/ }).check();
  await page.getByRole("radio", { name: /실제 소요예산\(내부인건비 제외\)/ }).check();
  await page.getByRole("button", { name: "저장", exact: true }).click();
  await expect(page.getByTestId("budget-saved")).toBeVisible();
  expect(puts).toHaveLength(1);
  await expect(page.getByTestId("budget-body-state")).toContainText("25,050천원이 들어가 있습니다");

  // 좁은 화면 — 넘치지 않는다
  for (const width of [390, 360]) {
    await page.setViewportSize({ width, height: 844 });
    await expect(page.getByTestId("budget-summary")).toBeVisible();
    await noOverflow(page);
    if (width === 390) await shot(page, "budget-editor-390");
  }
  await page.setViewportSize({ width: 1280, height: 900 });

  // 다시 열어도 그대로 — 그리고 제안서 입력 화면의 소요예산 칸에 들어가 있다
  await page.reload();
  await expect(page.getByLabel("내부인건비 1 대표호봉(월, 천원)")).toHaveValue("5000");
  await expect(page.getByLabel("연구시설·장비·재료비 1 금액(천원) 직접 넣기")).toHaveValue(""); // 빈칸 그대로(0 아님)
  await expect(page.getByTestId("budget-net")).toContainText("25,050천원");
  await page.goto(`/runs/${runId}/idea`);
  await page.getByText("선택 입력 (가제·제약·부서·예산)").click();
  await expect(page.getByLabel("금액(천원)")).toHaveValue("25050");
  await expect(page.getByLabel("예산과목")).toHaveValue("연구개발비");

  // 과제 폴더 — 문서 줄과 패널의 두 금액
  await page.goto(`/projects/${projectId}`);
  await expect(page.getByRole("list", { name: "문서 목록" }).getByText("연구개발비 산출내역(안)", { exact: true })).toBeVisible();
  await expect(page.getByTestId("panel-net")).toHaveText("25,050천원");
  await expect(page.getByTestId("panel-gross")).toHaveText("43,050천원");
  await expect(page.getByRole("link", { name: "산출내역 열기" })).toBeVisible();
  await expectNoRunWord(page);
  await shot(page, "budget-project-panel");
});

test("공용 계정 · 좁은 화면 — 모르는 값은 빈칸이고 0 이 되지 않는다", async ({ page }) => {
  test.setTimeout(120_000);
  await loginGuest(page);
  const runId = await createRun(page);
  const projectId = await projectOf(page, runId);
  await page.setViewportSize({ width: 390, height: 844 });
  await openEditor(page, projectId);
  await page.getByRole("button", { name: "연구시설·장비·재료비 줄 더하기" }).click();
  await slowType(page, "연구시설·장비·재료비 1 품명", "진동 센서");
  await slowType(page, "연구시설·장비·재료비 1 수량", "3"); // 단가를 모른다
  for (const name of ["내부인건비", "외부인건비", "연구활동비", "위탁연구비", "과학문화활동비"]) {
    await page.getByLabel(`${name} 해당 없음`).check();
  }
  await expect(page.getByTestId("budget-computing")).toHaveText("");
  await expect(page.getByTestId("equipment-amount-0")).toHaveText("—");
  await expect(page.getByTestId("budget-net")).toContainText("—");
  await expect(page.getByTestId("budget-gross")).toContainText("—");
  await expect(page.getByTestId("budget-net")).not.toContainText("0천원");
  await noOverflow(page);
  // 단가를 넣으면 금액이 나온다
  await slowType(page, "연구시설·장비·재료비 1 단가(천원)", "1250");
  await expect(page.getByTestId("equipment-amount-0")).toHaveText("3,750천원");
  await expect(page.getByTestId("budget-net")).toContainText("3,750천원");
  await expect(page.getByTestId("budget-gross")).toContainText("3,750천원"); // 내부인건비 '해당 없음' → 총계도 같다
  await page.getByRole("button", { name: "저장", exact: true }).click();
  await expect(page.getByTestId("budget-saved")).toBeVisible();
  await expect(page.getByTestId("budget-body-state")).toContainText("3,750천원이 들어가 있습니다");
  await page.setViewportSize({ width: 360, height: 800 });
  await noOverflow(page);
});

// ── 저장이 서로 덮지 않는다 (2026-12-24 검토) ─────────────────────────────
const REST_NONE = ["internal", "external", "equipment", "activity", "indirect"]; // 위탁연구비만 쓴다
const NONE_NAMES = ["내부인건비", "외부인건비", "연구시설·장비·재료비", "연구활동비", "과학문화활동비"];
type RunBudgetValue = { account: string; amount_thousand_krw: number | null } | null;

const saveButton = (page: Page) => page.getByRole("button", { name: "저장", exact: true });
const csrf = async (page: Page) => ({ "X-RRA-CSRF": await page.evaluate(() => sessionStorage.getItem("rra-csrf") ?? "") });

/** 앱 안에서 주소만 옮긴다(새로 읽지 않는다 — 화면의 캐시가 남는다) */
async function appGo(page: Page, url: string) {
  await page.evaluate((u) => {
    history.pushState({}, "", u);
    dispatchEvent(new PopStateEvent("popstate", { state: {} }));
  }, url);
}

async function runBudgetOf(page: Page, runId: string): Promise<RunBudgetValue> {
  const r = await page.request.get(`/v1/runs/${runId}/request`);
  return ((await r.json()) as { request: { budget: RunBudgetValue } }).request.budget;
}

/** ①에서 손으로 적은 것과 같은 저장 */
async function typeRunBudget(page: Page, runId: string, budget: RunBudgetValue) {
  const { request } = (await (await page.request.get(`/v1/runs/${runId}/request`)).json()) as { request: Record<string, unknown> };
  const r = await page.request.post(`/v1/runs/${runId}/regenerate`, { headers: await csrf(page), data: { request: { ...request, budget }, mode: "sections" } });
  expect(r.ok()).toBeTruthy();
}

async function newEstimate(page: Page, runId: string): Promise<string> {
  const r = await page.request.post("/v1/budget", { headers: await csrf(page), data: { run_id: runId } });
  expect(r.ok()).toBeTruthy();
  return ((await r.json()) as { budget: { doc_id: string } }).budget.doc_id;
}

/** 다른 창의 저장 */
async function saveElsewhere(page: Page, docId: string, version: number, total: string, more: Record<string, unknown> = {}) {
  const r = await page.request.put(`/v1/budget/${docId}`, {
    headers: await csrf(page),
    data: { base_version: version, budget: { commissioned: [{ task: "다른 창의 과업", total }], none: REST_NONE }, body_basis: "net", ...more },
  });
  expect(r.ok(), await r.text()).toBeTruthy();
}

async function fillCommissioned(page: Page, total: string) {
  for (const name of NONE_NAMES) await page.getByLabel(`${name} 해당 없음`).check();
  await page.getByRole("button", { name: "위탁연구비 줄 더하기" }).click();
  await page.getByLabel("위탁연구비 1 총액(천원)").fill(total);
  await expect(page.getByTestId("budget-net")).toContainText(`${Number(total).toLocaleString("ko-KR")}천원`);
}

test("본문 금액을 넣지 못했거나 ①에서 고쳐 어긋나면 — 고친 것이 없어도 [저장]으로 맞춘다", async ({ page }) => {
  test.setTimeout(120_000);
  await loginStaff(page);
  const runId = await createRun(page);
  // 제안서에 임시 편집이 있어 넣지 못한다
  const draft = (await (await page.request.get(`/v1/runs/${runId}/draft`)).json()) as { sections: { key: string; sentences: unknown[] }[] };
  const key = draft.sections.find((s) => s.sentences.length > 0)!.key;
  const put = await page.request.put(`/v1/runs/${runId}/draft/working`, { headers: await csrf(page), data: { sections: [{ key, sentences: [{ text: "임시로 고친 문장입니다." }] }] } });
  expect(put.ok()).toBeTruthy();
  await page.goto(`/budget/${await newEstimate(page, runId)}`);
  await fillCommissioned(page, "5000");
  await saveButton(page).click();
  await expect(page.getByTestId("budget-sync")).toContainText("다시 저장해 주십시오");
  await expect(saveButton(page)).toBeEnabled();
  expect(await runBudgetOf(page, runId)).toBeNull();
  // 임시 편집을 버린 뒤 — 안내대로 다시 저장
  expect((await page.request.delete(`/v1/runs/${runId}/draft/working`, { headers: await csrf(page) })).ok()).toBeTruthy();
  await saveButton(page).click();
  await expect(page.getByTestId("budget-sync")).toContainText("본문 소요예산에 5,000천원을 넣었습니다");
  await expect(page.getByTestId("budget-body-state")).toContainText("5,000천원이 들어가 있습니다");
  await expect(saveButton(page)).toBeDisabled();
  // ①에서 손으로 고쳤다
  await typeRunBudget(page, runId, { account: "", amount_thousand_krw: 4000 });
  await page.reload();
  await expect(page.getByTestId("budget-body-state")).toContainText("[저장]하면 산출내역 금액으로 맞춥니다");
  await saveButton(page).click();
  await expect(page.getByTestId("budget-sync")).toContainText("4,000천원에서 5,000천원으로 바꿨습니다");
  await expect(saveButton(page)).toBeDisabled();
  expect((await runBudgetOf(page, runId))?.amount_thousand_krw).toBe(5000);
});

test("저장하는 동안 친 글은 남고, 다시 들어온 화면은 다른 창의 저장을 덮지 않는다, 나갈 때 묻는다", async ({ page }) => {
  test.setTimeout(120_000);
  await loginStaff(page);
  const runId = await createRun(page);
  const docId = await newEstimate(page, runId);
  await page.goto(`/budget/${docId}`);
  await page.getByLabel("연구기간(개월)").fill("12");
  await page.route("**/v1/budget/d-*", async (route) => {
    if (route.request().method() === "PUT") await new Promise((resolve) => setTimeout(resolve, 1000));
    await route.continue();
  });
  await saveButton(page).click();
  await slowType(page, "국내여비 산출근거", "현장 조사 네 번");
  await expect(page.getByText(/저장하지 않은 고침이 있습니다/)).toBeVisible();
  await expect(saveButton(page)).toBeEnabled(); // 첫 저장이 끝났다
  await expect(page.getByLabel("국내여비 산출근거")).toHaveValue("현장 조사 네 번");
  await expect(page.getByTestId("budget-saved")).toHaveCount(0);
  await page.unrouteAll({ behavior: "wait" });
  await saveButton(page).click();
  await expect(page.getByTestId("budget-saved")).toBeVisible();
  const stored = (await (await page.request.get(`/v1/budget/${docId}`)).json()) as { budget: { version: number; input: { activity: Record<string, { basis: string }> } } };
  expect(stored.budget.input.activity.domestic_travel?.basis).toBe("현장 조사 네 번");

  // 고친 것이 있는 채 나가면 묻는다
  await page.getByLabel("예산과목").fill("버릴 과목");
  await page.getByRole("link", { name: "과제 폴더" }).first().click();
  const dialog = page.getByRole("dialog", { name: "저장하지 않고 나갈까요?" });
  await dialog.getByRole("button", { name: "계속 고치기" }).click();
  await expect(page.getByLabel("예산과목")).toHaveValue("버릴 과목");
  await page.getByRole("link", { name: "과제 폴더" }).first().click();
  await dialog.getByRole("button", { name: "저장하지 않고 나가기" }).click();
  await expect(page.getByRole("link", { name: "산출내역 열기" })).toBeVisible();

  // 그 사이 다른 창이 저장했다 — 다시 들어오면 새 값이 보이고, 저장해도 덮지 않는다
  await saveElsewhere(page, docId, stored.budget.version, "5000");
  await page.waitForTimeout(5_200); // 화면 캐시가 낡을 때까지(5초)
  await page.getByRole("link", { name: "산출내역 열기" }).click();
  await expect(page.getByLabel("위탁연구비 1 과업명")).toHaveValue("다른 창의 과업");
  await page.getByLabel("예산과목").fill("새 과목");
  await saveButton(page).click();
  await expect(page.getByTestId("budget-saved")).toBeVisible();
  const after = (await (await page.request.get(`/v1/budget/${docId}`)).json()) as { budget: { version: number; account: string; input: { commissioned: { task: string }[] } } };
  expect(after.budget.input.commissioned[0]?.task).toBe("다른 창의 과업");
  expect(after.budget.account).toBe("새 과목");

  // 열어 둔 채 다른 창이 저장했다 — 고친 화면은 409 로 막히고 고침은 남는다
  await page.getByLabel("예산과목").fill("늦은 과목");
  await saveElsewhere(page, docId, after.budget.version, "6000");
  await saveButton(page).click();
  await expect(page.getByTestId("budget-newer")).toBeVisible();
  await expect(page.getByLabel("예산과목")).toHaveValue("늦은 과목");
  await page.getByRole("button", { name: "고침을 버리고 새로 불러오기" }).click();
  await expect(page.getByLabel("위탁연구비 1 총액(천원)")).toHaveValue("6000");
});

test("① 입력 화면의 저장이 산출내역으로 바뀐 소요예산을 옛 값으로 덮지 않는다 — 한 창·두 창", async ({ page }) => {
  test.setTimeout(150_000);
  await loginStaff(page);
  const runId = await createRun(page);
  await typeRunBudget(page, runId, { account: "옛과목", amount_thousand_krw: 5 });
  const docId = await newEstimate(page, runId);
  const optional = () => page.getByText("선택 입력 (가제·제약·부서·예산)").click();
  const saveInput = async () => {
    await page.getByRole("button", { name: "입력 저장" }).click();
    const dialog = page.getByRole("dialog", { name: "바뀐 입력을 초안에 반영할까요?" });
    await expect(dialog.getByText("제안부서", { exact: true })).toBeVisible();
    await expect(dialog.getByText("소요예산", { exact: true })).toHaveCount(0); // 고치지 않은 칸이다
    await dialog.getByRole("button", { name: "입력만 저장" }).click();
    await expect(page).toHaveURL(new RegExp(`/runs/${runId}/draft$`));
  };

  // 한 창 — ①을 본 뒤 산출내역을 저장하고 ①로 돌아온다
  await page.goto(`/runs/${runId}/idea`);
  await optional();
  await expect(page.getByLabel("금액(천원)")).toHaveValue("5");
  await appGo(page, `/budget/${docId}`);
  await fillCommissioned(page, "777");
  await page.getByRole("radio", { name: /실제 소요예산/ }).check();
  await page.getByLabel("예산과목").fill("새과목");
  await saveButton(page).click();
  await expect(page.getByTestId("budget-sync")).toContainText("5천원에서 777천원으로 바꿨습니다");
  await appGo(page, `/runs/${runId}/idea`);
  await optional();
  await expect(page.getByLabel("금액(천원)")).toHaveValue("777");
  await expect(page.getByLabel("예산과목")).toHaveValue("새과목");
  await page.getByLabel("제안부서").fill("지어낸 부서");
  await saveInput();
  expect(await runBudgetOf(page, runId)).toEqual({ account: "새과목", amount_thousand_krw: 777 });

  // 두 창 — ①을 열어 둔 채 다른 창이 산출내역을 저장한다
  await page.goto(`/runs/${runId}/idea`);
  await optional();
  await expect(page.getByLabel("금액(천원)")).toHaveValue("777");
  await saveElsewhere(page, docId, 2, "888", { account: "다른과목" });
  await page.getByLabel("제안부서").fill("다른 부서");
  await saveInput();
  expect(await runBudgetOf(page, runId)).toEqual({ account: "다른과목", amount_thousand_krw: 888 });

  // 이 화면에서 고친 금액은 사용자의 값이 간다
  await page.goto(`/runs/${runId}/idea`);
  await optional();
  await page.getByLabel("금액(천원)").fill("900");
  await page.getByRole("button", { name: "입력 저장" }).click();
  const dialog = page.getByRole("dialog", { name: "바뀐 입력을 초안에 반영할까요?" });
  await expect(dialog.getByText("소요예산", { exact: true })).toBeVisible();
  await dialog.getByRole("button", { name: "입력만 저장" }).click();
  await expect(page).toHaveURL(new RegExp(`/runs/${runId}/draft$`));
  expect(await runBudgetOf(page, runId)).toEqual({ account: "다른과목", amount_thousand_krw: 900 });
});
