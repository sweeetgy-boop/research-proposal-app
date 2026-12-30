/** 고른 문단을 AI 로 고치기 (ADR 0134·0136) — 보고 [적용]해야 바뀌고, 실행 취소 한 번에 돌아가고, 그 사이 바뀐 글은 덮지 않는다. 가짜 모드. */
import { expect, test, type Page } from "@playwright/test";
import path from "node:path";
import { expectNoRunWord } from "./helpers";
import { expectNoInternalIds } from "./helpers-text";
import { aiButton, anotherScreen, askAi, autosaved, boxOf, cellOf, hotkey, Ime, lineEnd, linesOf, makeRun, openEditor, save, serverDoc, signIn, status, textsIn, write } from "./helpers-editor";

const KEY = "method";
let runId = "";
test.beforeAll(async ({ browser }) => {
  test.setTimeout(120_000);
  runId = await makeRun(browser);
});
test.beforeEach(async ({ page }) => {
  await signIn(page);
  await openEditor(page, runId);
});
test.afterEach(async ({ page }) => page.unrouteAll({ behavior: "ignoreErrors" }));

async function two(page: Page) {
  await write(page, KEY, "배수 상태를 점검한다.");
  await page.keyboard.press("Enter");
  await page.keyboard.insertText("점검 기록을 정리한다.");
  await autosaved(page);
}
const FIXED = ["배수 상태를 점검할 계획임.", "점검 기록을 정리할 계획임."];
const OLD = ["배수 상태를 점검한다.", "점검 기록을 정리한다."];
const apply = (page: Page) => page.getByTestId("rewrite-panel").getByRole("button", { name: /^적용/ });

test("차이·버린 까닭이 모두 보이고 [적용]한 문단만 바뀐다. 실행 취소 한 번에 돌아가고, 화면의 글이 그대로 저장된다", async ({ page }) => {
  await two(page);
  await page.keyboard.press("ControlOrMeta+a");
  const panel = await askAi(page);
  await expect(panel).toContainText(`${(await serverDoc(page, runId)).cells.find((c) => c.key === KEY)!.title} — 고른 문단 2개`);
  await expect(panel.locator("del").first()).toBeVisible();
  await expect(panel.locator("ins").first()).toBeVisible();
  await expect(panel.getByTestId("rewrite-dropped")).toContainText("“점검 시간이 50% 줄어든다.” — 원래 글에 없는 수가 들어 있습니다.");
  await expect(panel.locator("details")).toHaveCount(0);
  // 뜻이 바뀌었을 수 있는 것과 말만 달라진 것이 따로 보인다
  await expect(panel.getByTestId("rewrite-faint").first()).toContainText("말의 결이 다릅니다.");
  // 받자마자 차이와 [적용]이 함께 보인다
  await expect(panel.getByTestId("rewrite-change").first().locator("ins")).toBeInViewport();
  await expect(apply(page)).toBeInViewport();
  await expectNoRunWord(page);
  await expectNoInternalIds(page);
  if (process.env.RRA_EDITOR_SHOTS) await page.screenshot({ path: path.join(process.env.RRA_EDITOR_SHOTS, "2026-12-30-editor-ai.png") });
  expect(await linesOf(page, KEY)).toEqual(OLD);
  expect(textsIn(await serverDoc(page, runId), KEY)).toEqual(OLD);

  await apply(page).click();
  await expect(panel).toBeHidden();
  expect(await linesOf(page, KEY)).toEqual(FIXED);
  await expect(boxOf(page, KEY)).toBeFocused();
  await hotkey(page, "z");
  expect(await linesOf(page, KEY)).toEqual(OLD);
  await hotkey(page, "Shift+z");
  expect(await linesOf(page, KEY)).toEqual(FIXED);
  await save(page);
  expect(textsIn(await serverDoc(page, runId), KEY)).toEqual(FIXED);

  // 저장해 번호가 바뀐 뒤에도 같은 문단을 다시 고친다 — 고른 하나만
  await write(page, KEY, OLD[0]!);
  await page.keyboard.press("Enter");
  await page.keyboard.insertText(OLD[1]!);
  await save(page);
  await page.keyboard.press("ControlOrMeta+a");
  const again = await askAi(page);
  await again.getByRole("checkbox", { name: "문단 1 적용" }).uncheck();
  await write(page, "objective", "후보를 받아 둔 채 다른 칸을 고쳐 저장한다.");
  await save(page);
  await apply(page).click();
  await expect(again).toBeHidden();
  expect(await linesOf(page, KEY)).toEqual([OLD[0], FIXED[1]]);
  await save(page);
  expect(textsIn(await serverDoc(page, runId), KEY)).toEqual([OLD[0], FIXED[1]]);
});

