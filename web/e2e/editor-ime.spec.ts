/** 편집 화면의 한글 조합 (ADR 0133) — 자리마다 글자가 빠지거나 겹치거나 순서가 바뀌지 않는지, 서버에 간 글도 같은지.
 *  크로미엄의 입력기 자리(CDP `Input.imeSetComposition`·`insertText`)를 쓴다. 다른 브라우저에는 이 길이 없어 손으로 본다
 *  (ADR 0133 "손으로 볼 것"). */
import { expect, test, type Page } from "@playwright/test";
import { autosaved, boxOf, cellOf, clear, hotkey, Ime, lineEnd, linesOf, lineStart, makeRun, move, openEditor, serverDoc, signIn, status, textsIn } from "./helpers-editor";

test.skip(({ browserName }) => browserName !== "chromium", "한글 조합 흉내는 크로미엄만");

let runId = "";
test.beforeAll(async ({ browser }) => {
  test.setTimeout(120_000);
  runId = await makeRun(browser);
});

async function start(page: Page) {
  await signIn(page);
  await openEditor(page, runId);
  return Ime.on(page);
}
const onServer = async (page: Page, key: string) => textsIn(await serverDoc(page, runId), key);

test("빈 줄·이어 치기·줄 바꿈 직후·칸의 처음과 끝", async ({ page }) => {
  const ime = await start(page);
  await clear(page, "method");
  await ime.type("검측 이력을 빠르게 이어 쳐도 글자가 그대로다");
  await page.keyboard.press("Enter");
  await ime.type("줄 바꿈 직후");
  expect(await linesOf(page, "method")).toEqual(["검측 이력을 빠르게 이어 쳐도 글자가 그대로다", "줄 바꿈 직후"]);

  // 가운데 빈 줄
  await page.keyboard.press("Enter");
  await page.keyboard.press("Enter");
  await ime.type("셋째");
  await move(page, "ArrowUp");
  await ime.type("빈 줄에");
  // 첫 문단의 처음, 마지막 문단의 끝
  await move(page, "ArrowUp");
  await move(page, "ArrowUp");
  await lineStart(page);
  await ime.type("맨앞 ");
  await boxOf(page, "method").locator("p").last().click();
  await lineEnd(page);
  await ime.type(" 맨끝");
  const want = ["맨앞 검측 이력을 빠르게 이어 쳐도 글자가 그대로다", "줄 바꿈 직후", "빈 줄에", "셋째 맨끝"];
  expect(await linesOf(page, "method")).toEqual(want);
  await autosaved(page);
  expect(await onServer(page, "method")).toEqual(want);
});

test("굵은 글씨 안 — 굵게가 이어지고 글은 한 덩어리다", async ({ page }) => {
  const ime = await start(page);
  await clear(page, "expected_technology");
  await ime.type("앞말 ");
  await hotkey(page, "b");
  await ime.type("굵은말");
  await hotkey(page, "b");
  await ime.type("을 넣어 문장을 넉넉히 길게 쓴다");
  await expect(boxOf(page, "expected_technology").locator("strong")).toHaveText("굵은말");
  for (let i = 0; i < "을 넣어 문장을 넉넉히 길게 쓴다".length; i++) await move(page, "ArrowLeft"); // 굵은말 끝
  await move(page, "ArrowLeft");
  await ime.type("속");
  await expect(boxOf(page, "expected_technology").locator("strong")).toHaveText("굵은속말");
  expect(await linesOf(page, "expected_technology")).toEqual(["앞말 굵은속말을 넣어 문장을 넉넉히 길게 쓴다"]);
  await autosaved(page);
  const cell = (await serverDoc(page, runId)).cells.find((c) => c.key === "expected_technology")!;
  expect(cell.blocks[0]!.runs).toEqual([
    { text: "앞말 ", bold: false },
    { text: "굵은속말", bold: true },
    { text: "을 넣어 문장을 넉넉히 길게 쓴다", bold: false },
  ]);
});

test("자동 저장이 오가는 동안 — 조합 중에는 보내지 않고, 응답이 와도 글이 바뀌지 않는다", async ({ page }) => {
  const ime = await start(page);
  await clear(page, "utilization");
  await autosaved(page);
  // 응답을 붙잡아 두고 그 사이에 조합한다
  let release = () => {};
  const held = new Promise<void>((r) => (release = r));
  const sent: number[] = [];
  await page.route("**/v1/editor/*/working", async (route) => {
    sent.push(Date.now());
    if (sent.length === 1) await held;
    await route.continue();
  });
  await ime.type("저장이 가는 ");
  await expect.poll(() => sent.length, { timeout: 5_000 }).toBe(1);
  await ime.type("동안에도 ");
  await ime.compose("ㅎ");
  await ime.compose("하");
  release();
  await page.waitForTimeout(300); // 응답이 조합 한가운데 닿는다
  await ime.compose("한");
  await page.waitForTimeout(2_500); // 자동 저장 때가 지났지만 조합 중이라 보내지 않는다
  expect(sent.length).toBe(1);
  await ime.commit("한");
  await ime.type("글");
  expect(await linesOf(page, "utilization")).toEqual(["저장이 가는 동안에도 한글"]);
  await autosaved(page);
  expect(await onServer(page, "utilization")).toEqual(["저장이 가는 동안에도 한글"]);

  // 한국어 입력기는 마지막 글자를 다음 글쇠까지 조합 상태로 둔다 — 손을 뗀 채 두어도 끝내 저장된다
  const before = sent.length;
  await ime.type(" 끝글");
  await ime.compose("ㅈ");
  await ime.compose("자");
  await expect.poll(() => sent.length, { timeout: 9_000 }).toBeGreaterThan(before);
  await expect.poll(() => onServer(page, "utilization")).toEqual(["저장이 가는 동안에도 한글 끝글자"]);
  await ime.compose("잔");
  await ime.commit("잔");
  expect(await linesOf(page, "utilization")).toEqual(["저장이 가는 동안에도 한글 끝글잔"]);
});

