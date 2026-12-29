/** 연구계획서 이어 쓰기 + 평가 기준 자가 점검 (ADR 0095) — 가짜 모드.
 *  - 과제 폴더 [연구계획서로 이어 쓰기] → 계획서 화면(선행연구는 유사과제 검색 결과·서명 칸 빈칸·연도별 목표 안내)
 *  - 연구개발비 표에 한 자씩 입력해도 저장 요청은 없다 → [합계 계산] → 합계·5% 경고 → [저장] → 한글 파일
 *  - [평가 기준으로 자가 점검] → 10개 항목 "참고" 점수·확정 칸 없음
 *  - 좁은 화면(390px)에서 넘치지 않는다
 *  RRA_PLANS_SHOTS=<폴더> 이면 화면을 캡처한다(docs/history/screens). */
import { expect, test, type Page } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";
import { createRun, expectNoRunWord, loginGuest, loginStaff } from "./helpers";
import { expectNoInternalIds } from "./helpers-text";
import { expectBoxNeverCovers } from "./helpers-ratings";

const SHOTS = process.env.RRA_PLANS_SHOTS ?? "";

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

async function slowType(page: Page, label: string | RegExp, text: string) {
  const box = page.getByLabel(label, { exact: typeof label === "string" });
  await box.click();
  await box.pressSequentially(text, { delay: 15 });
}

