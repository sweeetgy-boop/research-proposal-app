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
