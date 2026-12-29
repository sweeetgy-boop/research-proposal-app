/** 보면서 고치는 편집 화면 (ADR 0133) — 고치기·자동 저장·새 버전·되돌리기·충돌·끊김·붙여넣기·한글 파일. 가짜 모드. */
import { expect, test, type Page } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";
import { expectNoRunWord, subnav } from "./helpers";
import { expectNoInternalIds } from "./helpers-text";
import { autosaved, boxOf, cellOf, clear, hotkey, hwpxLines, lineEnd, linesOf, makeRun, openEditor, serverDoc, signIn, status, textsIn } from "./helpers-editor";

const SHOTS = process.env.RRA_EDITOR_SHOTS ?? "";
const shot = async (page: Page, name: string) => {
  if (!SHOTS) return;
  fs.mkdirSync(SHOTS, { recursive: true });
  await page.screenshot({ path: path.join(SHOTS, `${name}.png`) });
};

let runId = "";
test.beforeAll(async ({ browser }) => {
  test.setTimeout(120_000);
  runId = await makeRun(browser);
});
test.beforeEach(async ({ page }) => signIn(page));
test.afterEach(async ({ page }) => page.unrouteAll({ behavior: "ignoreErrors" }));

const save = async (page: Page) => {
  await page.getByRole("button", { name: "저장", exact: true }).click();
  await expect(status(page)).toHaveText("모두 저장됨");
};
/** 글 칸에 글을 새로 쓴다 */
const write = async (page: Page, key: string, text: string) => {
  await clear(page, key);
  await page.keyboard.insertText(text);
};

test("④ 에서 들어와 고치고 저장 → 새 버전 → 이전 버전으로 되돌리기", async ({ page }) => {
  await page.goto(`/runs/${runId}/edit`);
  await page.getByRole("link", { name: "문서 모양으로 고치기" }).click();
  await expect(page).toHaveURL(new RegExp(`/editor/${runId}$`));
  await expect(page.getByTestId("editor-doc")).toBeVisible();
  const first = await serverDoc(page, runId);
  const old = textsIn(first, "objective");

  // 서식의 칸 순서와 제목 그대로
  expect(await page.locator("[data-cell]").evaluateAll((els) => els.map((e) => (e as HTMLElement).dataset.cell))).toEqual(first.cells.map((c) => c.key));
  // 고칠 수 없는 칸 — 까닭이 보이고 글 넣는 자리가 없다
  for (const c of first.cells.filter((x) => x.state !== "editable")) {
    await expect(cellOf(page, c.key).locator("p").first()).toContainText(/칸|합니다|않습니다/);
    await expect(cellOf(page, c.key).locator("[contenteditable=true], input, textarea")).toHaveCount(0);
  }

  await write(page, "objective", "점검 시간을 줄이는 방법을 찾는다.");
  await autosaved(page);
  expect((await serverDoc(page, runId)).version).toBe(first.version);
  await save(page);
  const saved = await serverDoc(page, runId);
  expect(saved.version).toBe(first.version + 1);
  expect(textsIn(saved, "objective")).toEqual(["점검 시간을 줄이는 방법을 찾는다."]);
  await expectNoRunWord(page);
  await expectNoInternalIds(page);

  await page.getByRole("button", { name: "이전 버전" }).click();
  const dialog = page.getByRole("dialog", { name: "이전 버전" });
  await dialog.getByRole("button", { name: new RegExp(`^v${first.version} `) }).click();
  await expect(dialog.getByTestId("version-preview")).toContainText(old[0]!);
  await shot(page, "editor-versions");
  await dialog.getByRole("button", { name: `v${first.version}(으)로 되돌리기` }).click();
  await expect(dialog).toBeHidden();
  await expect.poll(() => linesOf(page, "objective")).toEqual(old);
  expect((await serverDoc(page, runId)).version).toBe(first.version + 2);
});

