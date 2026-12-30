/** 사람이 쓴 글은 사람이 버리겠다고 고르기 전에는 어디에서도 사라지지 않는다 (ADR 0133 보관함). 가짜 모드. */
import { expect, test, type Page, type Route } from "@playwright/test";
import { anotherScreen, autosaved, boxOf, hotkey, lineEnd, lineStart, linesOf, makeRun, move, oldEdit, openEditor, save, serverDoc, signIn, status, textsIn, write } from "./helpers-editor";

let id = "";
test.beforeAll(async ({ browser }) => {
  test.setTimeout(120_000);
  id = await makeRun(browser);
});
test.beforeEach(async ({ page }) => signIn(page));
test.afterEach(async ({ page }) => page.unrouteAll({ behavior: "ignoreErrors" }));

const conflict = (page: Page) => expect(page.getByTestId("editor-conflict")).toBeVisible({ timeout: 15_000 });
const kept = (page: Page) => page.getByTestId("editor-mine");
const compare = (page: Page) => page.getByRole("dialog", { name: "내 글과 저장된 글 비교" });
const onServer = async (page: Page, key: string) => textsIn(await serverDoc(page, id), key);
const latest = async (page: Page) => {
  await page.getByRole("button", { name: "최신 글 열기" }).click();
  await expect(page.getByTestId("editor-conflict")).toBeHidden();
};
/** 다른 화면이 한 칸을 고쳐 저장한다 → 이 화면의 다음 저장은 충돌 */
const theySave = async (other: Page, key: string, text: string) => {
  await openEditor(other, id);
  await write(other, key, text);
  await save(other);
};
/** 남은 이전 글(leftover)을 하나 만든다 */
const leaveOld = async (page: Page, text: string) => {
  await openEditor(page, id);
  await write(page, "utilization", text);
  await autosaved(page);
  await oldEdit(page, id, "utilization", "기존 화면에서 고친 글이다.");
};

test("저장이 멈춘 채(충돌) 이전 글을 가져와도 쓰던 글은 보관된다", async ({ page, browser }) => {
  await leaveOld(page, "남은 글이 될 글이다.");
  await openEditor(page, id);
  const other = await anotherScreen(browser, id);
  await theySave(other, "method", "다른 화면의 방법이다.");
  await write(page, "expected_standing", "충돌 난 채 길게 쓴 내 글이다.");
  await conflict(page);
  await page.getByTestId("editor-leftover").getByRole("button", { name: "비교하고 가져오기" }).first().click();
  await page.getByRole("dialog").getByRole("button", { name: "고른 1칸을 최신 글에 얹기" }).click();
  await expect(page.getByTestId("editor-conflict")).toBeHidden();
  await expect.poll(() => linesOf(page, "utilization")).toEqual(["남은 글이 될 글이다."]);
  await kept(page).getByRole("button", { name: "비교하고 고르기" }).click();
  await expect(compare(page)).toContainText("충돌 난 채 길게 쓴 내 글이다.");
  await compare(page).getByRole("button", { name: "고른 1칸을 최신 글에 얹기" }).click();
  await expect(kept(page)).toBeHidden();
  await autosaved(page);
  expect(await onServer(page, "expected_standing")).toEqual(["충돌 난 채 길게 쓴 내 글이다."]);
  expect(await onServer(page, "utilization")).toEqual(["남은 글이 될 글이다."]);
  await other.context().close();
});

test("저장이 멈춘 채(잠김) 이전 글을 가져와도 쓰던 글은 보관된다", async ({ page }) => {
  await leaveOld(page, "잠기기 전에 남은 글이다.");
  await openEditor(page, id);
  await page.route("**/v1/editor/*/working", (r) => r.fulfill({ status: 409, json: { status: 409, detail: "검토하는 중이라 고칠 수 없습니다.", code: "edit_locked" } }));
  await write(page, "expected_standing", "잠긴 채 쥐고 있던 내 글이다.");
  await expect(status(page)).toHaveAttribute("data-state", "locked", { timeout: 15_000 });
  await page.unrouteAll({ behavior: "ignoreErrors" });
  await page.getByTestId("editor-leftover").getByRole("button", { name: "비교하고 가져오기" }).first().click();
  await page.getByRole("dialog").getByRole("button", { name: /^고른 \d+칸을 최신 글에 얹기$/ }).click();
  await kept(page).getByRole("button", { name: "비교하고 고르기" }).click();
  await expect(compare(page)).toContainText("잠긴 채 쥐고 있던 내 글이다.");
});

