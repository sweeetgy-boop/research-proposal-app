/** 예상 성과 추천 (ADR 0097) — 가짜 모드.
 *  - 과제 폴더 패널 [예상 성과(안) 받기] → 특허·논문 목록·나온 곳·비슷한 기존 건·차이점·"확인된 유사 건 없음" → 둘 고르기
 *    (클릭만으로는 저장 요청이 없다) → [고른 것 저장] → 연구계획서로 이어 쓰기 → 계획서 화면 패널 [기대효과·활용방안에 넣기]
 *    → 계획서 기대효과 칸에 그 둘만
 *  - ② 유사과제 확인 화면에도 패널이 보이고, 받은 것·고른 것은 새로 고쳐도 남는다(같은 입력)
 *  - 좁은 화면(390px)에서 넘치지 않는다
 *  RRA_OUTCOMES_SHOTS=<폴더> 이면 화면을 캡처한다(docs/history/screens). */
import { expect, test, type Page } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";
import { createRun, expectNoRunWord, fillIdea, goPrecheck, loginStaff } from "./helpers";
import { expectNoInternalIds } from "./helpers-text";

const SHOTS = process.env.RRA_OUTCOMES_SHOTS ?? "";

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

/** 후보 한 줄의 제목(「…」 안) */
async function titleOf(row: ReturnType<Page["locator"]>): Promise<string> {
  const text = (await row.locator("p").first().innerText()).trim();
  return /「(.+)」/.exec(text)![1]!;
}

test("과제 폴더에서 받기 → 둘 고르기 → 연구계획서에 넣기 → 기대효과 칸에 그 둘만", async ({ page }) => {
  test.setTimeout(180_000);
  await loginStaff(page);
  const runId = await createRun(page);
  const projectId = await projectOf(page, runId);

  await page.goto(`/projects/${projectId}`);
  const panel = page.locator('[data-panel="outcomes"]');
  await expect(panel.getByRole("heading", { name: "예상 성과(안)", exact: true })).toBeVisible();
  await panel.getByRole("button", { name: "예상 성과(안) 받기" }).click();
  const patents = panel.getByTestId("outcomes-patent");
  const papers = panel.getByTestId("outcomes-paper");
  await expect(patents.getByRole("heading", { name: /특허 — 예상 성과\(안\)/ })).toBeVisible({ timeout: 60_000 });
  await expect(papers.getByRole("heading", { name: /논문 — 예상 성과\(안\)/ })).toBeVisible();
  await expect(patents.getByTestId("outcome-row").first()).toContainText("나온 곳:");
  await expect(papers.getByTestId("outcome-row").first()).toContainText("비슷한 기존 건");
  await expect(papers.getByTestId("outcome-row").first()).toContainText("차이점");
  await expect(panel.getByTestId("no-similar").first()).toContainText("확인된 유사 건 없음");
  await expect(panel).toContainText("뺀 후보");
  await expect(panel).not.toContainText(/점수|확률/);
  await expectNoRunWord(page);
  await expectNoInternalIds(page);
  await shot(page, "outcomes-project-panel");

  // 둘 고르기 — 확인란을 눌러도 저장 요청은 없다, [고른 것 저장] 때 한 번
  const puts: string[] = [];
  page.on("request", (req) => {
    if (req.method() === "PUT" && req.url().includes("/v1/outcomes/")) puts.push(req.url());
  });
  const pickA = patents.getByTestId("outcome-row").first();
  const pickB = papers.getByTestId("outcome-row").first();
  const skip = patents.getByTestId("outcome-row").nth(1);
  const [titleA, titleB, titleSkip] = [await titleOf(pickA), await titleOf(pickB), await titleOf(skip)];
  await pickA.getByRole("checkbox").check();
  await pickB.getByRole("checkbox").check();
  expect(puts).toHaveLength(0);
  await panel.getByRole("button", { name: "고른 것 저장" }).click();
  await expect(panel.getByText("고른 것 2건")).toBeVisible();
  await expect.poll(() => puts.length).toBe(1);

  // 연구계획서로 이어 쓰기 → 계획서 화면 패널에서 넣기
  await page.getByRole("link", { name: "연구계획서로 이어 쓰기" }).click();
  await page.getByRole("button", { name: "이어 쓰기 시작" }).click();
  await expect(page).toHaveURL(/\/plans\/d-[a-z0-9]+$/, { timeout: 60_000 });
  const planPanel = page.getByTestId("plan-outcomes");
  await expect(planPanel.getByRole("heading", { name: "예상 성과(안)", exact: true })).toBeVisible();
  await expect(planPanel.getByText("고른 것 2건")).toBeVisible();
  const effect = page.getByLabel("기술적 측면", { exact: true });
  await expect(effect).not.toHaveValue(/예상 성과\(안\)/);
  // 계획서에 저장하지 않은 고침이 있으면 [넣기] 를 막는다([저장] 때 넣은 줄이 덮이지 않게)
  const applyBtn = planPanel.getByRole("button", { name: "기대효과·활용방안에 넣기" });
  const other = page.getByLabel("기타", { exact: true });
  await other.click();
  await other.pressSequentially(" 시험 메모", { delay: 15 });
  await expect(applyBtn).toBeDisabled();
  await expect(planPanel.getByTestId("outcomes-save-plan-first")).toContainText("계획서를 먼저 저장해 주십시오");
  await page.getByRole("button", { name: "저장", exact: true }).click();
  await expect(page.getByText("저장했습니다", { exact: true })).toBeVisible();
  await expect(applyBtn).toBeEnabled();
  await applyBtn.click();
  await expect(page.getByText("고른 예상 성과(안)를 기대효과·활용방안 칸에 넣었습니다.").first()).toBeVisible();
  await expect(effect).toHaveValue(new RegExp(`예상 성과\\(안\\): 특허 「${titleA}」`));
  await expect(effect).toHaveValue(new RegExp(`예상 성과\\(안\\): 논문 「${titleB}」`));
  const value = await effect.inputValue();
  expect(value.split("\n").filter((l) => l.startsWith("예상 성과(안)"))).toHaveLength(2);
  expect(value).not.toContain(titleSkip);
  await expect(page.getByLabel("성과확산 방안", { exact: true })).toHaveValue(/출원 검토/);
  await expectNoRunWord(page);
  await expectNoInternalIds(page);
  await shot(page, "outcomes-plan-panel");
  // 넣은 뒤 다른 칸을 고쳐 다시 [저장] 해도 넣은 줄은 남는다
  await other.pressSequentially(" 둘째", { delay: 15 });
  await page.getByRole("button", { name: "저장", exact: true }).click();
  await expect(page.getByText("저장했습니다", { exact: true })).toBeVisible();
  await expect(effect).toHaveValue(new RegExp(`「${titleA}」`));
  // 새로 고쳐도 저장돼 있다
  await page.reload();
  await expect(page.getByLabel("기술적 측면", { exact: true })).toHaveValue(new RegExp(`「${titleA}」`));
  await expect(page.getByLabel("기술적 측면", { exact: true })).toHaveValue(new RegExp(`「${titleB}」`));

  await page.setViewportSize({ width: 390, height: 844 });
  await expect(page.getByTestId("plan-outcomes")).toBeVisible();
  await noOverflow(page);
  await page.goto(`/projects/${projectId}`);
  await expect(page.locator('[data-panel="outcomes"]').getByTestId("outcomes-card")).toBeVisible();
  await noOverflow(page);
});

