/** 앞 화면에서 떠나며 보낸 저장이 **뒤늦게 닿아** 화면을 새로 그릴 때 (ADR 0136) — 사람이 시킨 일이 아니므로 하던 입력을 끊지 않는다.
 *  한글을 조합하는 동안에는 그대로 두고, 조합이 저절로 끝난 뒤에 커서 자리·빈 줄·굵게까지 이어서 그린다. */
import { expect, test, type Page } from "@playwright/test";
import { aiButton, autosaved, boxOf, cellOf, hotkey, Ime, lineEnd, lineStart, linesOf, makeRun, move, openEditor, save, serverDoc, signIn, stages, status, textsIn, write } from "./helpers-editor";

test.skip(({ browserName }) => browserName !== "chromium", "한글 조합 흉내는 크로미엄만");

const LATE = "뒤늦게 닿은 글이다.";
let run = "";
let plan = "";
let planPage = "";
test.beforeAll(async ({ browser }) => {
  test.setTimeout(150_000);
  run = await makeRun(browser);
  const page = await (await browser.newContext({ locale: "ko-KR" })).newPage();
  await signIn(page);
  const { project } = (await (await page.request.get(`/v1/runs/${run}/project`)).json()) as { project: { id: string } };
  await page.goto(`/projects/${project.id}`);
  await page.getByRole("link", { name: "연구계획서로 이어 쓰기" }).click();
  await page.getByRole("button", { name: "이어 쓰기 시작" }).click();
  await expect(page).toHaveURL(/\/plans\/d-[a-z0-9]+$/, { timeout: 60_000 });
  planPage = new URL(page.url()).pathname;
  plan = planPage.split("/").pop()!;
  await page.context().close();
});
test.beforeEach(async ({ page }) => {
  // 앞 화면의 저장을 기다려 주는 15초만 줄인다 — 다른 시각은 그대로(조합과 자동 저장의 때를 보는 시험이다)
  await page.addInitScript((wait) => {
    const real = window.setTimeout;
    window.setTimeout = ((f: TimerHandler, ms?: number, ...a: unknown[]) => real(f, ms === wait ? 1_000 : ms, ...a)) as typeof window.setTimeout;
  }, 15_000);
  await signIn(page);
});
test.afterEach(async ({ page }) => page.unrouteAll({ behavior: "ignoreErrors" }));

interface Doc { ref: string; from: string; late: string }
const proposal = (): Doc => ({ ref: run, from: `/runs/${run}/edit`, late: "objective" });
const planDoc = (): Doc => ({ ref: plan, from: planPage, late: "final_goal" });

/** `doc.late` 칸에 쓴 글의 저장이 아직 닿지 않은 채 다시 연 화면. 돌려주는 것을 부르면 그 저장이 닿는다 */
async function reopened(page: Page, doc: Doc): Promise<() => void> {
  await page.goto(doc.from);
  await page.getByRole("link", { name: "문서 모양으로 고치기" }).click();
  await expect(page.getByTestId("editor-doc")).toBeVisible();
  let arrive = () => {};
  const held = new Promise<void>((done) => (arrive = done));
  let first = true;
  await page.route("**/v1/editor/*/working", async (r) => {
    if (first) {
      first = false;
      await held;
    }
    await r.continue().catch(() => undefined);
  });
  await write(page, doc.late, LATE);
  await page.goBack();
  await expect(page).toHaveURL(new RegExp(`${doc.from}$`));
  await page.goForward();
  await expect(page.getByText("앞서 쓰던 글을 저장하고 있습니다")).toBeVisible();
  await expect(page.getByTestId("editor-doc")).toBeVisible({ timeout: 10_000 });
  expect(await linesOf(page, doc.late)).not.toEqual([LATE]);
  return arrive;
}
const base = async (page: Page, ...lines: string[]) => {
  await openEditor(page, run);
  await write(page, "method", lines[0]!);
  for (const line of lines.slice(1)) {
    await page.keyboard.press("Enter");
    await page.keyboard.insertText(line);
  }
  await write(page, "objective", "처음 목적이다.");
  await save(page);
};
/** 지금 그려진 칸에 표를 해 둔다 — 새로 그리면 사라진다 */
const tag = (page: Page, key: string) => cellOf(page, key).evaluate((el) => el.setAttribute("data-same", ""));
const same = (page: Page, key: string) => expect(cellOf(page, key)).toHaveAttribute("data-same", "");
const drawn = (page: Page, key: string) => expect(cellOf(page, key)).not.toHaveAttribute("data-same", "", { timeout: 15_000 });
const landed = async (page: Page, doc = proposal()) => expect.poll(async () => textsIn(await serverDoc(page, doc.ref), doc.late)).toEqual([LATE]);
/** 끝 — 두 글이 모두 화면과 서버에 있고, 부딪혔다거나 보관했다는 말이 없다 */
const joined = async (page: Page, method: string[]) => {
  await drawn(page, "method");
  expect(await linesOf(page, "objective")).toEqual([LATE]);
  expect(await linesOf(page, "method")).toEqual(method);
  await autosaved(page);
  const now = await serverDoc(page, run);
  expect(textsIn(now, "method")).toEqual(method.filter(Boolean));
  expect(textsIn(now, "objective")).toEqual([LATE]);
  await expect(page.getByTestId("editor-conflict")).toBeHidden();
  await expect(page.getByTestId("editor-mine")).toBeHidden();
};

