/** 예시 보기 (ADR 0130, 실제 백엔드 — 가짜 모드).
 *  - 로그인 전 홈의 [예시 보기] → 로그인 창 → 로그인하면 예시가 열린다
 *  - 네 문서 모두 "지어낸 예시" 표시, 바꾸는 단추·요청 없음, 내려가도 표시가 화면에 남는다
 *  - 예시를 봐도 내 과제에 과제가 생기지 않는다
 *  - 1280·390px 에서 가로로 넘치지 않는다
 *  RRA_EXAMPLES_SHOTS=<폴더> 이면 화면을 캡처한다(docs/history/screens). */
import { expect, test, type Page } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";
import { GUEST, expectNoRunWord, loginGuest, loginStaff } from "./helpers";
import { expectNoInternalIds } from "./helpers-text";

const SHOTS = process.env.RRA_EXAMPLES_SHOTS ?? "";
const DOCS = ["연구과제 제안서", "타당성 검토서", "연구계획서", "예상 성과(안)"];

async function shot(page: Page, name: string, fullPage = false) {
  if (!SHOTS) return;
  fs.mkdirSync(SHOTS, { recursive: true });
  await page.screenshot({ path: path.join(SHOTS, `${name}.png`), fullPage });
}

async function noOverflow(page: Page) {
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  expect(overflow, "가로 넘침").toBeLessThanOrEqual(0);
}

async function readAll(page: Page, width: number) {
  const changing: string[] = [];
  page.on("request", (r) => {
    if (r.method() !== "GET") changing.push(`${r.method()} ${r.url()}`);
  });
  const main = page.getByRole("main");
  await expect(main.getByRole("heading", { level: 1 })).toContainText("지어낸 예시");
  for (const [i, name] of DOCS.entries()) {
    await main.getByRole("tab", { name }).click();
    await expect(main.getByRole("heading", { level: 2, name: `[지어낸 예시] ${name}` })).toBeVisible();
    await noOverflow(page);
    await expectNoRunWord(page);
    await expectNoInternalIds(page);
    for (const label of [/고치기/, /저장/, /공유/, /내려받기/, /삭제|지우기/]) {
      await expect(main.getByRole("button", { name: label })).toHaveCount(0);
    }
    await shot(page, `2026-12-29-example-${i + 1}-${width}`, true);
    // 끝까지 내려도 표시가 가려지지 않는다
    await page.evaluate(() => window.scrollTo(0, document.documentElement.scrollHeight));
    const mark = main.getByTestId("example-mark");
    await expect(mark).toBeInViewport({ ratio: 1 });
    expect((await mark.boundingBox())!.height, "표시 띠가 본문을 많이 가린다").toBeLessThanOrEqual(72);
    const covered = await mark.evaluate((el) => {
      const box = el.getBoundingClientRect();
      return !el.contains(document.elementFromPoint(box.left + 24, box.top + 4));
    });
    expect(covered, "표시가 위쪽 막대에 가림").toBe(false);
    await page.evaluate(() => window.scrollTo(0, 0));
  }
  expect(changing).toEqual([]);
}

test("로그인 전 [예시 보기] → 로그인 창 → 예시, 공용 계정도 본다", async ({ page }) => {
  const asked: string[] = [];
  page.on("request", (r) => {
    if (r.url().includes("/v1/")) asked.push(r.url());
  });
  await page.goto("/");
  const link = page.getByRole("main").getByRole("link", { name: "예시 보기" });
  await expect(link).toBeVisible();
  expect(asked).toEqual([]);
  await link.click();
  const dialog = page.getByRole("dialog", { name: "로그인" });
  await expect(dialog).toBeVisible();
  await dialog.getByRole("tab", { name: "그 외 사용자(아이디·비밀번호)" }).click();
  await dialog.getByLabel("아이디", { exact: true }).fill(GUEST.id);
  await dialog.getByLabel("비밀번호", { exact: true }).fill(GUEST.password);
  await dialog.getByRole("button", { name: "로그인", exact: true }).click();
  await expect(page).toHaveURL(/\/examples$/);
  await expect(page.getByRole("heading", { level: 2, name: "[지어낸 예시] 연구과제 제안서" })).toBeVisible();
});

test("넓은 화면 — 네 문서를 읽고, 내 과제는 그대로다", async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  await loginStaff(page, "E2E-0002");
  const before = await (await page.request.get("/v1/projects")).text();
  await page.goto("/");
  const link = page.getByRole("main").getByRole("link", { name: "예시 보기" });
  await expect(link).toBeVisible();
  await shot(page, "2026-12-29-example-home-1280");
  await link.click();
  await readAll(page, 1280);
  expect(await (await page.request.get("/v1/projects")).text()).toBe(before);
  // 주소로 같은 문서가 다시 열린다
  await page.getByRole("tab", { name: "연구계획서" }).click();
  await page.reload();
  await expect(page.getByRole("heading", { level: 2, name: "[지어낸 예시] 연구계획서" })).toBeVisible();
});

test("좁은 화면(390px)", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await loginGuest(page);
  await page.goto("/");
  await noOverflow(page);
  await page.getByRole("main").getByRole("link", { name: "예시 보기" }).click();
  await readAll(page, 390);
});
