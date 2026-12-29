/** 문서 한 줄 평가 (ADR 0131) — 가짜 모드.
 *  - 보고서를 내려받으면(파일이 먼저) 물음 상자가 뜬다 → 답하면 닫히고, 같은 문서를 다시 받아도 묻지 않는다.
 *  - 좁은 화면(390px)에서 넘치지 않고, 건너뛰어도 다시 묻지 않는다.
 *  - 관리자 화면에는 종류별 합계만(답이 적으면 "5건 미만").
 *  제목은 지어낸 것이다. RRA_RATINGS_SHOTS=<폴더> 이면 화면을 캡처한다(docs/history/screens). */
import { expect, test, type Page } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";
import { createRun, expectNoRunWord, login, loginStaff, waitFiguresDone } from "./helpers";
import { expectBoxNeverCovers } from "./helpers-ratings";
import { expectNoInternalIds } from "./helpers-text";

const SHOTS = process.env.RRA_RATINGS_SHOTS ?? "";
const STAFF = "E2E-0002";

async function shot(page: Page, name: string) {
  if (!SHOTS) return;
  fs.mkdirSync(SHOTS, { recursive: true });
  await page.screenshot({ path: path.join(SHOTS, `${name}.png`) });
}

async function noOverflow(page: Page) {
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  expect(overflow, "가로 넘침").toBeLessThanOrEqual(0);
}

/** 지어낸 과제에 글이 있는 보고서를 붙이고 과제 폴더를 연다 */
async function openReport(page: Page) {
  const headers = { "X-RRA-CSRF": await page.evaluate(() => sessionStorage.getItem("rra-csrf") ?? "") };
  const made = await page.request.post("/v1/projects", { headers, data: { title: "지어낸 한 줄 평가 시험 과제" } });
  expect(made.status()).toBe(201);
  const project = (await made.json()).project.id as string;
  await page.goto(`/projects/${project}`);
  await page.getByRole("form", { name: "보고서 붙이기" }).getByRole("radio", { name: "완료 보고서" }).check();
  await page.getByRole("form", { name: "보고서 붙이기" }).getByRole("button", { name: "보고서 붙이기" }).click();
  const list = page.getByRole("list", { name: "붙인 보고서" });
  // 빈 양식을 받을 때는 묻지 않는다 — 한 번뿐인 물음이 남아 있는지는 아래 시험이 본다
  await Promise.all([page.waitForEvent("download"), list.getByRole("button", { name: "완료 보고서 한글 파일 내려받기" }).click()]);
  await list.getByRole("button", { name: /내용 넣기·고치기/ }).click();
  const editor = list.getByRole("group", { name: /내용$/ });
  await editor.getByLabel("2. 연구목표").fill("지어낸 배수로 막힘을 영상으로 판독한다");
  await editor.getByRole("button", { name: "저장" }).click();
  await expect(editor).toHaveCount(0);
  return list.getByRole("button", { name: "완료 보고서 한글 파일 내려받기" });
}

const box = (page: Page) => page.getByTestId("rating-box");

/** 내려받고, 서버에 물은 결과를 돌려준다 */
async function downloadAndAsk(page: Page, button: ReturnType<Page["getByRole"]>): Promise<boolean> {
  const asked = page.waitForResponse((r) => r.url().endsWith("/v1/ratings/ask"));
  await Promise.all([page.waitForEvent("download"), button.click()]);
  return ((await (await asked).json()) as { ask: boolean }).ask;
}

