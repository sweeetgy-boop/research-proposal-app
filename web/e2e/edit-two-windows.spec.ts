/** ④ 직접 수정을 두 창에서 고칠 때 다른 창의 글을 말없이 덮지 않는다 (ADR 0143).
 *  두 창 = 같은 사번이 두 컴퓨터에서 연 것(컨텍스트 둘). 사번 E2E-0002 — 첫 사번은 하루 생성 상한을 다 쓴다. */
import { expect, test, type Browser, type Page } from "@playwright/test";
import { createRun, loginStaff, waitFiguresDone } from "./helpers";

const STAFF = "E2E-0002";
const THEIRS = "다른 창에서 먼저 저장한 목적 글이다.";
const MINE = "이 창에서 쓰던 목적 글이다.";
const METHOD = "이 창에서 고친 방법 글이다.";

async function open(browser: Browser, path?: string): Promise<Page> {
  const page = await (await browser.newContext({ locale: "ko-KR" })).newPage();
  await loginStaff(page, STAFF);
  if (path) await page.goto(path);
  return page;
}
const newRun = async (page: Page) => {
  const id = await createRun(page);
  await waitFiguresDone(page, id);
  return id;
};
const KEYS = { "2-나 연구목적": "objective", "2-다 연구 방법 및 주요내용": "method" };
type Section = keyof typeof KEYS;
const box = (page: Page, section: Section) => page.locator(`[id="man-s:${KEYS[section]}:0"]`);
async function rewrite(page: Page, section: Section, text: string) {
  await page.getByRole("radiogroup", { name: `${section} 문장 1 처리` }).getByText("직접 수정", { exact: true }).click();
  await box(page, section).fill(text);
}
const json = async (page: Page, path: string) => (await page.request.get(`/v1/runs/${path}`, { maxRetries: 3 })).json();
const textOf = async (page: Page, path: string) => JSON.stringify(await json(page, path));
const autosaved = (page: Page) => page.waitForResponse((r) => r.request().method() === "PUT" && r.url().includes("/draft/working"));
const save = (page: Page) => page.getByRole("button", { name: "새 버전으로 저장" }).click();
/** 다른 창이 목적 첫 문장을 고쳐 새 버전으로 저장한다 */
async function otherSaves(other: Page, id: string) {
  await other.goto(`/runs/${id}/edit`);
  await rewrite(other, "2-나 연구목적", THEIRS);
  const done = other.waitForResponse((r) => r.request().method() === "POST" && r.url().includes("/versions"));
  await save(other);
  expect((await done).status()).toBe(200);
}
const moveToLatest = (page: Page) => page.getByRole("button", { name: "최신 버전으로 옮기기" }).first().click();

test("다른 창이 먼저 저장했으면 덮지 않고 알린다 — 최신 버전으로 옮겨 이어 쓴다", async ({ browser }) => {
  const mine = await open(browser);
  const id = await newRun(mine);
  await mine.goto(`/runs/${id}/edit`);
  await expect(mine.getByRole("heading", { name: /④ 직접 수정 — v\d+ 기준/ })).toBeVisible();
  const before = (await json(mine, `${id}/draft`)).version as number;
  const other = await open(browser);
  await otherSaves(other, id);

  await rewrite(mine, "2-나 연구목적", MINE);
  await rewrite(mine, "2-다 연구 방법 및 주요내용", METHOD);
  await autosaved(mine);
  await expect(mine.getByTestId("newer-version")).toContainText(`다른 창에서 v${before + 1} 버전이 저장되었습니다`);
  await save(mine);
  const dialog = mine.getByRole("dialog", { name: "다른 곳에서 먼저 저장되었습니다" });
  await expect(dialog).toBeVisible();
  expect(await textOf(mine, `${id}/draft`)).toContain(THEIRS); // 덮지 않았다
  expect((await json(mine, `${id}/draft`)).version).toBe(before + 1);
  await dialog.getByRole("button", { name: "닫기" }).last().click();
  await expect(box(mine, "2-나 연구목적")).toHaveValue(MINE); // 닫아도 내 글은 그대로다

  await moveToLatest(mine);
  const left = mine.getByTestId("left-edits"); // 두 창이 함께 고친 칸만 묻는다
  await expect(left).toContainText(THEIRS);
  await expect(left).toContainText(MINE);
  await expect(left).not.toContainText(METHOD);
  await expect(box(mine, "2-다 연구 방법 및 주요내용")).toHaveValue(METHOD); // 다른 창이 고치지 않은 칸은 그대로 옮겨졌다
  await expect(mine.getByRole("button", { name: "새 버전으로 저장" })).toBeDisabled();
  await left.getByRole("button", { name: /내 글로 바꾸기/ }).click();
  await expect(left).toHaveCount(0);
  await save(mine);
  await expect(mine.getByRole("dialog", { name: /저장했습니다/ })).toBeVisible();
  const now = await textOf(mine, `${id}/draft`);
  for (const text of [MINE, METHOD]) expect(now).toContain(text);
  expect(await textOf(mine, `${id}/draft?version=${before + 1}`)).toContain(THEIRS);
  await other.context().close();
  await mine.context().close();
});