test("쉬지 않고 이어 치는 중 — 글자마다 조합이 이어지고 하나도 빠지지 않는다", async ({ page }) => {
  await base(page, "처음 문장이다.");
  const arrive = await reopened(page, proposal());
  await boxOf(page, "method").click();
  await lineEnd(page);
  await tag(page, "method");
  const ime = await Ime.on(page);
  const text = "가나다라마바사아자차카타파하한글조합시험문장이길게이어진다";
  setTimeout(arrive, 500);
  await ime.type(text, 30);
  await landed(page);
  await ime.type("끝말", 30);
  await joined(page, [`처음 문장이다.${text}끝말`]);
});

test("마지막 글자를 쥔 채 멈춤 — 그대로 두고, 자동 저장은 부딪히지 않고 이어지며, 끝나면 그린다", async ({ page }) => {
  await base(page, "처음 문장이다.");
  const arrive = await reopened(page, proposal());
  await boxOf(page, "method").click();
  await lineEnd(page);
  await tag(page, "method");
  const ime = await Ime.on(page);
  await ime.type("앞");
  await ime.compose("ㅎ");
  await ime.compose("하");
  arrive();
  await landed(page);
  await expect.poll(async () => textsIn(await serverDoc(page, run), "method"), { timeout: 15_000 }).toEqual(["처음 문장이다.앞하"]); // 손을 뗀 지 5초
  await same(page, "method");
  await expect(page.getByTestId("editor-conflict")).toBeHidden();
  await expect(status(page)).toHaveAttribute("data-state", "auto");
  // 옛 글이 보이는 칸은 그릴 때까지 고칠 수 없다 — 늦게 닿은 글을 옛 글로 덮지 않게
  await expect(cellOf(page, "objective").locator("[contenteditable=true]")).toHaveCount(0);
  await ime.compose("한");
  await ime.commit("한");
  await drawn(page, "method");
  await expect(boxOf(page, "method")).toBeFocused();
  await ime.type("글");
  await joined(page, ["처음 문장이다.앞한글"]);
});

test("서버가 다듬는 글(겹친 빈칸)을 쥔 채 자동 저장됨 — 남이 바꾼 글로 보지 않고, 끝나면 묻지 않고 그린다", async ({ page }) => {
  await base(page, "처음 문장이다.");
  const arrive = await reopened(page, proposal());
  await boxOf(page, "method").click();
  await lineEnd(page);
  await tag(page, "method");
  await page.keyboard.insertText(" 두  칸 ");
  const ime = await Ime.on(page);
  await ime.compose("ㅎ");
  await ime.compose("하");
  arrive();
  await landed(page);
  await expect.poll(async () => textsIn(await serverDoc(page, run), "method"), { timeout: 15_000 }).toEqual(["처음 문장이다. 두 칸 하"]);
  await ime.commit("한");
  await drawn(page, "method");
  await expect(page.getByRole("dialog")).toBeHidden();
  expect(await linesOf(page, "objective")).toEqual([LATE]);
  await expect(cellOf(page, "objective").locator("[contenteditable=true]")).toHaveCount(1);
  await ime.type("글");
  await autosaved(page);
  expect(textsIn(await serverDoc(page, run), "method")).toEqual(["처음 문장이다. 두 칸 한글"]);
  await expect(page.getByTestId("editor-conflict")).toBeHidden();
});