test("굵게 — 나가지 않는 굵게는 풀리고 까닭이 보인다, 허용하지 않은 꾸밈은 막힌다", async ({ page }) => {
  await openEditor(page, runId);
  await write(page, "method", "이 문장은 전체를 굵게 한다");
  await page.keyboard.press("ControlOrMeta+a");
  await hotkey(page, "b");
  await expect(boxOf(page, "method").locator("strong")).toHaveCount(1);
  await expect(page.getByRole("button", { name: "굵게" })).toHaveAttribute("aria-pressed", "true");
  await expect(page.getByTestId("editor-messages")).toContainText("굵게를 풀었습니다");
  await expect(boxOf(page, "method").locator("strong")).toHaveCount(0);
  await hotkey(page, "i");
  await expect(page.getByTestId("editor-messages")).toContainText("기울임은(는) 한글 파일로 나가지 않아");
  expect(await boxOf(page, "method").innerHTML()).not.toMatch(/<(em|i|u|span)\b/);
  // 한 줄 칸은 굵게가 없다
  await boxOf(page, "title").click();
  await expect(page.getByRole("button", { name: "굵게" })).toBeDisabled();
});

test("붙여넣기 — 문단과 굵게만 남기고 뺀 꾸밈을 알린다", async ({ page }) => {
  await openEditor(page, runId);
  await clear(page, "method");
  await boxOf(page, "method").evaluate((el) => {
    const data = new DataTransfer();
    data.setData(
      "text/html",
      `<style>p{color:red}</style><h2>제목 줄</h2><p style="color:red">첫 문단은 <b>굵은 말</b>과 <i>기울인 말</i>이 있는 넉넉한 글</p><ul><li>항목 하나</li></ul><table><tr><td>표</td><td>칸</td></tr></table><img src="x" onerror="window.__hit=1"><script>window.__hit=1</script>`,
    );
    data.setData("text/plain", "대신 쓰는 글");
    el.dispatchEvent(new ClipboardEvent("paste", { clipboardData: data, bubbles: true, cancelable: true }));
  });
  expect(await linesOf(page, "method")).toEqual(["제목 줄", "첫 문단은 굵은 말과 기울인 말이 있는 넉넉한 글", "항목 하나", "표 칸"]);
  await expect(boxOf(page, "method").locator("strong")).toHaveText("굵은 말");
  await expect(page.getByTestId("editor-messages")).toContainText("붙여 넣은 글에서 한글 파일로 나가지 않는 꾸밈을 뺐습니다");
  for (const what of ["글꼴·글자 색", "기울임", "그림", "제목", "목록", "표"]) await expect(page.getByTestId("editor-messages")).toContainText(what);
  expect(await page.evaluate(() => (window as unknown as { __hit?: number }).__hit)).toBeUndefined();
  await autosaved(page);
  expect(textsIn(await serverDoc(page, runId), "method")).toHaveLength(4);
});

test("실행 취소 — 어느 칸에 있든 마지막에 고친 것부터", async ({ page }) => {
  await openEditor(page, runId);
  const [a, b] = [await linesOf(page, "expected_standing"), await linesOf(page, "expected_technology")];
  await boxOf(page, "expected_standing").locator("p").last().click();
  await lineEnd(page);
  await page.keyboard.insertText(" 가");
  await boxOf(page, "expected_technology").locator("p").last().click();
  await lineEnd(page);
  await page.keyboard.insertText(" 나");
  await boxOf(page, "title").click();
  await hotkey(page, "z");
  expect(await linesOf(page, "expected_technology")).toEqual(b);
  await expect(boxOf(page, "expected_technology")).toBeFocused();
  await hotkey(page, "z");
  expect(await linesOf(page, "expected_standing")).toEqual(a);
  await page.getByRole("button", { name: "다시 실행" }).click();
  expect((await linesOf(page, "expected_standing")).at(-1)).toMatch(/ 가$/);
  await hotkey(page, "z");
  await autosaved(page);
});