test("접속이 만료된 사이 다른 창이 저장해도 같다 — 다시 로그인하면 내 글이 있고, 덮지 않는다", async ({ browser }) => {
  const mine = await open(browser);
  const id = await newRun(mine);
  await mine.goto(`/runs/${id}/edit`);
  await rewrite(mine, "2-나 연구목적", MINE);
  await mine.context().clearCookies();
  const login = mine.getByRole("dialog", { name: "로그인" });
  await expect(login).toBeVisible({ timeout: 15_000 });
  const other = await open(browser);
  await otherSaves(other, id);
  await login.getByLabel("사번", { exact: true }).fill(STAFF);
  await login.getByRole("button", { name: "로그인", exact: true }).click();
  await expect(box(mine, "2-나 연구목적")).toHaveValue(MINE);
  await expect(mine.getByTestId("newer-version")).toBeVisible();
  await save(mine);
  await expect(mine.getByRole("dialog", { name: "다른 곳에서 먼저 저장되었습니다" })).toBeVisible();
  expect(await textOf(mine, `${id}/draft`)).toContain(THEIRS);
  await other.context().close();
  await mine.context().close();
});

test("임시 저장은 다른 창의 것을 덮지 않는다 — 알리고, 고른 뒤에만 바꾼다", async ({ browser }) => {
  const first = await open(browser);
  const id = await newRun(first);
  await first.goto(`/runs/${id}/edit`);
  const second = await open(browser, `/runs/${id}/edit`);
  await expect(second.getByRole("heading", { name: /④ 직접 수정/ })).toBeVisible();
  await rewrite(first, "2-나 연구목적", THEIRS);
  await autosaved(first);
  await rewrite(second, "2-나 연구목적", MINE);
  await autosaved(second);
  expect(await textOf(first, `${id}/draft/working`)).toContain(THEIRS); // 덮지 않았다
  const note = second.getByTestId("other-working");
  await expect(note).toContainText(THEIRS);
  await expect(box(second, "2-나 연구목적")).toHaveValue(MINE);
  await note.getByRole("button", { name: "이 창의 글로 임시 저장" }).click();
  await expect(note).toHaveCount(0);
  await expect.poll(() => textOf(first, `${id}/draft/working`)).toContain(MINE);
  await first.context().close();
  await second.context().close();
});