test("조합 중 초점을 잃음 — 치던 글자는 그 칸에 남고, 옮겨 간 칸에서 이어 친다", async ({ page }) => {
  await base(page, "처음 문장이다.");
  const arrive = await reopened(page, proposal());
  await write(page, "utilization", "활용이다.");
  await boxOf(page, "method").click();
  await lineEnd(page);
  await tag(page, "method");
  const ime = await Ime.on(page);
  await ime.compose("ㅂ");
  await ime.compose("벗");
  arrive();
  await landed(page);
  await page.waitForTimeout(500);
  await same(page, "method");
  await boxOf(page, "utilization").click();
  await lineEnd(page);
  await drawn(page, "method");
  await expect(boxOf(page, "utilization")).toBeFocused();
  await ime.type("덧말");
  await joined(page, ["처음 문장이다.벗"]);
  expect(await linesOf(page, "utilization")).toEqual(["활용이다.덧말"]);
});

test("글쇠를 오래 누름 — 같은 글자가 조합되고 끝나기를 되풀이하는 동안 그리지 않는다", async ({ page }) => {
  await base(page, "처음 문장이다.");
  const arrive = await reopened(page, proposal());
  await boxOf(page, "method").click();
  await lineEnd(page);
  await tag(page, "method");
  const ime = await Ime.on(page);
  await ime.compose("ㅋ");
  arrive();
  await landed(page);
  for (let i = 0; i < 60; i++) {
    await ime.commit("ㅋ");
    await ime.compose("ㅋ");
    await page.waitForTimeout(15);
  }
  await same(page, "method");
  await ime.commit("ㅋ");
  await drawn(page, "method");
  for (let i = 0; i < 20; i++) await page.keyboard.press("Backspace"); // 새 화면에서도 이어 눌린다
  await joined(page, [`처음 문장이다.${"ㅋ".repeat(41)}`]);
});

test("빈 줄에 커서 — 빈 줄이 남고 그 자리에 이어 친다", async ({ page }) => {
  await base(page, "첫 줄이다.", "둘째 줄이다.");
  const arrive = await reopened(page, proposal());
  await boxOf(page, "method").locator("p").first().click();
  await lineEnd(page);
  await page.keyboard.press("Enter");
  await page.keyboard.press("Enter");
  await tag(page, "method");
  arrive();
  await drawn(page, "method");
  expect(await linesOf(page, "method")).toEqual(["첫 줄이다.", "", "", "둘째 줄이다."]);
  const ime = await Ime.on(page);
  await ime.type("사이글", 20);
  await joined(page, ["첫 줄이다.", "", "사이글", "둘째 줄이다."]);
  const blocks = (await serverDoc(page, run)).cells.find((c) => c.key === "method")!.blocks;
  expect(blocks).toHaveLength(3); // 빈 줄은 저장되지 않는다
});

test("줄 바꿈 직후의 조합·굵은 글씨 안", async ({ page }) => {
  await base(page, "굵은 말을 넣어 문장을 넉넉히 길게 이어서 쓴다.");
  const arrive = await reopened(page, proposal());
  await boxOf(page, "method").click();
  await page.waitForTimeout(250); // 초점을 받은 지 0.2초 안에 맨 앞으로 간 커서는 편집기가 브라우저의 것으로 보고 되돌린다
  await lineStart(page);
  await move(page, "Shift+ArrowRight");
  await move(page, "Shift+ArrowRight");
  await hotkey(page, "b");
  await lineEnd(page);
  await page.keyboard.press("Enter");
  await hotkey(page, "b"); // 새 줄에서 굵게를 켜 두고
  const ime = await Ime.on(page);
  await tag(page, "method");
  await ime.compose("ㅅ");
  await ime.compose("새");
  arrive();
  await landed(page);
  await page.waitForTimeout(400);
  await same(page, "method");
  await ime.commit("새");
  await drawn(page, "method");
  await ime.type("줄", 20);
  await hotkey(page, "b");
  await ime.type("에도 뒤에 굵지 않은 말을 넉넉히 길게 이어서 쓴다");
  await joined(page, ["굵은 말을 넣어 문장을 넉넉히 길게 이어서 쓴다.", "새줄에도 뒤에 굵지 않은 말을 넉넉히 길게 이어서 쓴다"]);
  await expect(boxOf(page, "method").locator("strong")).toHaveText(["굵은", "새줄"]);
});