test("두 화면 충돌 — 내 글은 남고, 비교해서 고른 칸만 최신에 얹는다", async ({ page, browser }) => {
  await openEditor(page, runId);
  await write(page, "utilization", "처음 글이다.");
  await save(page);
  const other = await (await browser.newContext({ locale: "ko-KR" })).newPage();
  await signIn(other);
  await openEditor(other, runId);
  await write(other, "utilization", "다른 화면의 글이다.");
  await write(other, "expected_management", "다른 화면이 고친 효과다.");
  await save(other);

  await write(page, "utilization", "내 글이다.");
  await expect(page.getByTestId("editor-conflict")).toContainText("다른 화면에서 고쳤습니다", { timeout: 10_000 });
  expect(await linesOf(page, "utilization")).toEqual(["내 글이다."]);
  expect(textsIn(await serverDoc(page, runId), "utilization")).toEqual(["다른 화면의 글이다."]); // 덮어쓰지 않았다
  await expect(page.getByRole("button", { name: "저장", exact: true })).toBeDisabled();
  // 충돌 중에도 이어 쓸 수 있고, 그 글도 비교에 나온다
  await boxOf(page, "utilization").click();
  await lineEnd(page);
  await page.keyboard.insertText(" 더 쓴 글.");

  await page.getByRole("button", { name: "비교하고 고르기" }).first().click();
  const dialog = page.getByRole("dialog", { name: "내 글과 저장된 글 비교" });
  await expect(dialog.getByTestId("compare-row")).toHaveCount(1);
  await expect(dialog).toContainText("내 글이다. 더 쓴 글.");
  await expect(dialog).toContainText("다른 화면의 글이다.");
  await shot(page, "editor-compare");
  await dialog.getByRole("button", { name: "고른 1칸을 최신 글에 얹기" }).click();
  await expect.poll(() => linesOf(page, "utilization")).toEqual(["내 글이다. 더 쓴 글."]);
  expect(await linesOf(page, "expected_management")).toEqual(["다른 화면이 고친 효과다."]); // 남의 고침은 그대로
  await expect(page.getByTestId("editor-mine")).toBeHidden();
  await save(page);
  const doc = await serverDoc(page, runId);
  expect(textsIn(doc, "utilization")).toEqual(["내 글이다. 더 쓴 글."]);
  expect(textsIn(doc, "expected_management")).toEqual(["다른 화면이 고친 효과다."]);

  // 최신만 열어도 내 글은 보관된다
  await openEditor(other, runId);
  await write(other, "utilization", "또 다른 글이다.");
  await save(other);
  await write(page, "utilization", "두 번째 내 글이다.");
  await expect(page.getByTestId("editor-conflict")).toBeVisible({ timeout: 10_000 });
  await page.getByRole("button", { name: "최신 글 열기" }).click();
  await expect.poll(() => linesOf(page, "utilization")).toEqual(["또 다른 글이다."]);
  await expect(page.getByTestId("editor-mine")).toBeVisible();
  await page.getByRole("button", { name: "내 글 버리기" }).click();
  await expect(page.getByTestId("editor-mine")).toBeHidden();
  await other.context().close();
});

test("저장하지 않은 이전 글(leftover) — 보이고, 지울 수 있다", async ({ page }) => {
  await openEditor(page, runId);
  await write(page, "utilization", "자동 저장만 해 둔 글이다.");
  await autosaved(page);
  // 다른 길로 새 버전이 생긴다 — 기존 편집 주소
  const { version } = await serverDoc(page, runId);
  const headers = { "X-RRA-CSRF": await page.evaluate(() => sessionStorage.getItem("rra-csrf") ?? "") };
  const r = await page.request.post(`/v1/runs/${runId}/edits`, { headers, data: { base_version: version, sections: [{ section: "utilization", texts: ["기존 화면에서 고친 글이다."] }] } });
  expect(r.ok(), await r.text()).toBeTruthy();
  await openEditor(page, runId);
  expect(await linesOf(page, "utilization")).toEqual(["기존 화면에서 고친 글이다."]);
  const old = page.getByTestId("editor-leftover");
  await old.getByText(/고치던 글/).click();
  await expect(old).toContainText("자동 저장만 해 둔 글이다.");
  // 비교하고 가져온다 — 지금 고치던 글은 그대로
  await write(page, "expected_standing", "가져오기 전에 쓴 글이다.");
  await old.getByRole("button", { name: "비교하고 가져오기" }).click();
  await page.getByRole("dialog", { name: "이전 글과 저장된 글 비교" }).getByRole("button", { name: "고른 1칸을 최신 글에 얹기" }).click();
  await expect.poll(() => linesOf(page, "utilization")).toEqual(["자동 저장만 해 둔 글이다."]);
  expect(await linesOf(page, "expected_standing")).toEqual(["가져오기 전에 쓴 글이다."]);
  await old.getByRole("button", { name: "지우기" }).click();
  await expect(old).toBeHidden();
  expect((await serverDoc(page, runId)).leftover).toEqual([]);
  // 지운 뒤에도 이어서 고치고 저장할 수 있다
  await write(page, "utilization", "지운 뒤 쓴 글이다.");
  await save(page);
});