test("보관한 글은 덮이지 않고 쌓인다 — 이어 쓰고 나갔다 와도, 또 충돌해도, 하나를 얹어도", async ({ page, browser }) => {
  await page.goto(`/runs/${id}/edit`);
  await page.getByTestId("editor-link").click();
  await expect(page.getByTestId("editor-doc")).toBeVisible();
  const other = await anotherScreen(browser, id);
  await theySave(other, "utilization", "다른 화면의 활용이다.");
  await write(page, "utilization", "첫째로 보관할 글이다.");
  await conflict(page);
  await latest(page);
  await expect.poll(() => linesOf(page, "utilization")).toEqual(["다른 화면의 활용이다."]);
  // 이어 쓴 글은 떠나면서 서버에 닿는다 — 그 글만 보관함에서 빠진다
  await write(page, "method", "이어 쓴 방법이다.");
  await page.goBack();
  await expect(page).toHaveURL(/\/edit$/);
  await page.goForward();
  await expect(page.getByTestId("editor-doc")).toBeVisible();
  await expect.poll(() => linesOf(page, "method")).toEqual(["이어 쓴 방법이다."]);
  await expect(kept(page).getByRole("listitem")).toHaveCount(1);
  // 두 번째 충돌
  await theySave(other, "tech_importance", "다른 화면의 중요도이다.");
  await write(page, "expected_standing", "둘째로 보관할 글이다.");
  await conflict(page);
  await latest(page);
  await expect(kept(page).getByRole("listitem")).toHaveCount(2);
  await kept(page).getByRole("listitem").last().getByRole("button", { name: "비교하고 고르기" }).click();
  await expect(compare(page)).toContainText("첫째로 보관할 글이다.");
  await compare(page).getByRole("button", { name: "고른 1칸을 최신 글에 얹기" }).click();
  await expect.poll(() => linesOf(page, "utilization")).toEqual(["첫째로 보관할 글이다."]);
  await expect(kept(page).getByRole("listitem")).toHaveCount(1);
  await kept(page).getByRole("button", { name: "비교하고 고르기" }).click();
  await expect(compare(page)).toContainText("둘째로 보관할 글이다.");
  await other.context().close();
});

test("이번에 고치지 않은 칸(전에 자동 저장만 한 칸)은 미리 고르지 않아 남의 새 글을 덮지 않는다", async ({ page, browser }) => {
  await openEditor(page, id);
  await write(page, "objective", "어제 자동 저장만 해 둔 목적이다.");
  await autosaved(page);
  await openEditor(page, id);
  const other = await anotherScreen(browser, id);
  await theySave(other, "objective", "다른 화면이 새로 쓴 목적이다.");
  await write(page, "method", "이번에 고친 방법이다.");
  await conflict(page);
  await page.getByRole("button", { name: "비교하고 고르기" }).first().click();
  const row = (text: string) => compare(page).getByTestId("compare-row").filter({ hasText: text });
  await expect(row("어제 자동 저장만")).toContainText("이전에 자동 저장한 글");
  await expect(row("어제 자동 저장만").getByRole("checkbox")).not.toBeChecked();
  await expect(row("이번에 고친 방법").getByRole("checkbox")).toBeChecked();
  await compare(page).getByRole("button", { name: "고른 1칸을 최신 글에 얹기" }).click();
  await expect(page.getByTestId("editor-conflict")).toBeHidden();
  await save(page);
  expect(await onServer(page, "objective")).toEqual(["다른 화면이 새로 쓴 목적이다."]);
  expect(await onServer(page, "method")).toEqual(["이번에 고친 방법이다."]);
  await expect(kept(page)).toBeVisible(); // 고르지 않은 글도 버린 것은 아니다
  await other.context().close();
});

test("굵게만 다른 글도 다른 글이다 — 비교에 나오고 얹으면 굵게가 남는다", async ({ page, browser }) => {
  await openEditor(page, id);
  await write(page, "objective", "선로 점검 시간을 크게 줄이는 방법을 찾는다.");
  await save(page);
  const other = await anotherScreen(browser, id);
  await theySave(other, "method", "다른 화면의 다른 방법이다.");
  await page.bringToFront();
  await boxOf(page, "objective").click();
  await lineStart(page);
  for (let i = 0; i < 5; i++) await move(page, "Shift+ArrowRight");
  await page.getByRole("button", { name: "굵게" }).click();
  await expect(boxOf(page, "objective").locator("strong")).toHaveText("선로 점검");
  await conflict(page);
  await page.getByRole("button", { name: "비교하고 고르기" }).first().click();
  await expect(compare(page)).toContainText("글은 같고 굵은 글씨나 표의 자리가 다릅니다");
  await expect(compare(page).locator("strong")).toHaveText("선로 점검");
  await compare(page).getByRole("button", { name: "고른 1칸을 최신 글에 얹기" }).click();
  await expect(page.getByTestId("editor-conflict")).toBeHidden();
  await expect(boxOf(page, "objective").locator("strong")).toHaveText("선로 점검");
  await other.context().close();
});