test("내려받은 뒤 한 번만 묻는다 — 답하기, 관리자 합계", async ({ page, browser }) => {
  await loginStaff(page, STAFF);
  const button = await openReport(page);
  expect(await downloadAndAsk(page, button)).toBe(true);
  await expect(box(page).getByText("도움이 됐나요?")).toBeVisible();
  await expect(box(page).getByText("방금 받은 보고서")).toBeVisible();
  await expectNoRunWord(page);
  await expectNoInternalIds(page);
  await noOverflow(page);
  await expectBoxNeverCovers(page);
  await shot(page, "ratings-box");

  await box(page).getByRole("radio", { name: "예" }).check();
  // 덜 적은 수는 비운 것으로 보내지 않고 알린다
  const hours = box(page).getByLabel("직접 썼다면 걸렸을 시간(선택)");
  await hours.pressSequentially("1e", { delay: 20 });
  await box(page).getByRole("button", { name: "보내기" }).click();
  await expect(box(page).getByRole("alert")).toContainText("숫자로 적어 주십시오");
  await hours.press("Backspace");
  await hours.pressSequentially("6", { delay: 20 });
  const answered = page.waitForResponse((r) => r.url().endsWith("/v1/ratings/answer"));
  await box(page).getByRole("button", { name: "보내기" }).click();
  const sent = await answered;
  expect(sent.status()).toBe(200);
  expect(sent.request().postDataJSON()).toMatchObject({ choice: "good", hours: 16 });
  await expect(box(page)).toHaveCount(0);
  expect(await page.evaluate(() => document.activeElement !== document.body), "닫은 뒤 초점").toBe(true);
  expect(await downloadAndAsk(page, button)).toBe(false);
  await expect(box(page)).toHaveCount(0);

  const context = await browser.newContext({ baseURL: test.info().project.use.baseURL, locale: "ko-KR" });
  const admin = await context.newPage();
  await login(admin);
  await admin.goto("/admin?tab=ratings");
  const table = admin.getByTestId("ratings-table");
  await expect(table.getByRole("row", { name: /특허 명세서/ })).toContainText("5건 미만");
  await expect(admin.getByText("5건 모일 때마다 갱신됩니다")).toBeVisible();
  await noOverflow(admin);
  await shot(admin, "ratings-admin");
  await context.close();
});

test("좁은 화면(390px) — 건너뛰어도 다시 묻지 않는다", async ({ page }) => {
  await loginStaff(page, STAFF);
  const button = await openReport(page);
  await page.setViewportSize({ width: 390, height: 800 });
  expect(await downloadAndAsk(page, button)).toBe(true);
  await expect(box(page)).toBeInViewport({ ratio: 1 });
  await noOverflow(page);
  await shot(page, "ratings-box-390");
  await box(page).getByRole("button", { name: "건너뛰기" }).click();
  await expect(box(page)).toHaveCount(0);
  expect(await downloadAndAsk(page, button)).toBe(false);
});

test("⑥ 최종 마무리 — 제안서를 내려받은 뒤에 한 번 묻는다", async ({ page }) => {
  test.setTimeout(240_000);
  await loginStaff(page, STAFF);
  const id = await createRun(page);
  await waitFiguresDone(page, id);
  const csrf = await page.evaluate(() => sessionStorage.getItem("rra-csrf") ?? "");
  expect((await page.request.post(`/v1/runs/${id}/final-review`, { headers: { "X-RRA-CSRF": csrf }, data: {} })).status()).toBe(202);
  await expect
    .poll(async () => ((await (await page.request.get(`/v1/runs/${id}`)).json()) as { status: string }).status, { timeout: 60_000 })
    .toBe("final_reviewed");
  await page.goto(`/runs/${id}/finalize`);
  const asks: number[] = [];
  page.on("request", (r) => void (r.url().endsWith("/v1/ratings/ask") && asks.push(1)));
  const finalize = async () => {
    const file = page.waitForEvent("download");
    await page.getByRole("button", { name: "HWPX 내려받기" }).click();
    await page.getByRole("dialog").getByRole("button", { name: "그대로 진행" }).click({ timeout: 3_000 }).catch(() => undefined);
    await file;
  };
  expect(asks).toEqual([]);
  await finalize();
  await expect(box(page).getByText("방금 받은 제안서")).toBeVisible();
  await expectBoxNeverCovers(page);
  await box(page).getByRole("button", { name: "건너뛰기" }).click();
  await expect(box(page)).toHaveCount(0);
  const again = page.waitForResponse((r) => r.url().endsWith("/v1/ratings/ask"));
  await finalize();
  expect(await (await again).json()).toEqual({ ask: false });
  await expect(box(page)).toHaveCount(0);
});