test("끊김 — 이어 쓸 수 있고, 다시 이어지면 저장된다. 나가려 하면 붙잡는다", async ({ page }) => {
  await openEditor(page, runId);
  await page.route("**/v1/editor/**", (route) => route.abort("internetdisconnected"));
  await write(page, "strategy_alignment", "끊긴 동안 쓴 글이다.");
  await expect(status(page)).toHaveAttribute("data-state", "offline", { timeout: 10_000 });
  await lineEnd(page);
  await page.keyboard.insertText(" 이어 쓴 글.");
  expect(await linesOf(page, "strategy_alignment")).toEqual(["끊긴 동안 쓴 글이다. 이어 쓴 글."]);

  await page.getByRole("link", { name: "기존 화면으로" }).click();
  const ask = page.getByRole("dialog", { name: "저장하지 못한 글이 있습니다" });
  await expect(ask).toBeVisible();
  await ask.getByRole("button", { name: "머물기" }).click();
  await expect(page).toHaveURL(/\/editor\//);
  expect(await linesOf(page, "strategy_alignment")).toEqual(["끊긴 동안 쓴 글이다. 이어 쓴 글."]);

  // 그래도 나가면 이 창이 열려 있는 동안 보관했다가 다시 열 때 보인다
  await page.getByRole("link", { name: "기존 화면으로" }).click();
  const lost = page.waitForEvent("requestfailed", (r) => r.url().includes("/v1/editor/"));
  await ask.getByRole("button", { name: "그래도 나가기" }).click();
  await expect(page).toHaveURL(/\/edit$/);
  await lost;
  await page.waitForTimeout(500); // 떠나면서 보낸 것까지 끊긴 뒤에 잇는다
  await page.unrouteAll({ behavior: "ignoreErrors" });
  await page.goBack();
  await expect(page.getByTestId("editor-mine")).toBeVisible();
  await page.getByRole("button", { name: "비교하고 고르기" }).click();
  await page.getByRole("button", { name: "고른 1칸을 최신 글에 얹기" }).click();
  await autosaved(page);
  expect(textsIn(await serverDoc(page, runId), "strategy_alignment")).toEqual(["끊긴 동안 쓴 글이다. 이어 쓴 글."]);

  // 저절로 다시 잇기
  await page.route("**/v1/editor/**", (route) => route.abort("internetdisconnected"));
  await lineEnd(page);
  await boxOf(page, "strategy_alignment").click();
  await page.keyboard.insertText("새");
  await expect(status(page)).toHaveAttribute("data-state", "offline", { timeout: 10_000 });
  await page.unrouteAll({ behavior: "ignoreErrors" });
  await autosaved(page);
});

test("바로 나가기 — 치자마자 다른 화면으로 가도 마지막 글이 저장된다", async ({ page }) => {
  await openEditor(page, runId);
  await write(page, "tech_importance", "치자마자 나간 글이다.");
  await page.getByRole("link", { name: "기존 화면으로" }).click();
  await expect(page).toHaveURL(/\/edit$/);
  expect(textsIn(await serverDoc(page, runId), "tech_importance")).toEqual(["치자마자 나간 글이다."]);
  // 뒤로 가기(붙잡을 수 없는 길)도 — 떠나면서 보낸다
  await page.goBack();
  await expect(page.getByTestId("editor-doc")).toBeVisible();
  await write(page, "tech_importance", "뒤로 간 글이다.");
  await page.goBack();
  await expect.poll(async () => textsIn(await serverDoc(page, runId), "tech_importance")).toEqual(["뒤로 간 글이다."]);
});

test("로그인이 풀려도 쓰던 글이 남고, 다시 로그인하면 이어서 저장한다", async ({ page }) => {
  await openEditor(page, runId);
  await page.context().clearCookies();
  await write(page, "expected_standing", "로그인이 풀린 뒤 쓴 글이다.");
  await expect(status(page)).toHaveAttribute("data-state", "login", { timeout: 10_000 });
  expect(await linesOf(page, "expected_standing")).toEqual(["로그인이 풀린 뒤 쓴 글이다."]);
  await page.getByRole("button", { name: "다시 로그인" }).click();
  const dialog = page.getByRole("dialog", { name: "로그인" });
  await dialog.getByRole("tab", { name: "철도연구원 직원(사번)" }).click();
  await dialog.getByLabel("사번", { exact: true }).fill("E2E-0002");
  await dialog.getByRole("button", { name: "로그인", exact: true }).click();
  await autosaved(page);
  expect(textsIn(await serverDoc(page, runId), "expected_standing")).toEqual(["로그인이 풀린 뒤 쓴 글이다."]);
});

test("좁은 화면(390px)·키보드만 — 넘치지 않고, 단추와 칸에 이름이 있고, 칸을 ↑↓ 로 오간다", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 800 });
  await openEditor(page, runId);
  expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(0);
  await shot(page, "editor-mobile");
  for (const name of ["실행 취소", "다시 실행", "굵게", "이전 버전", "저장"]) await expect(page.getByRole("button", { name, exact: true })).toBeVisible();
  for (const title of ["연구과제명", "연구목적", "연구 방법 및 주요내용"]) await expect(page.getByRole("textbox", { name: new RegExp(`^${title}`) })).toBeVisible();
  // 탭으로 첫 칸에 닿고, 고칠 수 없는 칸은 건너뛴다
  await page.getByRole("button", { name: "이전 버전" }).focus();
  for (let i = 0; i < 3 && !(await boxOf(page, "title").evaluate((el) => el === document.activeElement)); i++) await page.keyboard.press("Tab");
  await expect(boxOf(page, "title")).toBeFocused();
  await page.keyboard.press("Tab");
  await expect(boxOf(page, "policy_importance")).toBeFocused();
  await page.keyboard.press("ArrowDown");
  await expect(boxOf(page, "tech_importance")).toBeFocused();
  await page.keyboard.insertText("키보드로 쓴 글 ");
  await hotkey(page, "s");
  await expect(status(page)).toHaveText("모두 저장됨");
});

