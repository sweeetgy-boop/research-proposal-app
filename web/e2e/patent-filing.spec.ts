/** [특허 출원 완료] 표시 (ADR 0104 덧붙임 — E1) — 가짜 모드. 과제 폴더(특허 문서가 없는 과제)에서 패널의
 *  [특허 출원 완료로 표시] → 확인 창("출원 완료로 표시하면 홍보문에서 출원 전 주의가 사라집니다.") → 켜짐 → 새로 고쳐도 남음
 *  → [출원 완료 표시 끄기] → 꺼짐. 화면에 내부 번호·"run" 없음, 390px·360px 넘침 없음.
 *  RRA_FILING_SHOTS=<폴더> 이면 화면을 캡처한다(docs/history/screens). */
import { expect, test, type Page } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";
import { expectNoRunWord, loginStaff } from "./helpers";
import { expectNoInternalIds } from "./helpers-text";

const SHOTS = process.env.RRA_FILING_SHOTS ?? "";
const CONFIRM = "출원 완료로 표시하면 홍보문에서 출원 전 주의가 사라집니다.";

async function shot(page: Page, name: string) {
  if (!SHOTS) return;
  fs.mkdirSync(SHOTS, { recursive: true });
  await page.getByTestId("patent-filing-panel").evaluate((el) => el.scrollIntoView({ block: "center" }));
  await page.screenshot({ path: path.join(SHOTS, `${name}.png`) });
}

async function noOverflow(page: Page) {
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  expect(overflow, "가로 넘침").toBeLessThanOrEqual(0);
}

async function newProject(page: Page, title: string) {
  await page.goto("/projects");
  await page.getByRole("button", { name: "새 과제" }).click();
  const form = page.getByRole("form", { name: "새 과제 만들기" });
  await form.getByLabel("과제 제목").pressSequentially(title, { delay: 5 });
  await form.getByRole("button", { name: "과제 만들기" }).click();
  await expect(page.getByRole("heading", { level: 1, name: title })).toBeVisible();
}

test.afterEach(async ({ page }) => {
  await page.unrouteAll({ behavior: "ignoreErrors" });
});

for (const width of [1280, 390, 360]) {
  test(`과제 폴더에서 출원 완료 표시를 켜고(확인 창) 새로 고쳐도 남고 끄면 꺼진다 — ${width}px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 });
    await page.goto("/");
    await loginStaff(page);
    await newProject(page, `지어낸 출원 표시 과제 ${width}`);

    const panel = page.getByTestId("patent-filing-panel");
    await expect(panel.getByRole("heading", { name: "특허 출원 완료 표시" })).toBeVisible();
    const state = panel.getByTestId("patent-filing-state");
    await expect(state).toHaveText("출원 완료 표시 없음");
    await expect(panel.getByText(/출원 전 기술 세부 내용 공개 주의/)).toBeVisible();
    await noOverflow(page);
    if (width === 1280) await shot(page, "2026-12-21-patent-filing-off");

    // 켜기 — 확인 창, 취소하면 그대로
    await panel.getByRole("button", { name: "특허 출원 완료로 표시" }).click();
    let dialog = page.getByRole("dialog", { name: "특허 출원 완료로 표시할까요?" });
    await expect(dialog).toContainText(CONFIRM);
    await noOverflow(page);
    if (width === 390) await shot(page, "2026-12-21-patent-filing-confirm-390");
    await dialog.getByRole("button", { name: "취소" }).click();
    await expect(dialog).toBeHidden();
    await expect(state).toHaveText("출원 완료 표시 없음");

    await panel.getByRole("button", { name: "특허 출원 완료로 표시" }).click();
    dialog = page.getByRole("dialog", { name: "특허 출원 완료로 표시할까요?" });
    const saved = page.waitForResponse((r) => /\/v1\/patents\/projects\/[^/]+\/filing$/.test(r.url()) && r.request().method() === "PUT");
    await dialog.getByRole("button", { name: "표시하기" }).click();
    expect((await saved).status()).toBe(200);
    await expect(state).toHaveText(/^출원 완료로 표시함 · \d{4}\. \d{1,2}\. \d{1,2}\.$/);
    await expect(panel.getByText(/출원 전 기술 세부 내용 공개 주의/)).toHaveCount(0);

    // 새로 고쳐도 남는다
    await page.reload();
    await expect(page.getByTestId("patent-filing-state")).toHaveText(/^출원 완료로 표시함 · /);
    await noOverflow(page);
    await expectNoRunWord(page);
    await expectNoInternalIds(page);

    // 끄기 — 바로
    await page.getByTestId("patent-filing-panel").getByRole("button", { name: "출원 완료 표시 끄기" }).click();
    await expect(page.getByTestId("patent-filing-state")).toHaveText("출원 완료 표시 없음");
    await page.reload();
    await expect(page.getByTestId("patent-filing-state")).toHaveText("출원 완료 표시 없음");
  });
}
