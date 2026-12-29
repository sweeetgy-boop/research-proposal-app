/** 보고회 발표자료 초안 (ADR 0105) — 가짜 모드.
 *  - 과제 폴더 [보고회 발표자료 만들기] → 착수보고회 → 슬라이드 순서 = 세칙 제27조 제1항 항목 순서
 *  - 근거 항목·자리 표시·발표자 빈칸·초안 안내, 지어낸 수치 글머리는 없다
 *  - 글머리 고치기(한 자씩 쳐도 저장 요청 없음) → 근거 없는 새 수치는 거절 안내 → 고쳐 [저장] → PPTX 내려받기
 *  - 좁은 화면(390px)에서 넘치지 않는다
 *  RRA_SLIDES_SHOTS=<폴더> 이면 화면을 캡처한다(docs/history/screens). */
import { expect, test, type Page } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";
import { createRun, expectNoRunWord, loginStaff } from "./helpers";
import { expectNoInternalIds } from "./helpers-text";
import { expectBoxNeverCovers } from "./helpers-ratings";

const SHOTS = process.env.RRA_SLIDES_SHOTS ?? "";
const ARTICLE_27 = ["연구기간 및 연구범위", "연구과제 수행 방법", "연구성과에 대한 실용화 방안", "관계부서의 협조가 필요한 사항"];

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

test("과제 폴더 → 착수보고회 발표자료 → 글머리 고치기 → PPTX 내려받기", async ({ page }) => {
  test.setTimeout(180_000);
  await loginStaff(page);
  const runId = await createRun(page);
  const projectId = await projectOf(page, runId);

  await page.goto(`/projects/${projectId}`);
  await page.getByRole("link", { name: "보고회 발표자료 만들기" }).click();
  await expect(page).toHaveURL(/\/slides\/new\?project=/);
  await expect(page.getByRole("radio", { name: /착수보고회/ })).toBeChecked();
  await expect(page.getByText("세칙 제27조 제1항의 항목 순서")).toBeVisible();
  await page.getByRole("button", { name: "초안 만들기" }).click();
  await expect(page).toHaveURL(/\/slides\/d-[a-z0-9]+$/, { timeout: 60_000 });

  // 슬라이드 순서 = 세칙 제27조 제1항 항목 순서
  const list = page.getByRole("list", { name: "슬라이드 목록" });
  await expect(list.locator("h2").first()).toHaveText(ARTICLE_27[0]!); // 문서를 다 불러올 때까지
  const titles = await list.locator("h2").allInnerTexts();
  expect(titles.slice(0, 4)).toEqual(ARTICLE_27);
  await expect(page.getByTestId("draft-notice")).toHaveText("초안 — 내용을 확인한 뒤 쓰십시오");
  await expect(page.getByTestId("presenter-blank")).toContainText("발표자: 빈칸");
  await expect(page.getByTestId("slide-method")).toContainText("근거: 제안서 · 연구 방법 및 주요내용");
  await expect(page.getByTestId("slide-cooperation").getByTestId("slide-placeholder")).toContainText("직접 채워 주십시오");
  await expect(page.getByTestId("dropped-notice")).toContainText("문서에 없는 수치");
  expect(await page.locator("main").innerText()).not.toContain("37%");
  await expectNoRunWord(page);
  await expectNoInternalIds(page);
  await shot(page, "slides-kickoff");

  // 글머리 고치기 — 한 자씩 쳐도 저장 요청은 나가지 않는다
  const puts: string[] = [];
  page.on("request", (req) => {
    if (req.method() === "PUT" && req.url().includes("/v1/slides/")) puts.push(req.url());
  });
  const coop = page.getByTestId("slide-cooperation");
  await coop.getByRole("button", { name: /글머리 더하기/ }).click();
  const box = coop.getByRole("textbox").first();
  await box.click();
  await box.pressSequentially("협조 부서 12곳", { delay: 15 });
  expect(puts).toHaveLength(0);
  await expect(page.getByRole("button", { name: "PPTX 내려받기" })).toBeDisabled();
  await page.getByRole("button", { name: "저장", exact: true }).click();
  await expect(page.getByRole("alert")).toContainText("근거 문서에 없는 수치");
  expect(puts).toHaveLength(1);
  await box.fill("");
  await box.pressSequentially("시험 구간 출입 협조", { delay: 15 });
  expect(puts).toHaveLength(1);
  await page.getByRole("button", { name: "저장", exact: true }).click();
  await expect(page.getByTestId("save-note")).toHaveText("저장했습니다");
  expect(puts).toHaveLength(2);
  await page.reload();
  await expect(page.getByTestId("slide-cooperation").getByRole("textbox").first()).toHaveValue("시험 구간 출입 협조");
  await expect(page.getByTestId("slide-cooperation")).toContainText("직접 고침");

  const downloadPromise = page.waitForEvent("download");
  await page.getByRole("button", { name: "PPTX 내려받기" }).click();
  const download = await downloadPromise;
  expect(download.suggestedFilename()).toMatch(/\.pptx$/);
  const file = await download.path();
  expect(fs.readFileSync(file).subarray(0, 2).toString("latin1")).toBe("PK");
  await expectBoxNeverCovers(page);

  // 과제 폴더에 발표자료가 달린다
  await page.goto(`/projects/${projectId}`);
  await expect(page.getByText("착수보고회 발표자료").first()).toBeVisible();
});

test("좁은 화면(390px) — 편집 화면이 넘치지 않는다", async ({ page }) => {
  test.setTimeout(180_000);
  await page.setViewportSize({ width: 390, height: 844 });
  await loginStaff(page);
  const runId = await createRun(page);
  const projectId = await projectOf(page, runId);
  await page.goto(`/slides/new?project=${projectId}`);
  await page.getByRole("radio", { name: /중간보고회/ }).check();
  await page.getByRole("button", { name: "초안 만들기" }).click();
  await expect(page).toHaveURL(/\/slides\/d-[a-z0-9]+$/, { timeout: 60_000 });
  await expect(page.getByTestId("order-note")).toContainText("규정에 정한 순서 없음 — 앱의 구성");
  await expect(page.getByTestId("slide-results").getByTestId("slide-placeholder")).toContainText(
    "문서에 아직 결과가 없습니다",
  );
  await noOverflow(page);
  await expectNoRunWord(page);
  await shot(page, "slides-interim-390");
});
