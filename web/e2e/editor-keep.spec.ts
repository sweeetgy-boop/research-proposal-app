/** 사람이 쓴 글은 사람이 버리겠다고 고르기 전에는 어디에서도 사라지지 않는다 (ADR 0133 보관함). 가짜 모드. */
import { expect, test, type Page } from "@playwright/test";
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