test("과제 폴더 → 연구계획서로 이어 쓰기 → 연구개발비 표 → 저장·한글 파일 → 평가 기준 자가 점검", async ({ page }) => {
  test.setTimeout(180_000);
  await loginStaff(page);
  const runId = await createRun(page);
  const projectId = await projectOf(page, runId);

  await page.goto(`/projects/${projectId}`);
  await page.getByRole("link", { name: "연구계획서로 이어 쓰기" }).click();
  await expect(page).toHaveURL(/\/plans\/new\?/);
  await page.getByRole("button", { name: "이어 쓰기 시작" }).click();
  await expect(page).toHaveURL(/\/plans\/d-[a-z0-9]+$/, { timeout: 60_000 });

  await expect(page.getByTestId("plan-overlap")).toContainText("유사과제 검색 결과");
  await expect(page.getByTestId("sign-blank")).toContainText("서명하는 칸");
  await expect(page.getByTestId("goal-hints")).toContainText("정량 목표 수치를 넣어 주십시오");
  await expect(page.getByLabel("연구과제명")).not.toHaveValue(/연구$/); // 양식에 "연구"가 인쇄돼 있다
  await expect(page.getByLabel("제출자 직·성명")).toHaveCount(0);
  await expectNoRunWord(page);
  await expectNoInternalIds(page);
  await shot(page, "plans-research-plan");

  // 연구개발비 — 한 자씩 쳐도 저장 요청은 나가지 않는다
  const puts: string[] = [];
  page.on("request", (req) => {
    if (req.method() === "PUT" && req.url().includes("/v1/docs/")) puts.push(req.url());
  });
  const budget = page.getByTestId("plan-budget");
  await slowType(page, "당해연도 연구기간(개월)", "12");
  await budget.getByRole("button", { name: "내부인건비 줄 더하기" }).click();
  await slowType(page, "내부인건비 1 대표호봉(월)", "5000");
  await slowType(page, "내부인건비 1 참여율(%)", "50");
  const indirect = budget.getByRole("group", { name: "과학문화활동비" });
  await indirect.getByRole("button", { name: "줄 더하기" }).click();
  await slowType(page, "과학문화활동비 1 내역", "성과 홍보물");
  await slowType(page, "과학문화활동비 1 금액", "2000");
  for (const name of ["외부인건비 해당 없음", "연구시설·장비·재료비 해당 없음", "위탁연구비 해당 없음", "연구활동비 해당 없음"]) {
    await budget.getByLabel(name).check();
  }
  expect(puts).toHaveLength(0);
  await budget.getByRole("button", { name: "합계 계산" }).click();
  const total = page.getByTestId("budget-total");
  // 손 계산: 5,000 × 12 × 50% = 30,000 / 상한 30,000 × 5% = 1,500 < 2,000 → 경고 / 총계 32,000
  await expect(total.getByRole("row", { name: /내부인건비/ })).toContainText("30,000천원");
  await expect(total.getByRole("row", { name: /총계/ })).toContainText("32,000천원");
  await expect(page.getByTestId("indirect-cap")).toContainText("1,500천원");
  await expect(page.getByTestId("budget-warnings")).toContainText("5%");
  expect(puts).toHaveLength(0);
  await page.getByRole("button", { name: "저장", exact: true }).click();
  await expect(page.getByText("저장했습니다")).toBeVisible();
  expect(puts).toHaveLength(1);
  await page.reload();
  await expect(page.getByLabel("내부인건비 1 대표호봉(월)")).toHaveValue("5000");

  const downloadPromise = page.waitForEvent("download");
  await page.getByRole("button", { name: "한글 파일 내려받기" }).click();
  const file = await (await downloadPromise).path();
  expect(fs.readFileSync(file).subarray(0, 2).toString("latin1")).toBe("PK");
  await expectBoxNeverCovers(page);

  await page.setViewportSize({ width: 390, height: 844 });
  await expect(page.getByTestId("plan-budget")).toBeVisible();
  await noOverflow(page);

  // 평가 기준으로 자가 점검 — 과제 폴더 단추
  await page.setViewportSize({ width: 1280, height: 900 });
  await page.goto(`/projects/${projectId}`);
  await page.getByRole("link", { name: "평가 기준으로 자가 점검" }).click();
  await expect(page).toHaveURL(/\/plans\/d-[a-z0-9]+\/self-eval$/);
  await page.getByRole("button", { name: "점검 시작" }).click();
  await expect(page).toHaveURL(/\/plans\/d-[a-z0-9]+$/, { timeout: 60_000 });
  const table = page.getByTestId("eval-table");
  await expect(table.getByRole("row")).toHaveCount(11); // 머리줄 + 평가 항목 10개
  await expect(table).toContainText(/참고 \d+ \/ 10/);
  await expect(page.getByTestId("eval-total")).toContainText("참고 합계");
  await expect(page.getByTestId("eval-blank")).toContainText("보안등급 칸은 비워 둡니다");
  expect(await page.locator("main").innerText()).not.toMatch(/선정입니다|보류입니다|선정 가능/);
  await expectNoRunWord(page);
  await expectNoInternalIds(page);
  await shot(page, "plans-self-eval");
  await Promise.all([page.waitForEvent("download"), page.getByRole("button", { name: "한글 파일 내려받기" }).click()]);
  await expectBoxNeverCovers(page);
  await page.setViewportSize({ width: 390, height: 844 });
  await noOverflow(page);

  await page.setViewportSize({ width: 1280, height: 900 });
  await page.goto(`/projects/${projectId}`);
  const docs = page.getByRole("list", { name: "문서 목록" });
  await expect(docs.getByText("연구계획서", { exact: true })).toBeVisible();
  await expect(docs.getByText("평가 기준 자가 점검", { exact: true })).toBeVisible();
});

test("공용 계정도 자기 제안서를 이어 쓴다", async ({ page }) => {
  test.setTimeout(120_000);
  await loginGuest(page);
  const runId = await createRun(page);
  const projectId = await projectOf(page, runId);
  await page.goto(`/projects/${projectId}`);
  await page.getByRole("link", { name: "연구계획서로 이어 쓰기" }).click();
  await page.getByRole("button", { name: "이어 쓰기 시작" }).click();
  await expect(page).toHaveURL(/\/plans\/d-[a-z0-9]+$/, { timeout: 60_000 });
  await expect(page.getByTestId("plan-budget")).toBeVisible();
  await page.setViewportSize({ width: 390, height: 844 });
  await noOverflow(page);
});