test("조합 중 Enter·Backspace·다른 칸 누르기", async ({ page }) => {
  const ime = await start(page);
  await clear(page, "expected_standing");
  // Enter — 입력기가 조합을 마친 뒤 줄을 나눈다
  await ime.type("첫줄이");
  await ime.compose("다");
  await ime.commit("다");
  await page.keyboard.press("Enter");
  await ime.type("둘");
  // Backspace — 조합 중인 글자를 한 겹씩 지운다
  await ime.compose("째");
  await ime.compose("ㅉ");
  await ime.compose("");
  await ime.type("줄");
  expect(await linesOf(page, "expected_standing")).toEqual(["첫줄이다", "둘줄"]);
  // 확정된 글자의 Backspace
  await page.keyboard.press("Backspace");
  expect(await linesOf(page, "expected_standing")).toEqual(["첫줄이다", "둘"]);
  // 조합 중 다른 칸을 누른다 — 치던 글자는 그 칸에 남고 새 칸에는 아무것도 섞이지 않는다
  await clear(page, "strategy_alignment");
  await ime.type("옮겨");
  await boxOf(page, "expected_standing").locator("p").last().click();
  await lineEnd(page);
  await ime.compose("ㅂ");
  await ime.compose("벗");
  await boxOf(page, "strategy_alignment").click();
  await ime.type("간다");
  expect(await linesOf(page, "expected_standing")).toEqual(["첫줄이다", "둘벗"]);
  expect((await linesOf(page, "strategy_alignment")).join("")).toMatch(/^(옮겨간다|간다옮겨|옮간다겨)$/);
  await autosaved(page);
  expect(await onServer(page, "expected_standing")).toEqual(["첫줄이다", "둘벗"]);
});

test("실행 취소 직후·조합 중 실행 취소", async ({ page }) => {
  const ime = await start(page);
  await clear(page, "objective");
  await ime.type("남길 글");
  await page.waitForTimeout(700); // 다른 묶음이 되게
  await ime.type(" 되돌릴 글");
  await hotkey(page, "z");
  await expect.poll(() => linesOf(page, "objective")).toEqual(["남길 글"]);
  await ime.type("자");
  await ime.type("랑");
  expect(await linesOf(page, "objective")).toEqual(["남길 글자랑"]);
  await ime.compose("ㅎ");
  await ime.compose("하");
  await page.getByRole("button", { name: "실행 취소" }).click();
  await page.waitForTimeout(200);
  await ime.type("끝");
  const [line] = await linesOf(page, "objective");
  expect(line).toMatch(/^남길 글.*끝$/);
  expect(line).not.toMatch(/[ㄱ-ㅎ]/); // 낱자가 남지 않는다
});

test("한 줄 칸 — Enter 는 다음 칸으로, 줄이 나뉘지 않는다", async ({ page }) => {
  const ime = await start(page);
  await clear(page, "title");
  await ime.type("선로 점검 자동화");
  await page.keyboard.press("Enter");
  await expect(boxOf(page, "policy_importance")).toBeFocused();
  await ime.type("정책 근거다");
  expect(await linesOf(page, "title")).toEqual(["선로 점검 자동화"]);
  expect(await linesOf(page, "policy_importance")).toEqual(["정책 근거다"]);
  await move(page, "ArrowUp");
  await expect(boxOf(page, "title")).toBeFocused();
});

test("목록 — 목록을 허용한 칸에서 (지금 두 문서에는 없다)", async ({ page }) => {
  await signIn(page);
  // 서버가 목록을 허용한 문서를 돌려준 것처럼 — K2 의 문서가 쓸 자리
  await page.route(`**/v1/editor/${runId}`, async (route) => {
    const r = await route.fetch();
    const doc = (await r.json()) as { cells: { key: string; allow: { blocks: string[] } }[] };
    for (const c of doc.cells) if (c.key === "method") c.allow.blocks = ["paragraph", "heading", "list"];
    await route.fulfill({ response: r, json: doc });
  });
  const saved: { cells: { key: string; blocks: unknown[] }[] }[] = [];
  await page.route("**/v1/editor/*/working", (route) => {
    saved.push(route.request().postDataJSON());
    return route.continue();
  });
  await openEditor(page, runId);
  const ime = await Ime.on(page);
  await boxOf(page, "method").click();
  await page.keyboard.press("ControlOrMeta+a");
  await page.keyboard.press("Backspace");
  await page.getByRole("button", { name: "목록", exact: true }).click();
  await ime.type("첫째 항목");
  await page.keyboard.press("Enter");
  await ime.type("둘째 항목");
  await expect(cellOf(page, "method").locator("li")).toHaveText(["첫째 항목", "둘째 항목"]);
  await expect.poll(() => saved.length, { timeout: 8_000 }).toBeGreaterThan(0);
  await expect(status(page)).not.toHaveAttribute("data-state", "saving");
  expect(saved.at(-1)!.cells[0]!.blocks).toMatchObject([
    { kind: "list", ordered: false, items: [[{ text: "첫째 항목", bold: false }], [{ text: "둘째 항목", bold: false }]] },
  ]);
  await page.unrouteAll({ behavior: "ignoreErrors" });
});