test("[최신 글 열기]를 누르고 기다리는 동안 이어 쓴 글도 보관된다. 보관한 글이 있으면 창 닫기를 붙잡는다", async ({ page, browser }) => {
  await openEditor(page, id);
  const other = await anotherScreen(browser, id);
  await theySave(other, "utilization", "늦은 응답 앞의 활용이다.");
  await write(page, "method", "누르기 전의 방법이다.");
  await conflict(page);
  let release = () => {};
  const slow = new Promise<void>((r) => (release = r));
  await page.route(`**/v1/editor/${id}`, async (r) => {
    await slow;
    await r.continue();
  });
  await page.getByRole("button", { name: "최신 글 열기" }).click();
  await boxOf(page, "method").locator("p").first().click();
  await lineEnd(page);
  await page.keyboard.insertText(" 기다리며 이어 쓴 말.");
  release();
  await expect(page.getByTestId("editor-conflict")).toBeHidden();
  await kept(page).getByRole("button", { name: "비교하고 고르기" }).click();
  await expect(compare(page)).toContainText("누르기 전의 방법이다. 기다리며 이어 쓴 말.");
  await compare(page).getByRole("button", { name: "닫기" }).last().click();

  let asked = 0;
  page.on("dialog", (d) => {
    asked += d.type() === "beforeunload" ? 1 : 0;
    void d.accept();
  });
  await page.reload();
  await expect(page.getByTestId("editor-doc")).toBeVisible();
  expect(asked).toBe(1);
  await page.reload(); // 보관한 글이 없으면 묻지 않는다
  await expect(page.getByTestId("editor-doc")).toBeVisible();
  expect(asked).toBe(1);
  await other.context().close();
});

test("서버에 닿지 않은 글이 있으면 창 닫기를 붙잡는다", async ({ page }) => {
  await openEditor(page, id);
  await page.route("**/v1/editor/*/working", (r) => r.abort("internetdisconnected"));
  await write(page, "objective", "닿지 않은 글이다.");
  let asked = 0;
  page.on("dialog", (d) => {
    asked += 1;
    void d.accept();
  });
  await page.reload();
  expect(asked).toBe(1);
});

test("다른 창에서 누른 실행 취소·저장 단축키는 문서를 바꾸지 않는다", async ({ page }) => {
  await openEditor(page, id);
  await write(page, "objective", "문서에 쓴 글이다.");
  await autosaved(page);
  const same = async () => {
    await hotkey(page, "z");
    await page.waitForTimeout(200);
    expect(await linesOf(page, "objective")).toEqual(["문서에 쓴 글이다."]);
  };
  await page.getByTestId("feedback-button").click();
  const words = page.getByRole("dialog").getByRole("textbox").first();
  await words.fill("쓰던 말");
  await same();
  await page.keyboard.press("Escape");
  await page.getByRole("button", { name: "이전 버전" }).click();
  await expect(page.getByRole("dialog", { name: "이전 버전" })).toBeVisible();
  await same();
  await page.keyboard.press("Escape");
  await page.getByRole("combobox").first().click();
  await page.keyboard.insertText("찾는 말");
  await same();
  await expect(status(page)).toHaveAttribute("data-state", "auto"); // 저장도 되지 않았다
  await page.keyboard.press("Escape");
  // 문서로 돌아오면 다시 문서의 것
  await boxOf(page, "objective").click();
  await hotkey(page, "z");
  await expect.poll(() => linesOf(page, "objective")).not.toEqual(["문서에 쓴 글이다."]);
});

