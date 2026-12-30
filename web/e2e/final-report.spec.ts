/** 연구보고서(최종보고서) 만들기 (ADR 0140) — 가짜 AI, 스위치를 켠 설정 사본의 서버(`editor-server.mjs`).
 *  - 과제 폴더 → 올리기(여럿·스캔본 거절) → 목차 고치기 → 쓰기 → 닫았다 다시 열기 → 숫자 고르기 → 원문 → 한글 파일
 *  - 끊긴 뒤 [이어서 쓰기], 멈추기, 공유받은 사람(출처 글만), 공용 계정
 *  자료는 그때 만든 지어낸 보고서다. RRA_REPORT_SHOTS=<폴더> 이면 화면을 캡처한다. */
import { expect, test, type Browser, type Page } from "@playwright/test";
import { execFileSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { expectNoRunWord, login, loginGuest, loginStaff } from "./helpers";
import { expectBoxNeverCovers } from "./helpers-ratings";
import { expectNoInternalIds } from "./helpers-text";

const SHOTS = process.env.RRA_REPORT_SHOTS ?? "";
const ROOT = path.resolve(import.meta.dirname, "../..");
const files = fs.mkdtempSync(path.join(os.tmpdir(), "rra-report-e2e-"));
const sample = (name: string) => path.join(files, name);
const WRITING = { timeout: 90_000 };

test.beforeAll(() => {
  const python = path.join(path.dirname(path.resolve(ROOT, process.env.RRA_BIN ?? ".venv/bin/rra")), "python");
  execFileSync(python, [path.join(import.meta.dirname, "final-report-files.py"), files], { cwd: ROOT });
});
test.afterAll(() => fs.rmSync(files, { recursive: true, force: true }));

async function shot(page: Page, name: string) {
  if (!SHOTS) return;
  fs.mkdirSync(SHOTS, { recursive: true });
  await page.screenshot({ path: path.join(SHOTS, `${name}.png`), fullPage: true });
}
async function clean(page: Page) {
  await expectNoRunWord(page);
  await expectNoInternalIds(page);
  const text = await page.locator("main").innerText();
  expect(text).not.toMatch(/표절|gemini|carbon|argon|\{\{|\bsrc\d|외부 AI/i);
}
async function fits(page: Page, widths = [1280, 390, 360]) {
  const before = page.viewportSize()!;
  for (const width of widths) {
    await page.setViewportSize({ width, height: 800 });
    expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth), `${width}px 가로 넘침`).toBeLessThanOrEqual(0);
  }
  await page.setViewportSize(before);
}
const headers = async (page: Page) => ({ "X-RRA-CSRF": await page.evaluate(() => sessionStorage.getItem("rra-csrf") ?? "") });
const api = (docId: string) => `/v1/final-reports/${docId}`;
type View = { version: number; outline_ready: boolean; number_conflicts: { id: string; item: string; chosen: string | null; applied: boolean; sides: { value: string }[] }[]; numbers_pending: number; object_notices: { id: string; text: string }[]; title_notices: { id: string; value: string }[] };
const viewOf = async (page: Page, docId: string) => ((await (await page.request.get(api(docId))).json()) as { final_report: View }).final_report;

/** 과제 폴더에서 화면으로 시작한다 */
async function begin(page: Page): Promise<string> {
  const made = await page.request.post("/v1/projects", { headers: await headers(page), data: { title: "지어낸 보고서 시험 과제" } });
  expect(made.status()).toBe(201);
  const { project } = (await made.json()) as { project: { id: string } };
  await page.goto(`/projects/${project.id}`);
  const panel = page.getByTestId("final-report-panel");
  await expect(panel).toContainText("별지 제6호");
  await expect(panel.getByLabel("보고서 제목")).toHaveValue("지어낸 보고서 시험 과제");
  await panel.getByRole("button", { name: "연구보고서(최종보고서) 만들기" }).click();
  await expect(page).toHaveURL(/\/final-reports\/d-[a-z0-9]+$/);
  return page.url().split("/").pop()!;
}
async function upload(page: Page, names: string[]) {
  // 주소가 먼저 바뀌고 화면은 조각 파일을 받은 뒤 바뀐다 — 그 사이 과제 폴더의 파일 칸(보고서 올리기)에 넣지 않게 이 화면의 자리에서 찾는다
  await page.getByTestId("drop-zone").locator("input[type=file]").setInputFiles(names.map(sample));
  await expect(page.getByRole("list", { name: "올린 자료" }).locator(":scope > li")).toHaveCount(names.filter((n) => !n.startsWith("scan")).length, { timeout: 60_000 });
}
async function propose(page: Page) {
  await page.getByRole("button", { name: "AI에게 목차 제안받기" }).click();
  await expect(page.getByRole("list", { name: "목차" })).toBeVisible({ timeout: 60_000 });
}
const jobText = (page: Page) => page.getByTestId("job").getByRole("status");
/** 화면을 거치지 않고 다 쓴 보고서를 만든다 */
async function written(page: Page): Promise<string> {
  const docId = await begin(page);
  await upload(page, ["sample-a.hwpx", "sample-b.docx"]);
  await propose(page);
  await page.getByRole("button", { name: "이 목차로 쓰기" }).click();
  await expect(jobText(page)).toHaveText("끝났습니다", WRITING);
  return docId;
}

test("올리기 → 목차 → 쓰기 → 닫았다 다시 열기 → 숫자 고르기 → 원문 → 한글 파일", async ({ page, context }) => {
  test.setTimeout(240_000);
  await loginStaff(page, "E2E-0002");
  const docId = await begin(page);

  // 1. 여러 파일 — 스캔본은 까닭을 말하고 나머지는 그대로 읽는다
  await upload(page, ["sample-a.hwpx", "scan.docx", "sample-b.docx"]);
  await expect(page.getByRole("list", { name: "올리는 파일" })).toContainText("스캔본");
  await expect(page.getByRole("list", { name: "올린 자료" })).toContainText("sample-a.hwpx");
  await shot(page, "1-sources");
  await page.getByRole("button", { name: "목록에서 지우기 — scan.docx" }).click();

  // 2. 목차 — 제안받아 고친다. 누르기 전에는 쓰지 않는다
  await propose(page);
  const outline = page.getByTestId("step-outline");
  await expect(outline.getByLabel("장 이름 1")).toHaveAttribute("readonly");
  await outline.getByLabel("장 이름 2").fill("고친 장 이름");
  await shot(page, "2-outline");
  await fits(page);
  await clean(page);
  expect((await viewOf(page, docId)).outline_ready).toBe(false);
  await outline.getByRole("button", { name: "이 목차로 쓰기" }).click();

  // 3. 쓰는 동안 — 창을 닫아도 서버가 이어 쓰고, 다시 열면 이어 보인다
  await expect(jobText(page)).toContainText("쓰는 중");
  await expect(page.getByRole("progressbar", { name: "연구보고서 쓰기 진행률" })).toBeVisible();
  await expect(page.getByText("화면을 닫아도 계속 씁니다")).toBeVisible();
  await expect(page.locator("input[type=file]")).toBeDisabled();
  await shot(page, "3-writing");
  await fits(page);
  const url = page.url();
  await page.close();
  const again = await context.newPage();
  await loginStaff(again, "E2E-0002"); // 새 창은 다시 로그인한다(앱의 기존 동작)
  await again.goto(url);
  await expect(jobText(again)).toContainText(/쓰는 중|끝났습니다/);
  await expect(jobText(again)).toHaveText("끝났습니다", WRITING);
  await expect(again.getByRole("progressbar", { name: "연구보고서 쓰기 진행률" })).toHaveAttribute("aria-valuenow", "100");
  await expect(again.getByRole("list", { name: "장마다의 상태" })).toContainText("고친 장 이름");

  // 4. 확인할 숫자 — 고르지 않은 채로 있고, 고른 것만 본문에 들어간다
  const numbers = again.getByTestId("check-numbers");
  await expect(numbers.getByRole("radio").first()).toBeVisible();
  expect(await numbers.getByRole("radio", { checked: true }).count()).toBe(0);
  await expect(numbers.getByRole("button", { name: "고른 숫자로 다시 쓰기" })).toBeDisabled();
  await expect(numbers).toContainText(/첫째 자료\) \d+쪽/);
  await expect(numbers).toContainText(/둘째 자료\) \d+쪽/);
  await shot(again, "4-checks");
  const conflict = (await viewOf(again, docId)).number_conflicts[0]!;
  const pick = conflict.sides[1]!.value;
  const radio = numbers.locator(`#number-${conflict.id}`).getByRole("radio", { name: pick, exact: true });
  // 화살표로 옮기는 동안에는 저장하지 않는다. Enter 로 정한다
  let puts = 0;
  again.on("request", (r) => void (r.method() === "PUT" && (puts += 1)));
  await numbers.locator(`#number-${conflict.id}`).getByRole("radio").first().focus();
  await again.keyboard.press("Space");
  await again.keyboard.press("ArrowDown");
  await expect(radio).toBeChecked();
  await expect(numbers).toContainText("아직 정하지 않았습니다.");
  expect(puts).toBe(0);
  await again.keyboard.press("Enter");
  await expect(again.locator(`#number-${conflict.id}`)).toBeFocused();
  await expect(radio).toBeChecked();
  await expect(numbers).toContainText(/다시 쓰거나 살펴볼 문단 \d+곳/);
  await numbers.getByRole("button", { name: "고른 숫자로 다시 쓰기" }).click();
  await expect.poll(async () => (await viewOf(again, docId)).number_conflicts[0]!.applied, WRITING).toBe(true);
  await expect(numbers).toContainText("본문에 들어갔습니다.", WRITING);
  // 다시 쓰기가 고치지 않는 표·그림과 제목 — 서버가 센 것이 그대로 보인다
  const now = await viewOf(again, docId);
  expect(now.object_notices.length).toBeGreaterThan(0);
  const outside = numbers.getByTestId("outside-text");
  for (const n of now.object_notices) await expect(outside).toContainText(n.text);
  await outside.getByRole("button").first().click();
  const table = again.locator(`[id="b-${now.object_notices[0]!.id}"]`);
  await expect(table).toBeFocused();
  await expect(table).toContainText(now.object_notices[0]!.text);

  // 출처 점검 — 서버가 센 수
  await expect(again.getByTestId("check-missing")).toContainText("987%");
  await again.getByRole("button", { name: "출처 점검하기" }).click();
  await expect(again.getByTestId("check-citations")).toContainText(/출처 없는 문단 \d+곳/);

  // 5. 본문 — 출처를 누르면 옆에 원문
  await again.getByLabel("볼 곳").selectOption({ index: 3 });
  const part = again.getByTestId("report-part");
  await part.getByRole("button", { name: /^원문 보기 \[/ }).first().click();
  const pane = again.getByTestId("source-pane");
  await expect(pane.locator("article").first()).toContainText(/\S{4}/);
  await shot(again, "5-body");
  await fits(again);
  await again.setViewportSize({ width: 360, height: 800 });
  for (const box of await Promise.all((await part.getByRole("button", { name: /^원문 보기/ }).all()).map((b) => b.boundingBox()))) expect(box!.height).toBeGreaterThanOrEqual(32);
  await again.setViewportSize({ width: 390, height: 800 });
  await shot(again, "5-body-390");
  await expect(pane).toBeInViewport();
  await again.setViewportSize({ width: 1280, height: 800 });
  await pane.getByRole("button", { name: "원문 닫기" }).click();
  await again.getByLabel("볼 곳").selectOption("참고문헌");
  await expect(part.getByRole("listitem").first()).toContainText(/^1/);
  await clean(again);

  // 6. 한글 파일
  const wait = again.waitForEvent("download");
  await again.getByRole("button", { name: "한글 파일 내려받기" }).click();
  const got = await wait;
  expect(got.suggestedFilename()).toMatch(/\.hwpx$/);
  const bytes = fs.readFileSync(await got.path());
  expect(bytes.length).toBeGreaterThan(20_000);
  expect(bytes.subarray(0, 4).toString("latin1")).toBe("PK\u0003\u0004");
  expect(bytes.subarray(30, 57).toString("latin1")).toBe("mimetypeapplication/hwp+zip");
  // 만들 때의 알림은 서버의 글 그대로
  const { notices } = (await (await again.request.get(`${api(docId)}/hwpx/notices`)).json()) as { notices: { message: string }[] };
  expect(notices.length).toBeGreaterThan(0);
  for (const n of notices) await expect(again.getByTestId("hwpx-notices")).toContainText(n.message);
  await expectBoxNeverCovers(again);
  await shot(again, "6-file");
});

