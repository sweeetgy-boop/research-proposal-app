/** 연구동향보고서 (ADR 0100) — 가짜 모드(가짜 AI·시드 문서).
 *  - 메뉴 "연구정보실 › 연구동향보고서" 가 보이고 누르면 /trends
 *  - 주제를 한 자씩 쳐도 요청하지 않는다 → [보고서 만들기] → 보고서 화면: 맨 위 안내, 구획 6개, 문장 끝 출처 번호, 출처 목록
 *  - 출처 번호를 지운 문장은 저장되지 않는다
 *  - 한글 파일 내려받기(zip — mimetype 이 맨 앞)
 *  - 좁은 화면(390px)에서 목록·보고서·고치기 편집기가 넘치지 않는다, 화면에 내부 번호·"run" 없음
 *  RRA_TRENDS_SHOTS=<폴더> 이면 화면을 캡처한다(docs/history/screens). */
import { expect, test, type Page } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";
import { expectNoRunWord, loginStaff, mainNav } from "./helpers";
import { expectNoInternalIds } from "./helpers-text";
import { expectBoxNeverCovers } from "./helpers-ratings";

const SHOTS = process.env.RRA_TRENDS_SHOTS ?? "";
const TOPIC = "궤도 틀림 자동 감지";
const PARTS = ["1. 요약", "2. 국내외 연구 동향", "3. 주요 특허", "4. 사내 관련 과제", "5. 시사점", "6. 출처 목록"];

async function shot(page: Page, name: string) {
  if (!SHOTS) return;
  fs.mkdirSync(SHOTS, { recursive: true });
  await page.screenshot({ path: path.join(SHOTS, `${name}.png`), fullPage: true });
}

async function noOverflow(page: Page) {
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  expect(overflow, "가로 넘침").toBeLessThanOrEqual(0);
}

/** 주제를 사람이 치듯 한 자씩 — 치는 동안 AI 요청이 나가지 않는 것을 함께 본다 */
async function makeReport(page: Page, topic = TOPIC) {
  const posts: string[] = [];
  page.on("request", (req) => {
    if (req.method() === "POST" && req.url().includes("/v1/trends/")) posts.push(req.url());
  });
  const form = page.getByRole("form", { name: "새 연구동향보고서" });
  await form.getByLabel("주제").pressSequentially(topic, { delay: 30 });
  await form.getByLabel("키워드 (선택)").pressSequentially("궤도", { delay: 30 });
  expect(posts, "치는 동안 요청하지 않는다").toEqual([]);
  await form.getByRole("button", { name: "보고서 만들기" }).click();
  await expect(page.getByRole("heading", { level: 1, name: topic })).toBeVisible({ timeout: 30_000 });
  expect(posts.filter((u) => u.endsWith("/v1/trends/ai/report"))).toHaveLength(1);
  await expect(page).toHaveURL(/\/trends\/d-[0-9a-f]{12}$/);
}