test("로그인이 풀린 채 [이전 버전]을 눌러도 화면과 글이 남고, 그 자리에서 다시 로그인한다", async ({ page }) => {
  await openEditor(page, id);
  await page.context().clearCookies();
  await write(page, "objective", "로그인이 풀린 뒤의 글이다.");
  await expect(status(page)).toHaveAttribute("data-state", "login", { timeout: 15_000 });
  await page.getByRole("button", { name: "이전 버전" }).click();
  const versions = page.getByRole("dialog", { name: "이전 버전" });
  await versions.getByRole("button", { name: "다시 로그인" }).click();
  expect(await linesOf(page, "objective")).toEqual(["로그인이 풀린 뒤의 글이다."]);
  const login = page.getByRole("dialog", { name: "로그인" });
  await login.getByRole("tab", { name: "철도연구원 직원(사번)" }).click();
  await login.getByLabel("사번", { exact: true }).fill("E2E-0002");
  await login.getByRole("button", { name: "로그인", exact: true }).click();
  await expect(versions.getByRole("list", { name: "버전 목록" }).getByRole("button").first()).toBeVisible();
  await versions.getByRole("button", { name: "닫기" }).last().click();
  await autosaved(page); // 멈춰 있던 저장도 이어진다
  expect(await onServer(page, "objective")).toEqual(["로그인이 풀린 뒤의 글이다."]);
});

test("서버가 지우고 저장한 글자(**)는 화면에서도 지워진다 — 뒤 문단의 커서와 글은 그대로", async ({ page }) => {
  await openEditor(page, id);
  await write(page, "objective", "**별표**를 넣은 글이다.");
  await page.keyboard.press("Enter");
  await page.keyboard.insertText("다음 문단");
  await autosaved(page);
  await expect.poll(() => linesOf(page, "objective")).toEqual(["별표를 넣은 글이다.", "다음 문단"]);
  await page.keyboard.insertText("이다.");
  await autosaved(page);
  await expect.poll(() => onServer(page, "objective")).toEqual(["별표를 넣은 글이다.", "다음 문단이다."]);
});

/** 응답을 늦춘다 — 서버에는 늦게 닿는다 */
const late = (ms: number) => async (r: Route) => {
  await new Promise((done) => setTimeout(done, ms));
  await r.continue().catch(() => undefined);
};

test("서버가 글을 다듬어 저장해도 방금 친 띄어쓰기는 남는다", async ({ page }) => {
  await openEditor(page, id);
  await write(page, "objective", "**별** 표 ");
  await autosaved(page);
  await expect.poll(() => linesOf(page, "objective")).toEqual(["별 표 "]);
  await page.keyboard.insertText("다음말");
  await autosaved(page);
  await expect.poll(() => onServer(page, "objective")).toEqual(["별 표 다음말"]);
});

test("비교를 기다리는 동안 다른 칸에 쓴 글이 자동 저장돼도, 얹은 뒤 내 저장과 부딪히지 않는다", async ({ page, browser }) => {
  await openEditor(page, id);
  const other = await anotherScreen(browser, id);
  await theySave(other, "utilization", "다른 화면이 먼저 쓴 활용이다.");
  await write(page, "utilization", "보관했다가 얹을 활용이다.");
  await conflict(page);
  await latest(page);
  await page.route(`**/v1/editor/${id}`, async (r) => {
    const response = await r.fetch();
    await new Promise((done) => setTimeout(done, 2500));
    await r.fulfill({ response }).catch(() => undefined);
  });
  await kept(page).getByRole("button", { name: "비교하고 고르기" }).click();
  await write(page, "method", "기다리는 동안 쓴 방법이다.");
  await expect(compare(page)).toBeVisible();
  await compare(page).getByRole("button", { name: "고른 1칸을 최신 글에 얹기" }).click();
  await expect.poll(() => linesOf(page, "utilization"), { timeout: 20_000 }).toEqual(["보관했다가 얹을 활용이다."]);
  await autosaved(page);
  expect(await linesOf(page, "method")).toEqual(["기다리는 동안 쓴 방법이다."]);
  await expect(page.getByTestId("editor-conflict")).toBeHidden();
  await expect(kept(page)).toBeHidden();
  await page.unrouteAll({ behavior: "ignoreErrors" });
  expect(await onServer(page, "method")).toEqual(["기다리는 동안 쓴 방법이다."]);
  expect(await onServer(page, "utilization")).toEqual(["보관했다가 얹을 활용이다."]);
  await other.context().close();
});