test("쓰기 멈추기 → 이어서 쓰기, 끊긴 작업은 누르기 전에는 이어지지 않는다", async ({ page }) => {
  test.setTimeout(240_000);
  await loginStaff(page, "E2E-0002");
  const docId = await begin(page);
  await upload(page, ["sample-a.hwpx"]);
  await propose(page);
  await page.getByRole("button", { name: "이 목차로 쓰기" }).click();
  await page.getByRole("button", { name: "멈추기" }).click();
  await expect(jobText(page)).toHaveText("멈췄습니다", WRITING);

  // 가짜 모드는 서버를 다시 띄우면 문서도 없어져, 서버가 끊긴 뒤의 상태는 진행 응답만 바꿔 보인다. [이어서 쓰기]는 실제로 부른다
  await page.route(`**${api(docId)}/progress`, async (route) => {
    const res = await route.fetch();
    const body = (await res.json()) as { job: Record<string, unknown> };
    await route.fulfill({ response: res, json: { ...body, job: { ...body.job, status: "interrupted" } } });
  });
  let writes = 0;
  page.on("request", (r) => void (r.url().endsWith("/ai/write") && (writes += 1)));
  await page.reload();
  await expect(jobText(page)).toHaveText("중단됐습니다");
  await shot(page, "3-interrupted");
  await page.waitForTimeout(2_500);
  expect(writes).toBe(0);
  await page.unrouteAll({ behavior: "wait" });
  await page.getByRole("button", { name: "이어서 쓰기" }).click();
  await expect(jobText(page)).toContainText("쓰는 중");
  await expect(jobText(page)).toHaveText("끝났습니다", WRITING);
  expect(writes).toBe(1);
});

