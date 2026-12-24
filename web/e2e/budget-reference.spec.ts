/** 유사과제 연구비 참고 (ADR 0118) — 가짜 모드. 직원: 범위·중간값·근거 과제, 저장하지 않은 입력은 그대로이고 금액 칸은 비어 있다.
 *  공용 계정: 사내 전용 자료가 빠져 3건보다 적다 → 범위를 내지 않는다. 좁은 화면(390·360px)에서 넘치지 않는다.
 *  RRA_BUDGET_SHOTS=<폴더> 이면 화면을 캡처한다. 과제·금액은 지어낸 것이다. */
import { expect, test, type Page } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";
import { createRun, expectNoRunWord, loginGuest, loginStaff } from "./helpers";
import { expectNoInternalIds } from "./helpers-text";

const SHOTS = process.env.RRA_BUDGET_SHOTS ?? "";

async function openEditor(page: Page) {
  const runId = await createRun(page);
  const r = await page.request.get(`/v1/runs/${runId}/project`);
  const { project } = (await r.json()) as { project: { id: string } };
  await page.goto(`/projects/${project.id}`);
  await page.getByRole("button", { name: "산출내역 쓰기" }).click();
  await expect(page.getByTestId("budget-reference")).toBeVisible();
}

async function narrow(page: Page, shot = "") {
  for (const width of [390, 360]) {
    await page.setViewportSize({ width, height: 844 });
    await expect(page.getByTestId("reference-headline")).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth), "가로 넘침").toBeLessThanOrEqual(0);
    if (width === 390 && shot) await capture(page, shot);
  }
}

async function capture(page: Page, name: string) {
  if (!SHOTS) return;
  fs.mkdirSync(SHOTS, { recursive: true });
  await page.locator('[data-budget-section="reference"]').screenshot({ path: path.join(SHOTS, `${name}.png`) });
}

test("직원 — 범위와 근거 과제를 보고, 치던 입력은 그대로 저장된다", async ({ page }) => {
  test.setTimeout(150_000);
  await loginStaff(page);
  await openEditor(page);
  const months = page.getByLabel("연구기간(개월)", { exact: true });
  await months.click();
  await months.pressSequentially("12", { delay: 15 });
  await page.getByRole("button", { name: "유사과제 연구비 찾아보기" }).click();
  await expect(page.getByTestId("reference-headline")).toHaveText("유사 과제 3건의 연구비: 최소 45,678 ~ 최대 120,000천원, 중간값 80,000천원");
  await expect(page.getByTestId("reference-items")).toContainText("선로 점검 로봇 시험 연구 (가짜)");
  await expect(page.getByTestId("reference-items")).toContainText("2,340원 — 연구비 값 확인 필요");
  await expect(page.getByTestId("reference-notes")).toContainText("뺀 과제 1건");
  await expect(page.getByTestId("budget-net")).toContainText("—"); // 금액 칸을 채우지 않는다
  await expectNoRunWord(page);
  await expectNoInternalIds(page);
  await capture(page, "budget-reference");
  // 찾는 동안 문서 버전이 올랐어도 [저장]은 충돌하지 않는다
  await expect(months).toHaveValue("12");
  await page.getByRole("button", { name: "저장", exact: true }).click();
  await expect(page.getByTestId("budget-saved")).toBeVisible();
  await page.reload();
  await expect(months).toHaveValue("12");
  await expect(page.getByRole("button", { name: "다시 찾기" })).toBeVisible();
  await narrow(page, "budget-reference-390");
});

test("공용 계정 — 3건보다 적으면 범위를 내지 않고 있는 과제만 보인다", async ({ page }) => {
  test.setTimeout(120_000);
  await loginGuest(page);
  await openEditor(page);
  await page.getByRole("button", { name: "유사과제 연구비 찾아보기" }).click();
  await expect(page.getByTestId("reference-headline")).toHaveText("참고할 과제가 3건보다 적어 범위를 내지 않습니다.");
  await expect(page.getByTestId("reference-items")).toContainText("120,000천원");
  await expect(page.getByTestId("budget-reference")).not.toContainText("중간값");
  await expect(page.getByTestId("budget-reference")).not.toContainText("역사 누수 탐지");
  await narrow(page);
});
