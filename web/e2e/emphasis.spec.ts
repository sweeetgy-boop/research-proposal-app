/** ADR 0074 — 본문 강조(굵은 글씨). 가짜 작성 모델은 네 항목에 `**구절**` 표시를, 기술혁신 항목에 짝이 안 맞는
 *  표시 하나를 낸다. 화면은 그 구절만 굵게 보이고, `**` 기호는 어디에도 보이지 않는다. */
import fs from "node:fs";
import path from "node:path";
import { expect, test, type Page } from "@playwright/test";
import { createRun, login, subnav, waitFiguresDone } from "./helpers";

const SHOTS = process.env.RRA_SHOTS; // 화면 기록: docs/history/screens

async function shot(page: Page, name: string) {
  if (!SHOTS) return;
  fs.mkdirSync(SHOTS, { recursive: true });
  await page.screenshot({ path: path.join(SHOTS, `2026-12-14-emphasis-${name}.png`), fullPage: false });
}

async function expectNoMarks(page: Page) {
  const text = await page.locator("body").innerText();
  const hits = text.split("\n").filter((line) => line.includes("**"));
  expect(hits, `화면에 강조 기호가 보입니다: ${hits.join(" | ")}`).toEqual([]);
}

test.describe("본문 강조 — 중요한 구절만 굵게", () => {
  test("초안 보기·직접 수정에서 구절이 굵게 보이고 기호는 보이지 않는다", async ({ page }) => {
    await login(page);
    const id = await createRun(page);

    // ③ 초안 보기 — 구절만 <strong>, 문장 글은 그대로
    const phrase = page.locator("strong", { hasText: "보수 우선순위를 산정" }).first();
    await expect(phrase).toBeVisible();
    await expect(phrase).toHaveCSS("font-weight", "700");
    await expect(page.getByText("궤도 틀림 진행 속도를 추정해 보수 우선순위를 산정함.").first()).toBeVisible();
    await expect(page.locator("strong", { hasText: "유지보수 비용을 절감" }).first()).toBeVisible();
    // 짝이 안 맞는 표시(기술혁신 측면)는 일반 글씨
    await expect(page.getByText("이력 기반 열화 예측 기술을 확보함.").first()).toBeVisible();
    await expect(page.locator("strong", { hasText: "열화 예측" })).toHaveCount(0);
    await expectNoMarks(page);
    await phrase.scrollIntoViewIfNeeded();
    await shot(page, "draft");

    // ④ 직접 수정 — 같은 구절이 굵게, 편집 칸에는 기호 없는 글
    await waitFiguresDone(page, id);
    await subnav(page, "직접 수정").click();
    await expect(page).toHaveURL(new RegExp(`/runs/${id}/edit`));
    await expect(page.locator("strong", { hasText: "보수 우선순위를 산정" }).first()).toBeVisible();
    await expectNoMarks(page);
    await shot(page, "edit");
  });
});