test("표 칸 — 조합하는 동안 두고, 같은 칸 같은 글자 자리에서 이어 친다", async ({ page }) => {
  test.setTimeout(90_000);
  const goals = cellOf(page, "yearly_goals");
  await openEditor(page, plan);
  await goals.getByRole("button", { name: /줄 더하기$/ }).click();
  await goals.getByRole("textbox").last().fill("표 칸의 글");
  await write(page, "final_goal", "처음 목표다.");
  await save(page);
  const arrive = await reopened(page, planDoc());
  await goals.getByRole("button", { name: /줄 더하기$/ }).click(); // 빈 새 줄도 남아야 한다
  const count = await goals.getByRole("textbox").count();
  const box = goals.getByRole("textbox").filter({ hasText: "표 칸의 글" });
  await box.click();
  await box.evaluate((el) => (el as HTMLTextAreaElement).setSelectionRange(2, 2));
  await tag(page, "yearly_goals");
  const ime = await Ime.on(page);
  for (const s of stages("속")) await ime.compose(s);
  arrive();
  await landed(page, planDoc());
  await page.waitForTimeout(400);
  await same(page, "yearly_goals");
  await ime.commit("속");
  await drawn(page, "yearly_goals");
  await ime.type("글", 20);
  expect(await page.evaluate(() => (document.activeElement as HTMLTextAreaElement).value)).toBe("표 속글칸의 글");
  await expect(goals.getByRole("textbox")).toHaveCount(count);
  expect(await linesOf(page, "final_goal")).toEqual([LATE]);
  await autosaved(page);
  await expect(page.getByTestId("editor-conflict")).toBeHidden();
  expect(JSON.stringify((await serverDoc(page, plan)).cells.find((c) => c.key === "yearly_goals"))).toContain("표 속글칸의 글");
});

test("AI 고치기에 요청을 적는 동안 — 패널을 닫을 때까지 두고, 적던 글이 사라지지 않는다", async ({ page }) => {
  await base(page, "처음 문장이다.");
  const arrive = await reopened(page, proposal());
  await boxOf(page, "method").click();
  await aiButton(page).click();
  const panel = page.getByTestId("rewrite-panel");
  await panel.getByRole("button", { name: "직접 입력" }).click();
  await panel.getByRole("textbox").click();
  await tag(page, "method");
  const ime = await Ime.on(page);
  await ime.type("짧고 분명하게");
  arrive();
  await landed(page);
  await ime.type(" 써");
  await ime.compose("ㅈ");
  await ime.compose("주");
  await page.waitForTimeout(500);
  await ime.commit("줘");
  await page.waitForTimeout(500);
  await same(page, "method");
  await expect(panel.getByRole("textbox")).toHaveValue("짧고 분명하게 써줘");
  await panel.getByRole("button", { name: "그만" }).click();
  await drawn(page, "method");
  expect(await linesOf(page, "objective")).toEqual([LATE]);
  await expect(page.getByTestId("editor-conflict")).toBeHidden();
});

test("같은 칸을 조합하던 중이면 — 끝난 뒤에 두 글을 견주게 하고, 쓰던 글은 화면에 남는다", async ({ page }) => {
  await base(page, "처음 문장이다.");
  const arrive = await reopened(page, proposal());
  await boxOf(page, "objective").click();
  await lineEnd(page);
  const ime = await Ime.on(page);
  await ime.type("덧붙");
  await ime.compose("이");
  arrive();
  await landed(page);
  const compare = page.getByRole("dialog", { name: "내 글과 저장된 글 비교" });
  await page.waitForTimeout(800);
  await expect(compare).toBeHidden();
  await ime.commit("임");
  await expect(compare).toBeVisible();
  await expect(compare).toContainText("처음 목적이다.덧붙임");
  await expect(compare).toContainText(LATE);
  expect(await linesOf(page, "objective")).toEqual(["처음 목적이다.덧붙임"]);
});