test("기다리는 사이 그 문단을 고치면 적용하지 않고 까닭을 말한다. [취소]하면 그대로다", async ({ page }) => {
  await two(page);
  let go = () => {};
  const held = new Promise<void>((r) => (go = r));
  await page.route("**/ai/rewrite", async (route) => {
    await held;
    await route.continue();
  });
  await aiButton(page).click();
  const panel = page.getByTestId("rewrite-panel");
  await panel.getByRole("button", { name: "공문체" }).click();
  await panel.getByRole("button", { name: "고친 글 받기" }).click();
  await expect(panel.getByText(/응답 기다리는 중/)).toBeVisible();
  await boxOf(page, KEY).locator(":scope > p").last().click();
  await lineEnd(page);
  await (await Ime.on(page)).type(" 더 쓴 말이다.");
  go();
  await expect(panel.getByTestId("rewrite-result")).toBeVisible();
  await apply(page).click();
  await expect(panel.getByRole("alert")).toContainText("글이 바뀌어 적용하지 않았습니다");
  expect(await linesOf(page, KEY)).toEqual([OLD[0], `${OLD[1]} 더 쓴 말이다.`]);
  await panel.getByRole("button", { name: "고친 글 받기" }).click(); // 지금 글로 다시
  await expect(panel.getByRole("alert")).toHaveCount(0);
  await expect(panel.getByTestId("rewrite-change")).toContainText("더 쓴");
  await apply(page).click();
  await expect(panel).toBeHidden();
  expect((await linesOf(page, KEY))[0]).toBe(OLD[0]);

  await page.unrouteAll({ behavior: "ignoreErrors" });
  await page.route("**/ai/rewrite", () => {});
  const before = await linesOf(page, KEY);
  await aiButton(page).click();
  await panel.getByRole("button", { name: "공문체" }).click();
  await panel.getByRole("button", { name: "고친 글 받기" }).click();
  await panel.getByRole("button", { name: "취소" }).click();
  await expect(panel.getByText(/취소했습니다/)).toBeVisible();
  expect(await linesOf(page, KEY)).toEqual(before);
});

test("조합하던 글자까지 담아 보내고, 조합 중에 [적용]해도 그 글자를 잃지 않는다", async ({ page }) => {
  await write(page, KEY, "배수 상태를 점검한");
  await autosaved(page);
  await aiButton(page).click();
  const panel = page.getByTestId("rewrite-panel");
  await panel.getByRole("button", { name: "공문체" }).click();
  await boxOf(page, KEY).click();
  await lineEnd(page);
  const ime = await Ime.on(page);
  await ime.compose("다"); // 확정하지 않은 채
  const sent = page.waitForRequest("**/ai/rewrite");
  await panel.getByRole("button", { name: "고친 글 받기" }).click();
  expect((await sent).postDataJSON().blocks[0].runs).toEqual([{ text: "배수 상태를 점검한다", bold: false }]);
  await expect(panel.getByTestId("rewrite-result")).toBeVisible();
  await boxOf(page, KEY).click();
  await lineEnd(page);
  await ime.compose("가");
  await apply(page).click();
  await expect(panel.getByRole("alert")).toContainText("글이 바뀌어 적용하지 않았습니다");
  expect(await linesOf(page, KEY)).toEqual(["배수 상태를 점검한다가"]);
});