test.describe("넓은 화면", () => {
  test.use({ viewport: { width: 1280, height: 900 } });

  test("메뉴 연구정보실 › 연구동향보고서 → 주제 입력 → 구획 6개·출처 번호·출처 목록 → 한글 파일", async ({ page }) => {
    await loginStaff(page);
    const nav = mainNav(page);
    await expect(nav.getByRole("link", { name: "연구정보실" })).toBeVisible();
    await nav.getByRole("link", { name: "연구동향보고서" }).click();
    await expect(page).toHaveURL(/\/trends$/);
    await expect(page.getByRole("heading", { level: 1, name: "연구동향보고서" })).toBeVisible();
    await shot(page, "trends-list");

    await makeReport(page);
    const notice = page.getByRole("status", { name: "이 보고서의 자료" });
    await expect(notice).toContainText("요청한 시점(");
    await expect(notice).toContainText("찾은 자료로 만든 초안입니다.");
    await expect(notice).toContainText("자료원별 건수:");
    await expect(notice).toContainText("근거를 확인하지 못해 뺀 문장 3개"); // 가짜 AI 가 섞은 세 문장
    await expect(page.getByRole("heading", { level: 2 })).toHaveText(PARTS);
    // 문장 끝 출처 번호 → 출처 목록
    const foreign = page.getByTestId("trend-section-foreign");
    await expect(foreign.getByRole("link", { name: /^\[\d+\]$/ }).first()).toBeVisible();
    await expect(page.getByTestId("trend-section-patents")).toContainText("확인된 자료 없음");
    const sources = page.getByRole("list", { name: "출처 목록" });
    await expect(sources.getByRole("listitem")).not.toHaveCount(0);
    await expect(sources.getByRole("listitem").first()).toContainText("[1]");
    await expectNoInternalIds(page);
    await expectNoRunWord(page);
    await shot(page, "trends-report");

    // 출처 번호를 지운 문장은 저장되지 않는다
    await page.getByRole("button", { name: "국외 연구 고치기" }).click();
    const editor = page.getByRole("group", { name: "국외 연구 고치기" });
    await editor.getByLabel("국외 연구 문장 1 출처 번호").fill("");
    await expect(editor.getByRole("alert")).toContainText("출처 번호가 없는 문장은 저장할 수 없습니다");
    await expect(editor.getByRole("button", { name: "저장" })).toBeDisabled();
    await editor.getByLabel("국외 연구 문장 1 출처 번호").pressSequentially("1", { delay: 30 });
    await editor.getByLabel("국외 연구 문장 1", { exact: true }).fill("고친 국외 연구 문장이다.");
    await editor.getByRole("button", { name: "저장" }).click();
    await expect(page.getByTestId("trend-section-foreign")).toContainText("고친 국외 연구 문장이다.[1]");

    // 한글 파일
    const [download] = await Promise.all([page.waitForEvent("download"), page.getByRole("button", { name: "한글 파일 내려받기" }).click()]);
    expect(download.suggestedFilename()).toMatch(/\.hwpx$/);
    const file = await download.path();
    const head = fs.readFileSync(file).subarray(0, 40).toString("latin1");
    expect(head.startsWith("PK")).toBe(true);
    expect(head).toContain("mimetype");
    await expectBoxNeverCovers(page);

    // 내 보고서 목록에 남는다
    await nav.getByRole("link", { name: "연구동향보고서" }).click();
    await expect(page.getByRole("list", { name: "내 보고서 목록" }).getByRole("link", { name: TOPIC })).toBeVisible();
  });
});

test.describe("좁은 화면 (390px)", () => {
  test.use({ viewport: { width: 390, height: 844 } });

  test("목록·보고서가 넘치지 않는다", async ({ page }) => {
    await loginStaff(page);
    await page.goto("/trends");
    await expect(page.getByRole("heading", { level: 1, name: "연구동향보고서" })).toBeVisible();
    await noOverflow(page);
    await makeReport(page, "선로 배수 자동 감지 방법");
    await expect(page.getByRole("heading", { level: 2 })).toHaveText(PARTS);
    await noOverflow(page);
    // 좁은 화면에서도 고치기 편집기가 넘치지 않고, 출처 번호가 없으면 저장되지 않는다
    await page.getByRole("button", { name: "국외 연구 고치기" }).click();
    const editor = page.getByRole("group", { name: "국외 연구 고치기" });
    await expect(editor).toBeVisible();
    await noOverflow(page);
    const numbers = editor.getByLabel("국외 연구 문장 1 출처 번호");
    await numbers.fill("");
    await expect(editor.getByRole("button", { name: "저장" })).toBeDisabled();
    await numbers.pressSequentially("1", { delay: 30 });
    const text = editor.getByLabel("국외 연구 문장 1", { exact: true });
    await text.fill("");
    await text.pressSequentially("좁은 화면에서 고친 문장이다.", { delay: 10 });
    await editor.getByRole("button", { name: "저장" }).click();
    await expect(page.getByTestId("trend-section-foreign")).toContainText("좁은 화면에서 고친 문장이다.[1]");
    await noOverflow(page);
    await expectNoInternalIds(page);
    await expectNoRunWord(page);
    await shot(page, "trends-report-390");
  });
});