test("다른 창의 임시 저장은 내가 저장해도 지워지지 않고, 불러와도 새 버전을 덮지 않는다", async ({ browser }) => {
  const first = await open(browser);
  const id = await newRun(first);
  await first.goto(`/runs/${id}/edit`);
  await rewrite(first, "2-나 연구목적", MINE);
  await autosaved(first);
  const other = await open(browser);
  await otherSaves(other, id);
  expect(await textOf(first, `${id}/draft/working`)).toContain(MINE);
  await first.context().close();
  const again = await open(browser, `/runs/${id}/edit`);
  await again.getByRole("button", { name: "불러오기" }).click();
  await expect(again.getByTestId("newer-version")).toBeVisible();
  await save(again);
  await expect(again.getByRole("dialog", { name: "다른 곳에서 먼저 저장되었습니다" })).toBeVisible();
  expect(await textOf(again, `${id}/draft`)).toContain(THEIRS);
  await other.context().close();
  await again.context().close();
});

test("저장의 답을 기다리는 동안 쓴 글 — 같은 칸에서 이어 쓰고, 새 버전 위에 저장된다", async ({ browser }) => {
  const page = await open(browser);
  const id = await newRun(page);
  await page.goto(`/runs/${id}/edit`);
  await rewrite(page, "2-나 연구목적", MINE);
  await page.route(/\/versions(\?|$)/, async (route) => {
    await new Promise((done) => setTimeout(done, 2_000));
    await route.continue();
  });
  const done = page.waitForResponse((r) => r.request().method() === "POST" && r.url().includes("/versions"));
  await save(page);
  await box(page, "2-나 연구목적").evaluate((el) => ((el as HTMLElement).dataset.same = "yes"));
  await box(page, "2-나 연구목적").press("End");
  await box(page, "2-나 연구목적").pressSequentially(" 더 쓴 글이다.", { delay: 250 }); // 답이 오는 순간에도 치고 있다
  await done;
  await expect(page.getByText(/아직 저장 전입니다/).first()).toBeVisible();
  await expect(box(page, "2-나 연구목적")).toHaveValue(`${MINE} 더 쓴 글이다.`);
  await expect(box(page, "2-나 연구목적")).toBeFocused();
  expect(await box(page, "2-나 연구목적").evaluate((el) => (el as HTMLElement).dataset.same)).toBe("yes"); // 칸이 바뀌면 한글 조합이 끊긴다
  await expect(page.getByTestId("newer-version")).toHaveCount(0);
  await expect.poll(() => textOf(page, `${id}/draft/working`)).toContain("더 쓴 글이다.");
  await page.unrouteAll({ behavior: "ignoreErrors" });
  const again = page.waitForResponse((r) => r.request().method() === "POST" && r.url().includes("/versions"));
  await save(page);
  expect((await again).status()).toBe(200);
  const draft = await json(page, `${id}/draft`);
  expect(draft.version).toBeGreaterThan(2);
  expect(JSON.stringify(draft)).toContain(`${MINE} 더 쓴 글이다.`);
  await page.context().close();
});

test("한 제안서의 ④ 에서 다른 제안서의 ④ 로 가도 앞 글이 뒤 제안서에 들어가지 않는다", async ({ browser }) => {
  const page = await open(browser);
  const first = await newRun(page);
  const maker = await open(browser); // 새 창에서 만든다 — 같은 탭은 ① 에 앞 글이 남아 있다
  const second = await newRun(maker);
  await maker.context().close();
  await page.goto(`/runs/${second}/edit`);
  await expect(page.getByRole("heading", { name: /④ 직접 수정/ })).toBeVisible();
  // 앱 안에서 주소만 바뀐다(뒤로 가기, 통합 검색)
  await page.evaluate((to) => {
    history.pushState({}, "", to);
    dispatchEvent(new PopStateEvent("popstate"));
  }, `/runs/${first}/edit`);
  await expect(page).toHaveURL(new RegExp(first));
  const stored = autosaved(page);
  await rewrite(page, "2-나 연구목적", MINE);
  await stored;
  await page.goBack();
  await expect(page).toHaveURL(new RegExp(second));
  await page.waitForTimeout(2_500); // 자동 저장이 돌 시간
  expect((await json(page, `${second}/draft/working`)).working).toBeNull();
  expect(await textOf(page, `${first}/draft/working`)).toContain(MINE);
  await page.context().close();
});