test("고치던 목차와 자료 — 떠날 때와 뺄 때 묻고, 고친 것을 잃지 않는다", async ({ page }) => {
  test.setTimeout(180_000);
  await loginStaff(page, "E2E-0002");
  const docId = await begin(page);
  const here = new RegExp(`/final-reports/${docId}$`);
  await upload(page, ["sample-a.hwpx", "sample-b.docx"]);
  await propose(page);
  const outline = page.getByTestId("step-outline");
  await expect(outline.getByTestId("outline-state")).toContainText("확정 전 제안입니다.");
  await expect(outline.getByRole("list", { name: "목차" })).toBeFocused();
  const title = outline.getByLabel("장 이름 2", { exact: true });
  await title.fill("고치던 장 이름");
  const ask = page.getByRole("dialog", { name: "이 화면을 떠나시겠습니까?" });
  const stay = async () => {
    await expect(ask).toContainText("고친 목차를 저장하지 않았습니다.");
    await ask.getByRole("button", { name: "머물기" }).click();
    await expect(ask).toBeHidden();
    await expect(page).toHaveURL(here);
    await expect(title).toHaveValue("고치던 장 이름");
  };
  // 다른 메뉴, 뒤로 가기(두 번), 새로 고침
  await page.getByRole("link", { name: "과제 폴더", exact: true }).first().click();
  await stay();
  await page.evaluate(() => history.back());
  await stay();
  await page.evaluate(() => history.back());
  await stay();
  await shot(page, "9-kept-outline");
  let warned = 0;
  page.once("dialog", (d) => {
    warned += Number(d.type() === "beforeunload");
    void d.dismiss();
  });
  await page.evaluate(() => location.reload());
  await expect.poll(() => warned).toBe(1);
  await expect(title).toHaveValue("고치던 장 이름");

  // 자료 빼기 — 한 번 더 묻고, 고치던 목차는 남는다
  await page.getByRole("button", { name: "빼기 — sample-b.docx" }).click();
  const drop = page.getByRole("alertdialog", { name: /^자료 빼기 확인/ });
  await expect(drop).toContainText("올린 원본이 지워지고");
  await shot(page, "9-drop");
  await fits(page);
  await drop.getByRole("button", { name: "빼기", exact: true }).click();
  await expect(page.getByRole("list", { name: "올린 자료" }).locator(":scope > li")).toHaveCount(1);
  await expect(outline.getByText("자료가 바뀌어 고치던 목차를 맞췄습니다.", { exact: false })).toBeVisible();
  await expect(title).toHaveValue("고치던 장 이름");
  await clean(page);

  // 뒤로 가서 나갔다가 다시 열면 이어 고친다
  await page.evaluate(() => history.back());
  await ask.getByRole("button", { name: "그래도 나가기" }).click();
  await expect(page).toHaveURL(/\/projects\/p-[a-z0-9]+$/);
  await page.evaluate(() => history.forward());
  await expect(title).toHaveValue("고치던 장 이름");

  // 저장하면 더 묻지 않고, 뒤로 가기는 한 번이면 된다
  await outline.getByRole("button", { name: "목차만 저장" }).click();
  await expect(outline.getByTestId("outline-state")).toBeHidden();
  await expect.poll(() => page.evaluate(() => (history.state as Record<string, unknown> | null)?.rraLeaveGuard ?? false)).toBe(false);
  await page.evaluate(() => history.back());
  await expect(page).toHaveURL(/\/projects\/p-[a-z0-9]+$/);
});

