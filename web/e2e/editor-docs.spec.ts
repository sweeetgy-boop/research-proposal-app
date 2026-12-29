/** 편집 화면 — 제안서·연구계획서 밖의 문서 아홉 종류 (ADR 0136). 문서마다 그 기능의 화면에서 만들어 [문서 모양으로 고치기]로 들어가
 *  고치고, 화면의 글이 저장된 글·내려받은 파일과 같은지 본다. 자료는 모두 지어낸 것이다. */
import path from "node:path";
import { expect, test, type Page } from "@playwright/test";
import { expectNoRunWord } from "./helpers";
import { expectNoInternalIds } from "./helpers-text";
import { aiButton, autosaved, boxOf, cellOf, fixByAi, hwpxLines, Ime, lineEnd, lineStart, linesOf, makeRun, move, openEditor, pptxLines, save, serverDoc, signIn, textsIn } from "./helpers-editor";

const FIXTURES = path.resolve(import.meta.dirname, "fixtures");
let runId = "";
let projectId = "";
test.beforeAll(async ({ browser }) => {
  test.setTimeout(120_000);
  runId = await makeRun(browser);
  const page = await browser.newPage();
  await signIn(page);
  projectId = ((await (await page.request.get(`/v1/runs/${runId}/project`)).json()) as { project: { id: string } }).project.id;
  await page.close();
});