test("② 유사과제 확인 화면에도 패널 — 받은 것·고른 것은 새로 고쳐도 남는다", async ({ page }) => {
  test.setTimeout(120_000);
  await loginStaff(page);
  await page.goto("/new");
  await fillIdea(page, " 예상 성과 시험");
  // 한 자씩 쳐도 이 기능은 아무 요청도 보내지 않는다(받기는 단추로만)
  const asked: string[] = [];
  page.on("request", (req) => {
    if (req.url().includes("/v1/outcomes")) asked.push(req.url());
  });
  const goal = page.getByLabel(/해결 목표/);
  await goal.click();
  await goal.pressSequentially(" 자동화", { delay: 15 });
  expect(asked).toHaveLength(0);
  await goPrecheck(page);
  const panel = page.locator('[data-panel="outcomes"]');
  await expect(panel.getByRole("heading", { name: "예상 성과(안)", exact: true })).toBeVisible({ timeout: 30_000 });
  expect(asked).toHaveLength(0);
  await panel.getByRole("button", { name: "예상 성과(안) 받기" }).click();
  const rows = panel.getByTestId("outcome-row");
  await expect(rows.first()).toBeVisible({ timeout: 60_000 });
  await rows.first().getByRole("checkbox").check();
  await panel.getByRole("button", { name: "고른 것 저장" }).click();
  await expect(panel.getByRole("button", { name: "고른 것 저장" })).toBeDisabled();
  await expect(panel).toContainText("연구계획서 화면의 '예상 성과(안)'");
  await expectNoRunWord(page);
  await expectNoInternalIds(page);
  await shot(page, "outcomes-precheck-panel");
  await page.reload();
  const again = page.locator('[data-panel="outcomes"]');
  await expect(again.getByTestId("outcome-row").first().getByRole("checkbox")).toBeChecked({ timeout: 30_000 });
  await expect(again.getByRole("button", { name: "예상 성과(안) 다시 받기" })).toBeVisible();
  await page.setViewportSize({ width: 390, height: 844 });
  await expect(again.getByTestId("outcomes-card")).toBeVisible();
  await noOverflow(page);
});