async function staffPage(browser: Browser, number: string) {
  const context = await browser.newContext({ baseURL: test.info().project.use.baseURL, locale: "ko-KR", viewport: { width: 1280, height: 900 } });
  const page = await context.newPage();
  await loginStaff(page, number);
  return { context, page };
}

test("공유받은 사람 — 출처는 글로만, 원본·원문 조각은 열리지 않는다", async ({ browser }) => {
  test.setTimeout(240_000);
  const owner = await staffPage(browser, "E2E-0002");
  const docId = await written(owner.page);
  const share = await owner.page.request.post("/v1/shares", { headers: await headers(owner.page), data: { doc_id: docId, staff_no: "E2E-0001", level: "view" } });
  expect(share.ok(), await share.text()).toBeTruthy();

  const other = await staffPage(browser, "E2E-0001");
  // 공유 문서 화면 — 서버가 만든 본문에 출처가 글로 있다
  await other.page.goto(`/shares/docs/${docId}`);
  await expect(other.page.locator("main")).toContainText(/\[1, \d+쪽\]/);
  await expect(other.page.getByRole("button", { name: /원문|원본/ })).toHaveCount(0);
  await fits(other.page);
  await clean(other.page);
  // 연구보고서 화면
  await other.page.goto(`/final-reports/${docId}`);
  await expect(other.page.getByText("공유받은 문서입니다. 읽기만 할 수 있습니다.")).toBeVisible();
  await other.page.getByLabel("볼 곳").selectOption({ index: 3 });
  await expect(other.page.getByTestId("report-part")).toContainText(/\[\d+, .+\]/);
  await expect(other.page.getByRole("button", { name: /원문|원본|쓰기|숫자/ })).toHaveCount(0);
  await expect(other.page.locator("input[type=file]")).toHaveCount(0);
  await shot(other.page, "7-shared");
  await fits(other.page);
  for (const url of ["sources/src1/file", "sources/src1/blocks/b0003", "progress", "outline"]) expect((await other.page.request.get(`${api(docId)}/${url}`)).status(), url).toBe(404);
  await owner.context.close();
  await other.context.close();
});