/** 그 기능의 화면에서 편집 화면으로 */
async function enter(page: Page): Promise<string> {
  await page.getByRole("link", { name: "문서 모양으로 고치기" }).click();
  await expect(page.getByTestId("editor-doc")).toBeVisible();
  await expectNoRunWord(page);
  await expectNoInternalIds(page);
  // 잠긴 칸에는 쓸 자리가 없고 까닭이 보인다
  const locked = page.locator('[data-cell]:not([data-state="editable"])');
  await expect(locked.locator("[contenteditable=true], input, textarea")).toHaveCount(0);
  expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(0);
  return /\/editor\/([^/?#]+)/.exec(page.url())![1]!;
}

/** 칸의 마지막 문단 끝에 한글을 조합해 이어 쓴다 */
async function add(page: Page, key: string, text: string) {
  await boxOf(page, key).locator(":scope > p").last().click();
  await lineEnd(page);
  const ime = await Ime.on(page);
  await ime.type(text);
}

/** 화면의 글 = 저장된 글 = 파일의 글 */
async function sameEverywhere(page: Page, ref: string, file: string) {
  const doc = await serverDoc(page, ref);
  const r = await page.request.get(file);
  expect(r.ok(), await r.text().catch(() => "")).toBeTruthy();
  const lines = file.endsWith("pptx") ? pptxLines(await r.body()) : hwpxLines(await r.body());
  const whole = lines.join("\n");
  for (const c of doc.cells.filter((x) => x.state === "editable" && ["line", "lines"].includes(x.shape))) {
    const shown = (await linesOf(page, c.key)).map((t) => t.trim()).filter(Boolean);
    expect(shown, c.key).toEqual(textsIn(doc, c.key));
    for (const text of shown) expect(whole, c.key).toContain(text);
  }
  for (const c of doc.cells.filter((x) => x.state === "editable" && x.shape === "table")) {
    const values = await cellOf(page, c.key).locator("textarea").evaluateAll((els) => els.map((e) => (e as HTMLTextAreaElement).value.trim()));
    for (const text of values.filter(Boolean)) expect(whole, c.key).toContain(text);
  }
  return lines;
}
/** docs/history/screens 에 두는 그림 — RRA_EDITOR_SHOTS 를 줄 때만 */
const shot = async (page: Page, name: string) => {
  if (!process.env.RRA_EDITOR_SHOTS) return;
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.screenshot({ path: path.join(process.env.RRA_EDITOR_SHOTS, `${name}.png`), fullPage: true });
};
const SAID = " 화면에서 이어 쓴 말이다.";

test("연구동향보고서 — 출처 번호는 문단에 붙어 다니고, 출처 없는 새 문장은 까닭과 함께 저장되지 않는다", async ({ page }) => {
  await signIn(page);
  await page.goto("/trends");
  const form = page.getByRole("form", { name: "새 연구동향보고서" });
  await form.getByLabel("주제").fill("궤도 점검");
  await form.getByRole("button", { name: "보고서 만들기" }).click();
  await expect(page).toHaveURL(/\/trends\/d-[0-9a-f]{12}$/, { timeout: 30_000 });
  // 고치는 중에는 들어가지 않는다 — 저장하지 않은 글이 넘어가지 않는다
  await page.getByRole("button", { name: /고치기$/ }).first().click();
  await expect(page.getByRole("link", { name: "문서 모양으로 고치기" })).toHaveCount(0);
  await page.getByRole("button", { name: "취소" }).first().click();
  const ref = await enter(page);

  const key = (await serverDoc(page, ref)).cells.find((c) => c.state === "editable")!.key;
  const first = boxOf(page, key).locator(":scope > p").first();
  const mark = await first.getAttribute("data-mark");
  expect(mark).toMatch(/^(\[\d+\])+$/);
  const before = await linesOf(page, key);
  // 문단 맨 앞에서 나누지 않고 가운데서 — 뒤 조각은 저장한 뒤 같은 출처를 받는다
  await first.click();
  // 칸에 처음 들어간 직후(약 0.2초)에는 브라우저가 줄 처음으로 가는 글쇠를 받지 않는다 — 간 것을 확인하고 이어 간다
  await expect(async () => {
    await lineStart(page);
    expect(await page.evaluate(() => getSelection()!.anchorOffset)).toBe(0);
  }).toPass();
  for (let i = 0; i < 4; i++) await move(page, "ArrowRight");
  await page.keyboard.press("Enter");
  await save(page);
  await expect(boxOf(page, key).locator(":scope > p").nth(1)).toHaveAttribute("data-mark", mark!);
  expect((await linesOf(page, key)).slice(0, 2).join("").replace(/\s/g, "")).toBe(before[0]!.replace(/\s/g, ""));
  await add(page, key, SAID);
  const cited = await boxOf(page, key).locator(":scope > p").last().getAttribute("data-mark");
  await fixByAi(page, key); // 고친 뒤에도 출처를 잃지 않는다
  await expect(boxOf(page, key).locator(":scope > p").last()).toHaveAttribute("data-mark", cited!);
  await save(page);
  await expect(boxOf(page, key).locator(":scope > p").last()).toHaveAttribute("data-mark", cited!);
  const lines = await sameEverywhere(page, ref, `/v1/trends/${ref}/hwpx`);
  await shot(page, "2026-12-30-editor-docs-trend");
  // 화면의 문단 + 번호 = 파일의 줄
  for (const p of await boxOf(page, key).locator(":scope > p").all()) expect(lines.join("\n")).toContain(`${(await p.textContent())!.trim()} ${await p.getAttribute("data-mark")}`);

  await boxOf(page, key).locator(":scope > p").last().click();
  await lineEnd(page);
  await page.keyboard.press("Enter");
  await page.keyboard.insertText("출처 없이 새로 쓴 문장이다.");
  await page.getByRole("button", { name: "저장", exact: true }).click();
  await expect(page.getByRole("alert").filter({ hasText: "출처 번호가 없는 문장" })).toBeVisible();
  expect(textsIn(await serverDoc(page, ref), key).join()).toContain("화면에서 이어 쓴 말이");
});

test("특허 문서 셋 — 발명자 칸은 잠겨 있고, 저장하면 부호 점검이 다시 돌고, 청구항 번호는 화면과 파일이 같다", async ({ page }) => {
  test.setTimeout(180_000);
  await signIn(page);
  await page.goto("/patents");
  await page.getByLabel("과제", { exact: true }).selectOption(projectId);
  await page.getByRole("button", { name: "선행기술 조사 시작" }).click();
  await expect(page).toHaveURL(/\/patents\/d-[0-9a-f]{12}$/, { timeout: 60_000 });
  const prior = await enter(page);
  await expect(cellOf(page, "banner")).toContainText("변리사 검토용 초안");
  await add(page, "summary", SAID);
  await fixByAi(page, "summary");
  await cellOf(page, "comparisons").getByRole("textbox").first().fill("화면에서 적은 공통점");
  await expect(aiButton(page)).toHaveCount(0); // 표 칸에는 없다
  await save(page);
  const lines = await sameEverywhere(page, prior, `/v1/patents/${prior}/hwpx`);
  expect(lines[0]).toContain("변리사 검토용 초안");

  await page.getByRole("link", { name: "기존 화면으로" }).click();
  await expect(page.getByLabel("요약 (한 줄에 한 문장)")).toHaveValue(/화면에서 이어 쓴 말이다/);
  await page.getByRole("button", { name: "직무발명 신고서 초안 만들기" }).click();
  await expect(page.getByText("2. 직무발명 신고서 초안", { exact: true })).toBeVisible({ timeout: 60_000 });
  const disclosure = await enter(page);
  await expect(cellOf(page, "inventors")).toHaveAttribute("data-state", /fixed|signature/);
  await add(page, "solution", SAID);
  await fixByAi(page, "solution");
  await save(page);
  await sameEverywhere(page, disclosure, `/v1/patents/${disclosure}/hwpx`);

  await page.getByRole("link", { name: "기존 화면으로" }).click();
  await page.getByRole("button", { name: /명세서.*만들기$/ }).click();
  await expect(page.getByTestId("reference-signs").or(page.getByText(/^3\. 명세서/)).first()).toBeVisible({ timeout: 60_000 });
  const spec = await enter(page);
  await fixByAi(page, "embodiment");
  await add(page, "embodiment", " 덮개(987)를 둔다.");
  await boxOf(page, "claims").locator(":scope > p").last().click();
  await expect(aiButton(page)).toHaveCount(0); // 청구항은 AI 에 맡기지 않는다
  await lineEnd(page);
  await page.keyboard.press("Enter");
  await page.keyboard.insertText("제1항에 있어서, 화면에서 더한 덮개를 둔 장치.");
  await save(page);
  await expect(cellOf(page, "check")).toContainText("987"); // 보기만 하는 점검 칸이 저장한 글로 다시 보인다
  const file = await sameEverywhere(page, spec, `/v1/patents/${spec}/hwpx`);
  await shot(page, "2026-12-30-editor-docs-spec");
  const count = await boxOf(page, "claims").locator(":scope > p").count();
  expect(file).toContain(`【청구항 ${count}】 제1항에 있어서, 화면에서 더한 덮개를 둔 장치.`);
});

test("홍보문 — 문의처는 잠겨 있고, 요약문에 없는 수치는 기존 화면과 같은 문구로 거절한다", async ({ page }) => {
  await signIn(page);
  await page.goto("/promo");
  const search = page.getByRole("search", { name: "공시 요약문 찾기" });
  await search.getByLabel("과제명").fill("선로 배수");
  await search.getByRole("button", { name: "찾기" }).click();
  await page.getByRole("group", { name: "공시 요약문 고르기" }).getByRole("radio").first().check();
  await page.getByRole("button", { name: "초안 만들기" }).click();
  await expect(page).toHaveURL(/\/promo\/d-[0-9a-f]{12}$/, { timeout: 30_000 });
  const ref = await enter(page);
  await expect(cellOf(page, "press_contact")).toHaveAttribute("data-state", "signature");
  await add(page, "press_body", SAID);
  await fixByAi(page, "press_body");
  await save(page);
  await sameEverywhere(page, ref, `/v1/promo/${ref}/hwpx`);
  await add(page, "press_body", " 시간이 87% 줄었다.");
  await page.getByRole("button", { name: "저장", exact: true }).click();
  await expect(page.getByRole("alert").filter({ hasText: "요약문에 없는 수치" })).toBeVisible();
});

test("발표자료 — 슬라이드마다 글머리 칸, 표는 보기만, PPTX 의 글이 화면과 같다", async ({ page }) => {
  await signIn(page);
  await page.goto(`/slides/new?project=${projectId}`);
  await page.getByRole("button", { name: "초안 만들기" }).click();
  await expect(page).toHaveURL(/\/slides\/d-[a-z0-9]+$/, { timeout: 60_000 });
  const ref = await enter(page);
  await expect(cellOf(page, "cooperation")).toContainText("비워 두면 파일에는 이렇게 나갑니다");
  await boxOf(page, "cooperation").click();
  await (await Ime.on(page)).type("현장 부서와 날을 맞춘다");
  await add(page, "method", " 덧붙임");
  await fixByAi(page, "method");
  await save(page);
  const lines = await sameEverywhere(page, ref, `/v1/slides/${ref}/pptx`);
  expect(lines).toContain("• 현장 부서와 날을 맞춘다");
  await page.getByRole("link", { name: "기존 화면으로" }).click();
  await expect(page.getByTestId("slide-cooperation").getByRole("textbox").first()).toHaveValue("현장 부서와 날을 맞춘다");
});

test("다듬는 제안서 — 고친 글은 '직접 고침'으로 남고 제안자 정보 칸은 잠겨 있다", async ({ page }) => {
  await signIn(page);
  await page.goto("/refine");
  await page.getByLabel("제안서 파일").setInputFiles(path.join(FIXTURES, "refine-proposal.hwpx"));
  await page.getByRole("button", { name: "파일 올리고 점검하기" }).click();
  await expect(page).toHaveURL(/\/refine\/d-[a-z0-9]+$/, { timeout: 60_000 });
  const item = page.getByTestId("item-objective").or(page.getByTestId("item-tech_importance")).first();
  await item.getByRole("button", { name: "직접 고치기" }).click();
  await expect(page.getByRole("link", { name: "문서 모양으로 고치기" })).toHaveCount(0);
  await item.getByRole("button", { name: "취소" }).click();
  const ref = await enter(page);
  await expect(cellOf(page, "proposer_name")).toHaveAttribute("data-state", "signature");
  await add(page, "tech_importance", SAID);
  await fixByAi(page, "tech_importance");
  await save(page);
  await sameEverywhere(page, ref, `/v1/refine/${ref}/hwpx`);
  await page.getByRole("link", { name: "기존 화면으로" }).click();
  await expect(page.getByTestId("item-tech_importance").getByTestId("decision")).toHaveText("직접 고침");
});

test("타당성 검토서 — 확정 등급 칸은 잠겨 있다", async ({ page }) => {
  await signIn(page);
  await page.goto("/feasibility");
  await page.getByLabel("검토할 제안서").selectOption(runId);
  await page.getByRole("button", { name: "검토서 만들기" }).click();
  await expect(page).toHaveURL(/\/feasibility\/d-[a-z0-9]+$/, { timeout: 60_000 });
  const ref = await enter(page);
  await expect(cellOf(page, "grade")).not.toHaveAttribute("data-state", "editable");
  await add(page, "necessity", SAID);
  await fixByAi(page, "necessity");
  await boxOf(page, "reviewer").click();
  await expect(aiButton(page)).toHaveCount(0); // 이름 칸의 글은 AI 로 보내지 않는다
  await save(page);
  await sameEverywhere(page, ref, `/v1/docs/${ref}/hwpx`);
});

test("보고서 — 과제 폴더에서 들어가 고치고, 온 곳으로 돌아간다. 좁은 화면도", async ({ page }) => {
  await signIn(page);
  await page.goto(`/projects/${projectId}`);
  const attach = page.getByRole("form", { name: "보고서 붙이기" });
  await attach.getByRole("radio", { name: "완료 보고서" }).check();
  await attach.getByRole("button", { name: "보고서 붙이기" }).click();
  await expect(page.getByRole("list", { name: "붙인 보고서" })).toBeVisible();
  const ref = await enter(page);
  await boxOf(page, "goal").click();
  await (await Ime.on(page)).type("화면에서 쓴 목표다.");
  const [goal] = await fixByAi(page, "goal");
  await cellOf(page, "conduct_method").getByRole("checkbox").first().check();
  const papers = cellOf(page, "papers");
  await papers.getByRole("button", { name: /줄 더하기$/ }).click();
  await expect(papers.getByRole("textbox").first()).toBeFocused();
  await page.keyboard.insertText("지어낸 논문");
  await autosaved(page);
  await save(page);
  await sameEverywhere(page, ref, `/v1/docs/${ref}/hwpx`);
  await page.setViewportSize({ width: 390, height: 800 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(0);
  await page.getByRole("link", { name: "기존 화면으로" }).click();
  await expect(page).toHaveURL(new RegExp(`/projects/${projectId}$`));
  // 다시 열어도 저장한 글이다
  await openEditor(page, ref);
  expect(await linesOf(page, "goal")).toEqual([goal]);
});
