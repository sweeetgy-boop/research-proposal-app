/** 문서 다듬기 (ADR 0099) — 가짜 모드.
 *  메뉴 "문서 다듬기" → 내 제안서 한글 파일 올리기 → 항목별 비교(문제 표시) → 보완 초안 받기(지어낸 수치 문장은 빠진다)
 *  → 한 항목 받아들이기·한 항목 직접 고치기(한 자씩 쳐도 [이 글로 저장] 전에는 저장하지 않는다) → 한글 파일 내려받기,
 *  좁은 화면(390px)에서 넘치지 않는다. RRA_REFINE_SHOTS=<폴더> 이면 화면을 캡처한다(docs/history/screens). */
import { expect, test, type Page } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { expectNoRunWord, loginGuest, loginStaff, mainNav } from "./helpers";
import { expectNoInternalIds } from "./helpers-text";
import { expectBoxNeverCovers } from "./helpers-ratings";

const SHOTS = process.env.RRA_REFINE_SHOTS ?? "";
/** 시험 안에서 만든 가짜 제안서(tests/fakes_refine.refine_hwpx — 지어낸 글, 일부러 문제를 넣었다) */
const FIXTURE = fileURLToPath(
  new URL("./fixtures/refine-proposal.hwpx", import.meta.url),
);

async function shot(page: Page, name: string) {
  if (!SHOTS) return;
  fs.mkdirSync(SHOTS, { recursive: true });
  await page.screenshot({
    path: path.join(SHOTS, `${name}.png`),
    fullPage: true,
  });
}

async function noOverflow(page: Page) {
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - window.innerWidth,
  );
  expect(overflow, "가로 넘침").toBeLessThanOrEqual(0);
}

test("올리기 → 항목별 비교 → 보완 초안 → 받아들이기·직접 고치기 → 한글 파일, 390px", async ({
  page,
}) => {
  test.setTimeout(120_000);
  await loginStaff(page);
  await mainNav(page)
    .getByRole("link", { name: /문서 다듬기/ })
    .click();
  await expect(page).toHaveURL(/\/refine$/);
  await expect(
    page.getByRole("heading", { level: 1, name: "문서 다듬기" }),
  ).toBeVisible();
  await page.getByLabel("제안서 파일").setInputFiles(FIXTURE);
  await page.getByRole("button", { name: "파일 올리고 점검하기" }).click();
  await expect(page).toHaveURL(/\/refine\/d-[a-z0-9]+$/, { timeout: 60_000 });

  // 문제 표시 — 빠진 항목(안내만, 칸은 빈칸)·근거 부족·형식 문제
  await expect(page.getByTestId("refine-counts")).toContainText("빠진 항목");
  const method = page.getByTestId("item-method");
  await expect(method).toContainText("빠진 항목");
  await expect(method).toContainText("이 항목에 들어갈 내용");
  await expect(page.getByTestId("item-tech_importance")).toContainText(
    "근거 부족",
  );
  await expect(page.getByTestId("item-task_type")).toContainText(
    "하나만 골라야",
  );
  await expect(page.getByTestId("refine-required")).toContainText("연구방법");

  // 보완 초안 — 문제 항목만, 원문에 없는 수치 문장은 빠진다
  await page.getByRole("button", { name: "보완 초안 받기" }).click();
  await expect(page.getByTestId("draft-status")).toContainText(
    "1개는 뺐습니다",
    { timeout: 60_000 },
  );
  const objective = page.getByTestId("item-objective");
  await expect(objective.getByTestId("draft")).toContainText(
    "배수 상태를 미리 알아내는 방법을 개발함.",
  );
  await expect(page.locator("main")).not.toContainText("50% 줄어들");
  await expect(
    method.getByRole("button", { name: "받아들이기" }),
  ).toBeDisabled();
  await expectNoRunWord(page);
  await expectNoInternalIds(page);
  await shot(page, "refine-compare");

  // 한 항목 받아들이기
  await objective.getByRole("button", { name: "받아들이기" }).click();
  await expect(objective.getByTestId("decision")).toHaveText("받아들임");

  // 한 항목 직접 고치기 — 한 자씩 쳐도 저장 요청은 [이 글로 저장] 때 한 번
  const puts: string[] = [];
  page.on("request", (req) => {
    if (req.method() === "PUT" && req.url().includes("/v1/refine/"))
      puts.push(req.url());
  });
  await method.getByRole("button", { name: "직접 고치기" }).click();
  const field = page.getByLabel("연구 방법 및 주요내용 — 직접 고친 글");
  await field.click();
  await field.pressSequentially("현장 조사 뒤 시험 구간에 센서를 둠.", {
    delay: 15,
  });
  expect(puts).toHaveLength(0);
  await page.getByRole("button", { name: "이 글로 저장" }).click();
  await expect(method.getByTestId("decision")).toHaveText("직접 고침");
  expect(puts).toHaveLength(1);
  await page.reload();
  await expect(page.getByTestId("item-method")).toContainText(
    "현장 조사 뒤 시험 구간에 센서를 둠.",
  );
  await expect(
    page.getByTestId("item-objective").getByTestId("decision"),
  ).toHaveText("받아들임");

  // 한글 파일 — 내려받아지고 zip(HWPX) 이다
  const downloadPromise = page.waitForEvent("download");
  await page.getByRole("button", { name: "한글 파일 내려받기" }).click();
  const download = await downloadPromise;
  expect(download.suggestedFilename()).toMatch(/\.hwpx$/);
  const file = await download.path();
  expect(fs.readFileSync(file).subarray(0, 2).toString("latin1")).toBe("PK");
  await expectBoxNeverCovers(page);

  // 좁은 화면 — 비교 화면·목록이 넘치지 않는다
  await page.setViewportSize({ width: 390, height: 844 });
  await expect(page.getByTestId("item-objective")).toBeVisible();
  await noOverflow(page);
  await shot(page, "refine-compare-390");
  await page.goto("/refine");
  await expect(
    page.getByRole("list", { name: "내 다듬는 문서" }),
  ).toContainText("받아들임 1");
  await noOverflow(page);
});

test("공용 계정도 메뉴에 '문서 다듬기' 가 보인다", async ({ page }) => {
  await loginGuest(page);
  await expect(
    mainNav(page).getByRole("link", { name: /문서 다듬기/ }),
  ).toBeVisible();
});
