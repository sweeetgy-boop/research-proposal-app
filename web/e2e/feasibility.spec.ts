/** 제안서 검토 = 연구과제 타당성 검토서 (ADR 0094) — 가짜 모드.
 *  - 메뉴 "제안서 검토" 는 사번 계정에만 보인다(공용 계정에는 없음)
 *  - 검토서 만들기 → "참고 제안" 등급·4개 기준 표·중복성 표 → 칸을 한 자씩 고쳐도 [저장] 전에는 저장하지 않는다 → 한글 파일
 *  - 과제 폴더 [제출 전 자가 점검] → 등급 없음, 필수 기재사항
 *  - 좁은 화면(390px)에서 넘치지 않는다
 *  RRA_FEAS_SHOTS=<폴더> 이면 화면을 캡처한다(docs/history/screens). */
import { expect, test, type Page } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { createRun, expectNoRunWord, loginGuest, loginStaff, mainNav } from "./helpers";
import { expectNoInternalIds } from "./helpers-text";
import { expectBoxNeverCovers } from "./helpers-ratings";

const SHOTS = process.env.RRA_FEAS_SHOTS ?? "";
/** 시험 안에서 만든 가짜 제안서(tests/fakes_feasibility.proposal_hwpx — 지어낸 글) */
const FIXTURE = fileURLToPath(new URL("./fixtures/feasibility-proposal.hwpx", import.meta.url));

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

test("사번 계정 — 검토서 만들기 → 참고 제안·4개 기준 표·중복성 표 → 저장 → 한글 파일, 자가 점검은 등급 없음", async ({ page }) => {
  test.setTimeout(180_000);
  await loginStaff(page);
  const runId = await createRun(page);
  const projectId = await projectOf(page, runId);

  // 메뉴 → 제안서 검토
  await mainNav(page).getByRole("link", { name: /제안서 검토/ }).click();
  await expect(page).toHaveURL(/\/feasibility$/);
  await expect(page.getByRole("heading", { level: 1, name: "제안서 검토" })).toBeVisible();
  await page.getByLabel("검토할 제안서").selectOption(runId);
  await page.getByRole("button", { name: "검토서 만들기" }).click();
  await expect(page).toHaveURL(/\/feasibility\/d-[a-z0-9]+$/, { timeout: 60_000 });

  const grade = page.getByTestId("suggested-grade");
  await expect(grade.getByText("참고 제안")).toBeVisible();
  await expect(grade.getByLabel(/참고 제안 등급 [ABC]/)).toBeVisible();
  const criteria = page.getByTestId("feas-criteria");
  await expect(criteria.getByRole("row")).toHaveCount(5); // 머리줄 + 세칙 제14조① 4개 기준
  await expect(criteria).toContainText("연구과제 제안범위의 적정성");
  await expect(criteria).toContainText("연구결과물을 반영한 실용화 추진 여부");
  await expect(page.getByTestId("feas-overlap")).toContainText("유사과제 검색 결과");
  await expect(page.getByTestId("feas-required")).toContainText("필요한 예산");
  await expect(page.getByTestId("blank-grade")).toContainText("검토자가 확정하는 칸");
  await expectNoRunWord(page);
  await expectNoInternalIds(page);
  await shot(page, "feasibility-review");

  // 칸을 한 자씩 쳐도 저장 요청은 나가지 않는다 — [저장] 때 한 번
  const puts: string[] = [];
  page.on("request", (req) => {
    if (req.method() === "PUT" && req.url().includes("/v1/docs/")) puts.push(req.url());
  });
  const reason = page.getByLabel("사유", { exact: true });
  await reason.click();
  await reason.pressSequentially("검토자가 적은 사유", { delay: 15 });
  expect(puts).toHaveLength(0);
  await page.getByRole("button", { name: "저장", exact: true }).click();
  await expect(page.getByText("저장했습니다")).toBeVisible();
  expect(puts).toHaveLength(1);
  await page.reload();
  await expect(page.getByLabel("사유", { exact: true })).toHaveValue("검토자가 적은 사유");

  // 한글 파일 — 내려받아지고 zip(HWPX) 이다
  const downloadPromise = page.waitForEvent("download");
  await page.getByRole("button", { name: "한글 파일 내려받기" }).click();
  const download = await downloadPromise;
  expect(download.suggestedFilename()).toMatch(/\.hwpx$/);
  const file = await download.path();
  expect(fs.readFileSync(file).subarray(0, 2).toString("latin1")).toBe("PK");
  await expectBoxNeverCovers(page);

  // 좁은 화면 — 검토서가 넘치지 않는다
  await page.setViewportSize({ width: 390, height: 844 });
  await expect(page.getByTestId("feas-criteria")).toBeVisible();
  await noOverflow(page);

  // 과제 폴더 [제출 전 자가 점검] → 등급 없음
  await page.setViewportSize({ width: 1280, height: 900 });
  await page.goto(`/projects/${projectId}`);
  await page.getByRole("link", { name: "제출 전 자가 점검" }).click();
  await expect(page).toHaveURL(/\/feasibility\/self-check\?/);
  await page.getByRole("button", { name: "점검 시작" }).click();
  await expect(page).toHaveURL(/\/feasibility\/d-[a-z0-9]+$/, { timeout: 60_000 });
  await expect(page.getByText("SELF CHECK")).toBeVisible();
  await expect(page.getByTestId("feas-required")).toBeVisible();
  await expect(page.getByTestId("feas-criteria").getByRole("row")).toHaveCount(5);
  await expect(page.getByTestId("suggested-grade")).toHaveCount(0);
  await expect(page.getByText("참고 제안")).toHaveCount(0);
  expect(await page.locator("main").innerText()).not.toMatch(/[ABC]등급/);
  await expectNoRunWord(page);
  await expectNoInternalIds(page);
  await shot(page, "feasibility-self-check");
  await page.setViewportSize({ width: 390, height: 844 });
  await noOverflow(page);

  // 과제 폴더에 두 문서가 달렸다
  await page.setViewportSize({ width: 1280, height: 900 });
  await page.goto(`/projects/${projectId}`);
  const docs = page.getByRole("list", { name: "문서 목록" });
  await expect(docs.getByText("타당성 검토서", { exact: true })).toBeVisible();
  await expect(docs.getByText("자가 점검", { exact: true })).toBeVisible();
});