test("비교하는 동안 고른 칸의 저장된 글이 또 바뀌면 얹지 않고 다시 견준다", async ({ page, browser }) => {
  await openEditor(page, id);
  const other = await anotherScreen(browser, id);
  await theySave(other, "utilization", "남의 첫째 글이다.");
  await write(page, "utilization", "내가 얹을 글이다.");
  await conflict(page);
  await page.getByRole("button", { name: "비교하고 고르기" }).first().click();
  await expect(compare(page)).toContainText("남의 첫째 글이다.");
  await theySave(other, "utilization", "남의 둘째 글이다.");
  await compare(page).getByRole("button", { name: "고른 1칸을 최신 글에 얹기" }).click();
  await expect(compare(page)).toContainText("남의 둘째 글이다.");
  await compare(page).getByRole("button", { name: "고른 1칸을 최신 글에 얹기" }).click();
  await expect.poll(() => linesOf(page, "utilization")).toEqual(["내가 얹을 글이다."]);
  await other.context().close();
});

for (const [name, wait] of [["기다려 주는 시간 안에", 8_000], ["먼저 연 뒤에", 19_000]] as const) {
  test(`떠나며 보낸 저장이 ${name} 닿아도 다시 연 화면이 그 글을 잇는다`, async ({ page }) => {
    test.setTimeout(90_000);
    await page.goto(`/runs/${id}/edit`);
    await page.getByTestId("editor-link").click();
    await expect(page.getByTestId("editor-doc")).toBeVisible();
    await page.route("**/v1/editor/*/working", late(wait));
    await write(page, "objective", `늦게 닿는 글이다 ${wait}.`);
    await page.goBack();
    await expect(page).toHaveURL(/\/edit$/);
    await page.goForward();
    await expect(page.getByText("앞서 쓰던 글을 저장하고 있습니다")).toBeVisible();
    await expect(page.getByTestId("editor-doc")).toBeVisible({ timeout: 25_000 });
    await page.unroute("**/v1/editor/*/working");
    await write(page, "method", `새 화면에서 쓴 방법이다 ${wait}.`);
    await expect.poll(() => linesOf(page, "objective"), { timeout: 20_000 }).toEqual([`늦게 닿는 글이다 ${wait}.`]);
    await autosaved(page);
    await expect(page.getByTestId("editor-conflict")).toBeHidden();
    await expect(kept(page)).toBeHidden();
    expect(await onServer(page, "objective")).toEqual([`늦게 닿는 글이다 ${wait}.`]);
    expect(await onServer(page, "method")).toEqual([`새 화면에서 쓴 방법이다 ${wait}.`]);
  });
}

test("앞 화면의 저장이 닿아 화면을 새로 그려도 커서가 그 자리에 남아 이어 칠 수 있다", async ({ page }) => {
  test.setTimeout(90_000);
  await openEditor(page, id);
  await write(page, "method", "이어 쓸 문장이다.");
  await save(page);
  await page.goto(`/runs/${id}/edit`);
  await page.getByTestId("editor-link").click();
  await expect(page.getByTestId("editor-doc")).toBeVisible();
  let arrive = () => {};
  const held = new Promise<void>((done) => (arrive = done));
  await page.route("**/v1/editor/*/working", async (r) => {
    await held;
    await r.continue().catch(() => undefined);
  });
  await write(page, "objective", "뒤늦게 닿은 글이다.");
  await page.goBack();
  await expect(page).toHaveURL(/\/edit$/);
  await page.goForward();
  await expect(page.getByTestId("editor-doc")).toBeVisible({ timeout: 25_000 }); // 기다리다 먼저 연 화면
  expect(await linesOf(page, "objective")).not.toEqual(["뒤늦게 닿은 글이다."]);
  await boxOf(page, "method").click();
  await lineEnd(page);
  await page.keyboard.press("ArrowLeft"); // 마침표 앞
  arrive();
  await expect.poll(() => linesOf(page, "objective"), { timeout: 20_000 }).toEqual(["뒤늦게 닿은 글이다."]);
  await expect(boxOf(page, "method")).toBeFocused();
  await page.keyboard.insertText(" 그리고 더 쓴다"); // 칸을 다시 누르지 않는다
  await autosaved(page);
  expect(await onServer(page, "method")).toEqual(["이어 쓸 문장이다 그리고 더 쓴다."]);
  expect(await onServer(page, "objective")).toEqual(["뒤늦게 닿은 글이다."]);
  await expect(kept(page)).toBeHidden();
});