test("한글 파일의 글 = 화면의 글", async ({ page }) => {
  test.setTimeout(120_000);
  await openEditor(page, runId);
  await write(page, "objective", "첫 문단은 화면에서 쓴 글이다.");
  await page.keyboard.press("Enter");
  await page.keyboard.insertText("둘째 문단은 기호 <3>과 A&B를 담는다.");
  await write(page, "method", "선로 자료를 모아 나눈다.");
  await save(page);
  const doc = await serverDoc(page, runId);
  const shown = new Map<string, string[]>();
  for (const c of doc.cells.filter((x) => x.state === "editable")) shown.set(c.key, (await linesOf(page, c.key)).filter(Boolean));

  await page.getByRole("link", { name: "기존 화면으로" }).click();
  await subnav(page, "최종 검토").click();
  await page.getByRole("button", { name: "최종 검토 요청" }).click();
  await expect(page.getByRole("heading", { name: /AI 최종 검토/ })).toBeVisible({ timeout: 30_000 });
  await subnav(page, "최종 마무리").click();
  await expect(page.getByRole("radio", { name: "응용연구" })).toBeChecked();
  await page.getByLabel("제안자 성명").fill("홍길동");
  const file = page.waitForEvent("download");
  await page.getByRole("button", { name: "HWPX 내려받기" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "그대로 진행" }).click();
  const lines = hwpxLines(fs.readFileSync(await (await file).path()));
  for (const [key, texts] of shown) {
    const at = texts.map((t) => lines.findIndex((l) => l === t || l === `○ ${t}` || (key === "title" && l.includes(t))));
    expect(at.every((i) => i >= 0), `${key}: ${JSON.stringify(texts)} 가 한글 파일에 그대로 있다\n${lines.join("\n")}`).toBe(true);
    expect(at).toEqual([...at].sort((x, y) => x - y));
  }
  expect(shown.get("objective")).toHaveLength(2);
});