test("다른 화면과 부딪히면 적용하지 않는다", async ({ page, browser }) => {
  await two(page);
  await save(page);
  await boxOf(page, KEY).locator(":scope > p").first().click();
  const panel = await askAi(page);
  const other = await anotherScreen(browser, runId);
  await write(other, KEY, "다른 화면에서 쓴 글이다.");
  await save(other);
  await other.context().close();
  await boxOf(page, "objective").click();
  await lineEnd(page);
  await page.keyboard.insertText(" 이어 쓴다.");
  await expect(status(page)).toHaveAttribute("data-state", "conflict", { timeout: 15_000 });
  await expect(aiButton(page)).toBeDisabled();
  await apply(page).click();
  await expect(panel.getByRole("alert")).toContainText("어느 글을 쓸지 먼저 골라 주십시오");
  expect(await linesOf(page, KEY)).toEqual(OLD);
  await boxOf(page, KEY).locator(":scope > p").first().click();
  await panel.getByRole("button", { name: "고친 글 받기" }).click(); // 저장된 글이 달라졌으면 받지도 않는다
  await expect(panel.getByText("다른 화면에서", { exact: false }).last()).toBeVisible();
});

test("잠기면 적용하지 않는다", async ({ page }) => {
  await two(page);
  await boxOf(page, KEY).locator(":scope > p").first().click();
  const panel = await askAi(page);
  await page.route("**/working", (route) => route.fulfill({ status: 409, contentType: "application/problem+json", body: JSON.stringify({ title: "잠김", status: 409, code: "edit_locked", detail: "AI 검토 중입니다. 끝나면 고칠 수 있습니다." }) }));
  await boxOf(page, "objective").click();
  await page.keyboard.insertText("이어 쓴다. ");
  await expect(status(page)).toHaveAttribute("data-state", "locked", { timeout: 15_000 });
  await expect(aiButton(page)).toBeDisabled();
  await apply(page).click();
  await expect(panel.getByRole("alert")).toContainText("지금은 이 문서를 고칠 수 없어");
  expect(await linesOf(page, KEY)).toEqual(OLD);
});

test("고칠 수 없는 칸에는 단추가 닿지 않고, 좁은 화면에서 키보드만으로 받아 적용한다", async ({ page }) => {
  await two(page);
  const locked = (await serverDoc(page, runId)).cells.find((c) => c.state !== "editable")!;
  await cellOf(page, locked.key).click({ position: { x: 5, y: 5 } });
  await page.setViewportSize({ width: 390, height: 800 });
  await boxOf(page, KEY).locator(":scope > p").first().click();
  await aiButton(page).focus();
  await page.keyboard.press("Enter");
  const panel = page.getByTestId("rewrite-panel");
  await panel.getByRole("button", { name: "공문체" }).focus();
  await page.keyboard.press("Enter");
  await panel.getByRole("button", { name: "고친 글 받기" }).focus();
  await page.keyboard.press("Enter");
  await expect(panel.getByRole("heading", { name: /고친 글$/ })).toBeFocused();
  expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(0);
  await apply(page).focus();
  await page.keyboard.press("Enter");
  await expect(panel).toBeHidden();
  expect(await linesOf(page, KEY)).toEqual([FIXED[0], OLD[1]]);
  await save(page);
  const r = await page.request.get(`/v1/runs/${runId}/draft`);
  expect(r.ok()).toBeTruthy();
  expect(JSON.stringify(await r.json())).toContain(FIXED[0]!);
});

test("따르지 않은 요청을 한 줄로 말하고, 알림은 바뀐 자리를 원래 글과 나란히 보인다", async ({ page }) => {
  await write(page, KEY, "역 두 곳에서 배수 상태를 점검한다. 점검 기록을 정리한다.");
  await autosaved(page);
  await aiButton(page).click();
  const panel = page.getByTestId("rewrite-panel");
  await panel.getByRole("button", { name: "직접 입력" }).click();
  await panel.getByLabel("고칠 방법").fill("논문 출처를 넣어 줘");
  await panel.getByRole("button", { name: "고친 글 받기" }).click();
  await expect(panel.getByTestId("rewrite-result")).toBeVisible();
  await expect(panel.getByTestId("rewrite-notes")).toContainText("출처를 새로 넣지 않았습니다.");
  await expectNoRunWord(page);
  await expectNoInternalIds(page);
});