test("서버가 받지 않은 칸이 있어도 저장하지 않은 고침을 버릴 수 있고, 버린 글은 보관하지 않는다", async ({ page }) => {
  await openEditor(page, id);
  const before = await linesOf(page, "method");
  await write(page, "method", "나".repeat(4100));
  await expect(status(page)).toHaveAttribute("data-state", "rejected", { timeout: 15_000 });
  await page.getByRole("button", { name: "이전 버전" }).click();
  await page.getByRole("button", { name: "저장하지 않은 고침 버리기" }).click();
  await page.getByRole("dialog", { name: "저장하지 않은 고침을 버릴까요?" }).getByRole("button", { name: "버리기" }).click();
  await expect(page.getByText("저장하지 않은 고침을 버렸습니다.").first()).toBeVisible();
  const now = await linesOf(page, "method");
  expect(now.join("")).not.toContain("나나나");
  expect(now.length).toBeGreaterThanOrEqual(Math.min(1, before.length));
  await expect(kept(page)).toBeHidden();
  await expect(status(page)).toHaveAttribute("data-state", "clean");
});

test("서버가 받지 않은 칸이 있으면 되돌리지 않고 그 까닭을 말한다", async ({ page }) => {
  await openEditor(page, id);
  await write(page, "method", "나".repeat(4100));
  await expect(status(page)).toHaveAttribute("data-state", "rejected", { timeout: 15_000 });
  await page.getByRole("button", { name: "이전 버전" }).click();
  await page.getByRole("dialog").getByRole("button", { name: /^v1 / }).click();
  await page.getByRole("dialog").getByRole("button", { name: "v1(으)로 되돌리기" }).click();
  await expect(page.getByText(/먼저 저장하지 못해 되돌리지 않았습니다\. .*4100자/).first()).toBeVisible();
  expect((await linesOf(page, "method"))[0]).toHaveLength(4100);
});

test("사진을 받는 동안 이어 쓴 글도 보관된다", async ({ page, browser }) => {
  await openEditor(page, id);
  const other = await anotherScreen(browser, id);
  await theySave(other, "utilization", "사진을 기다리는 시험의 활용이다.");
  await write(page, "method", "사진 앞의 방법이다.");
  await conflict(page);
  await page.route(`**/v1/editor/${id}`, async (r) => {
    const response = await r.fetch();
    const doc = (await response.json()) as { cells: { blocks: object[] }[] };
    doc.cells.at(-1)!.blocks.push({ kind: "figure", id: "p:x", source: "photo", caption: "현황", figure_id: "x" });
    await r.fulfill({ response, json: doc });
  });
  let release = () => {};
  const slow = new Promise<void>((done) => (release = done));
  const asked = page.waitForRequest("**/photos?version=*");
  await page.route("**/photos?version=*", async (r) => {
    await slow;
    await r.fulfill({ json: { groups: [] } });
  });
  await page.getByRole("button", { name: "최신 글 열기" }).click();
  await asked;
  await boxOf(page, "method").locator("p").first().click();
  await lineEnd(page);
  await page.keyboard.insertText(" 사진을 기다리며 쓴 말.");
  release();
  await expect(page.getByTestId("editor-conflict")).toBeHidden();
  await kept(page).getByRole("button", { name: "비교하고 고르기" }).click();
  await expect(compare(page)).toContainText("사진 앞의 방법이다. 사진을 기다리며 쓴 말.");
  await other.context().close();
});

test("되돌리는 동안에는 [저장] 단추도 단축키도 저장을 보내지 않는다", async ({ page }) => {
  await openEditor(page, id);
  await write(page, "objective", "되돌리기 앞의 목적이다.");
  await save(page);
  let saves = 0;
  page.on("request", (r) => (saves += r.method() === "POST" && r.url().endsWith("/versions") ? 1 : 0));
  await page.getByRole("button", { name: "이전 버전" }).click();
  await page.getByRole("dialog").getByRole("button", { name: /^v1 / }).click();
  let release = () => {};
  const slow = new Promise<void>((done) => (release = done));
  const asked = page.waitForRequest("**/restore");
  await page.route("**/restore", async (r) => {
    await slow;
    await r.continue();
  });
  await page.getByRole("dialog").getByRole("button", { name: "v1(으)로 되돌리기" }).click();
  await asked;
  await page.getByRole("dialog").getByRole("button", { name: "닫기" }).last().click();
  await boxOf(page, "objective").click();
  await page.keyboard.insertText("되돌리는 중에 친 말");
  await hotkey(page, "s");
  await expect(page.getByRole("button", { name: "저장", exact: true })).toBeDisabled();
  expect(await linesOf(page, "objective")).toEqual(["되돌리기 앞의 목적이다."]);
  release();
  await expect(page.getByText(/v1의 내용으로 새 버전을 만들었습니다/).first()).toBeVisible();
  expect(saves).toBe(0);
});