test("공용 계정 — 메뉴에 '제안서 검토' 가 없다", async ({ page }) => {
  await loginGuest(page);
  await expect(mainNav(page).getByRole("link", { name: /내 과제|내 제안서/ })).toBeVisible();
  await expect(mainNav(page).getByRole("link", { name: /제안서 검토/ })).toHaveCount(0);
});

test("한글 파일 올리기 → 읽은 항목 → AI 검토 → 검토서, 좁은 화면(360px)", async ({ page }) => {
  test.setTimeout(120_000);
  await loginStaff(page);
  await page.goto("/feasibility");
  await page.getByLabel("제안서 파일").setInputFiles(FIXTURE);
  await page.getByRole("button", { name: "파일 읽기" }).click();
  const preview = page.getByLabel("읽은 항목");
  await expect(preview).toContainText("시험 배수 개선 연구");
  await expect(page.getByTestId("not-found")).toContainText("전략방향");
  await page.getByRole("button", { name: "AI 검토 시작" }).click();
  await expect(page).toHaveURL(/\/feasibility\/d-[a-z0-9]+$/, { timeout: 60_000 });
  await expect(page.getByTestId("suggested-grade").getByText("참고 제안")).toBeVisible();
  const overlapRow = page.getByTestId("feas-criteria").getByRole("row").nth(2);
  await expect(overlapRow).toContainText(/확인 필요|일부 겹침|확인된 유사 과제 없음/); // 엔진 결과로만
  await expect(page.getByTestId("feas-notices")).toContainText("찾지 못한 항목");
  await expectNoRunWord(page);
  await expectNoInternalIds(page);

  await page.setViewportSize({ width: 360, height: 780 });
  await expect(page.getByTestId("feas-overlap")).toBeVisible();
  await noOverflow(page);
  await page.goto("/feasibility");
  await expect(page.getByRole("heading", { level: 1, name: "제안서 검토" })).toBeVisible();
  await noOverflow(page);
});