type Body = { version: number; report: { chapters: { id: string; sections: { blocks: { id: string; kind: string; text?: string }[] }[] }[] } };

test("직접 고친 글 — 장을 새로 쓰면 '자리를 잃은 글'에 남고, 이전 판으로 되돌린다. 관리자는 읽기만", async ({ browser }) => {
  test.setTimeout(240_000);
  const owner = await staffPage(browser, "E2E-0002");
  const { page } = owner;
  const docId = await written(page);
  const now = (await viewOf(page, docId)) as unknown as Body;
  const chapter = now.report.chapters[1]!;
  const mine = "직접 고쳐 넣은 문장이다.";
  chapter.sections[0]!.blocks.find((b) => b.kind === "paragraph")!.text = mine;
  const put = await page.request.put(api(docId), { headers: await headers(page), data: { base_version: now.version, content: now.report } });
  expect(put.ok(), await put.text()).toBeTruthy();

  await page.reload();
  await page.getByLabel("볼 곳").selectOption({ index: 3 });
  const part = page.getByTestId("report-part");
  await expect(part).toContainText(mine);
  await expect(part.getByText("직접 고침")).toHaveCount(1);

  // 이 장만 새로 쓴다 — 직접 고친 글은 지워지지 않는다
  await page.getByTestId(`chapter-${chapter.id}`).getByRole("button", { name: /^이 장만 쓰기/ }).click();
  const confirm = page.getByRole("alertdialog", { name: "장 쓰기 확인" });
  await expect(confirm).toContainText("'자리를 잃은 글'에 남으며");
  await confirm.getByRole("button", { name: "쓰기", exact: true }).click();
  await expect(jobText(page)).toContainText("쓰는 중");
  await expect(jobText(page)).toHaveText("끝났습니다", WRITING);
  await expect(part).not.toContainText(mine);
  const lost = page.getByTestId("check-displaced");
  await expect(lost).toContainText(mine);
  await shot(page, "8-displaced");

  // 이전 판 — 한 번 더 묻고 되돌린다
  const versions = page.getByTestId("step-versions");
  // 막 끝난 때라 본문의 그림이 늦게 떠 단추가 밀리면 누름이 빗나간다 — 펴질 때까지
  const fold = versions.getByRole("button", { name: "이전 판" });
  await expect(async () => {
    if ((await fold.getAttribute("aria-expanded")) !== "true") await fold.click();
    await expect(fold).toHaveAttribute("aria-expanded", "true", { timeout: 1_000 });
  }).toPass();
  const before = versions.getByRole("listitem").filter({ hasText: "다시 쓰기 전" }).first();
  await before.getByRole("button", { name: /^이 판으로 되돌리기/ }).click();
  await shot(page, "8-versions");
  await fits(page);
  await clean(page);
  await before.getByRole("button", { name: "되돌리기", exact: true }).click();
  await expect(part).toContainText(mine);
  await expect(versions.getByText("지금 판")).toBeVisible();

  // 지우기는 한 번 더 묻는다
  await lost.getByRole("button", { name: /^지우기/ }).first().click();
  await expect(lost).toBeVisible();
  await lost.getByRole("button", { name: "정말 지우기" }).click();
  await expect(lost).toBeHidden();

  // 관리자 — 읽기만
  const context = await browser.newContext({ baseURL: test.info().project.use.baseURL, locale: "ko-KR" });
  const admin = await context.newPage();
  await login(admin);
  await admin.goto(`/final-reports/${docId}`);
  await expect(admin.getByText("다른 사람의 문서입니다. 읽기만 할 수 있습니다.")).toBeVisible();
  await admin.getByLabel("볼 곳").selectOption({ index: 3 });
  await expect(admin.getByTestId("report-part")).toContainText(mine);
  await expect(admin.getByRole("button", { name: /원문|원본|쓰기|되돌리기|확인했습니다/ })).toHaveCount(0);
  await fits(admin);
  await clean(admin);
  for (const url of ["versions", "progress", "outline"]) expect((await admin.request.get(`${api(docId)}/${url}`)).status(), url).toBe(404);
  await context.close();
  await owner.context.close();
});

test("공용 계정 — 단추를 숨기지 않고 까닭을 보인다", async ({ page }) => {
  await loginGuest(page);
  const made = await page.request.post("/v1/projects", { headers: await headers(page), data: { title: "지어낸 공용 과제" } });
  const { project } = (await made.json()) as { project: { id: string } };
  await page.goto(`/projects/${project.id}`);
  const panel = page.getByTestId("final-report-panel");
  await expect(panel).toContainText("사번 계정에서 쓸 수 있습니다.");
  await expect(panel.getByRole("button", { name: "연구보고서(최종보고서) 만들기" })).toBeDisabled();
});
