/** 편집 화면 e2e 도우미 — 문서 열기, 한글 조합(IME) 흉내, 한글 파일에서 글 읽기 */
import { expect, type Browser, type CDPSession, type Locator, type Page } from "@playwright/test";
import zlib from "node:zlib";
import { createRun, loginStaff, waitFiguresDone } from "./helpers";

/** 하루 생성 상한에 걸리지 않게 다른 시험과 다른 사번을 쓴다 */
export const signIn = (page: Page) => loginStaff(page, "E2E-0002");

/** 제안서 하나 — 시험 파일마다 한 번 만들고 같은 사번으로 이어 쓴다 */
export async function makeRun(browser: Browser, baseURL?: string): Promise<string> {
  const context = await browser.newContext({ locale: "ko-KR", ...(baseURL ? { baseURL } : {}) });
  const page = await context.newPage();
  await signIn(page);
  const runId = await createRun(page);
  await waitFiguresDone(page, runId);
  await context.close();
  return runId;
}

export async function openEditor(page: Page, ref: string) {
  await page.goto(`/editor/${ref}`);
  await expect(page.getByTestId("editor-doc")).toBeVisible();
}

export const cellOf = (page: Page, key: string): Locator => page.locator(`[data-cell="${key}"]`);
export const boxOf = (page: Page, key: string): Locator => cellOf(page, key).getByRole("textbox");
/** 칸의 문단들 — 앱이 곁에 그린 것(그림·붙인 글)은 뺀다 */
export const linesOf = (page: Page, key: string): Promise<string[]> =>
  boxOf(page, key).evaluate((el) => Array.from(el.querySelectorAll(":scope > p:not(.ed-appended)"), (p) => p.textContent ?? ""));

export async function clear(page: Page, key: string) {
  await boxOf(page, key).click();
  await page.keyboard.press("ControlOrMeta+a");
  await page.keyboard.press("Backspace");
  await expect.poll(() => linesOf(page, key)).toEqual([""]);
}

/** 글 칸에 글을 새로 쓴다 */
export async function write(page: Page, key: string, text: string) {
  await clear(page, key);
  await page.keyboard.insertText(text);
}
export async function save(page: Page) {
  await page.getByRole("button", { name: "저장", exact: true }).click();
  await expect(status(page)).toHaveText("모두 저장됨");
}
/** 같은 사람의 다른 화면 */
export async function anotherScreen(browser: Browser, ref: string): Promise<Page> {
  const page = await (await browser.newContext({ locale: "ko-KR" })).newPage();
  await signIn(page);
  await openEditor(page, ref);
  return page;
}
/** 편집 화면을 거치지 않고 새 버전이 생긴다(기존 편집 주소) — 자동 저장만 해 둔 글은 남은 이전 글이 된다 */
export async function oldEdit(page: Page, runId: string, section: string, text: string) {
  const { version } = await serverDoc(page, runId);
  const headers = { "X-RRA-CSRF": await page.evaluate(() => sessionStorage.getItem("rra-csrf") ?? "") };
  const r = await page.request.post(`/v1/runs/${runId}/edits`, { headers, data: { base_version: version, sections: [{ section, texts: [text] }] } });
  expect(r.ok(), await r.text()).toBeTruthy();
}

/** 커서가 있는 문단을 AI 로 고쳐 받는다 (가짜 AI 는 끝맺음만 바꾸고 지어낸 문장을 하나 붙인다) */
export const aiButton = (page: Page) => page.getByRole("button", { name: "AI로 고치기" });
export async function askAi(page: Page, action = "공문체") {
  if ((await aiButton(page).getAttribute("aria-expanded")) !== "true") await aiButton(page).click();
  const panel = page.getByTestId("rewrite-panel");
  await panel.getByRole("button", { name: action }).click();
  await panel.getByRole("button", { name: "고친 글 받기" }).click();
  await expect(panel.getByTestId("rewrite-result")).toBeVisible({ timeout: 15_000 });
  return panel;
}
/** 칸의 마지막 문단을 AI 로 고쳐 적용한다 — 적용하기 전에는 글이 그대로다. 적용한 뒤의 글을 돌려준다 */
export async function fixByAi(page: Page, key: string): Promise<string[]> {
  await boxOf(page, key).locator(":scope > p").last().click();
  const before = await linesOf(page, key);
  const panel = await askAi(page);
  await expect(panel.getByTestId("rewrite-dropped")).toContainText("점검 시간이 50% 줄어든다.");
  expect(await linesOf(page, key)).toEqual(before);
  await panel.getByRole("button", { name: "적용", exact: true }).click();
  await expect(panel).toBeHidden();
  const after = await linesOf(page, key);
  expect(after.slice(0, -1)).toEqual(before.slice(0, -1));
  expect(after.at(-1)).not.toBe(before.at(-1));
  return after;
}

export const status = (page: Page) => page.getByTestId("editor-status");
export const autosaved = (page: Page) => expect(status(page)).toHaveAttribute("data-state", "auto", { timeout: 15_000 });

export interface ApiCell { key: string; title: string; state: string; shape: string; blocks: { kind: string; id: string; runs?: { text: string; bold: boolean }[]; locked?: boolean }[] }
export interface ApiDoc { version: number; rev: number; cells: ApiCell[]; working: unknown; leftover: unknown }
export async function serverDoc(page: Page, ref: string): Promise<ApiDoc> {
  const r = await page.request.get(`/v1/editor/${ref}`);
  expect(r.ok()).toBeTruthy();
  return (await r.json()) as ApiDoc;
}
export const textsIn = (doc: ApiDoc, key: string): string[] =>
  doc.cells.find((c) => c.key === key)!.blocks.filter((b) => b.kind === "paragraph" && !b.locked).map((b) => b.runs!.map((r) => r.text).join(""));

// ── 한글 조합 ──────────────────────────────────────────────
const LEAD = "ㄱㄲㄴㄷㄸㄹㅁㅂㅃㅅㅆㅇㅈㅉㅊㅋㅌㅍㅎ";
/** 한 글자가 만들어지는 차례 — "한" → ㅎ, 하, 한 */
export function stages(ch: string): string[] {
  const code = ch.charCodeAt(0) - 0xac00;
  if (code < 0 || code > 11171) return [ch];
  const tail = code % 28;
  const out = [LEAD[Math.floor(code / 588)]!, String.fromCharCode(0xac00 + code - tail)];
  if (tail) out.push(ch);
  return out;
}

/** 크로미엄의 입력기 자리에 바로 넣는다 — 조합 중(밑줄) 상태와 확정이 실제 입력기와 같은 사건으로 온다 */
export class Ime {
  private constructor(private readonly cdp: CDPSession, private readonly page: Page) {}
  static async on(page: Page): Promise<Ime> {
    return new Ime(await page.context().newCDPSession(page), page);
  }
  async compose(text: string) {
    await this.cdp.send("Input.imeSetComposition", { text, selectionStart: text.length, selectionEnd: text.length });
  }
  async commit(text: string) {
    await this.cdp.send("Input.insertText", { text });
  }
  /** 이어 치기 — 글자마다 조합했다가 확정. gap = 글쇠 사이(ms) */
  async type(text: string, gap = 0) {
    for (const ch of text) {
      const steps = stages(ch);
      if (steps.length === 1) await this.commit(ch);
      else {
        for (const s of steps) {
          await this.compose(s);
          if (gap) await this.page.waitForTimeout(gap);
        }
        await this.commit(ch);
      }
      if (gap) await this.page.waitForTimeout(gap);
    }
  }
}

// ── 한글 파일 ──────────────────────────────────────────────
/** zip 안에서 이름이 맞는 파일들의 글 */
function unzip(file: Buffer, wanted: RegExp): string[] {
  const end = file.lastIndexOf(Buffer.from([0x50, 0x4b, 5, 6]));
  let at = file.readUInt32LE(end + 16);
  const out: string[] = [];
  for (let n = file.readUInt16LE(end + 10); n > 0; n--) {
    const [size, nameLen, extra, note, start] = [file.readUInt32LE(at + 20), file.readUInt16LE(at + 28), file.readUInt16LE(at + 30), file.readUInt16LE(at + 32), file.readUInt32LE(at + 42)];
    if (wanted.test(file.toString("utf8", at + 46, at + 46 + nameLen))) {
      const from = start + 30 + file.readUInt16LE(start + 26) + file.readUInt16LE(start + 28);
      const raw = file.subarray(from, from + size);
      out.push((file.readUInt16LE(at + 10) === 8 ? zlib.inflateRawSync(raw) : raw).toString("utf8"));
    }
    at += 46 + nameLen + extra + note;
  }
  return out;
}
const plainText = (xml: string) => xml.replace(/<[^>]+>/g, "").replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&quot;/g, '"').replace(/&#39;|&apos;/g, "'").replace(/&amp;/g, "&");
const paragraphs = (xml: string, p: string, t: string) =>
  xml.split(new RegExp(`<${p}[ >]`)).map((one) => Array.from(one.matchAll(new RegExp(`<${t}(?: [^>]*)?>(.*?)</${t}>`, "gs")), (m) => plainText(m[1]!)).join("").trim()).filter(Boolean);
/** HWPX(zip) 안의 본문에서 단락마다 글을 읽는다 */
export const hwpxLines = (file: Buffer): string[] => unzip(file, /^Contents\/section\d+\.xml$/).flatMap((xml) => paragraphs(xml, "hp:p", "hp:t"));
/** PPTX(zip) 안의 슬라이드에서 단락마다 */
export const pptxLines = (file: Buffer): string[] => unzip(file, /^ppt\/slides\/slide\d+\.xml$/).flatMap((xml) => paragraphs(xml, "a:p", "a:t"));

/** 앱의 단축키 — 화면은 브라우저가 알리는 기기(UA)를 본다. 글 고르기 같은 브라우저 자신의 단축키는 `ControlOrMeta` 를 쓴다 */
export async function hotkey(page: Page, key: string) {
  const apple = await page.evaluate(() => /Mac|iPhone|iPad/.test(navigator.userAgent));
  await page.keyboard.press(`${apple ? "Meta" : "Control"}+${key}`);
}
const mac = process.platform === "darwin";
/** 커서를 옮기는 글쇠 앞뒤로 한 프레임 — 브라우저는 커서가 옮겨진 것을 다음 차례에 알린다. 사람 손은 이보다 빠를 수 없고, 1ms 안에
 *  두 번 보내면 뒤의 것이 먹히지 않는다 */
const caretSettled = (page: Page) => page.evaluate(() => new Promise<void>((r) => requestAnimationFrame(() => setTimeout(r, 0))));
export async function move(page: Page, key: string) {
  await caretSettled(page);
  await page.keyboard.press(key);
  await caretSettled(page);
}
export const lineStart = (page: Page) => move(page, mac ? "Meta+ArrowLeft" : "Home");
export const lineEnd = (page: Page) => move(page, mac ? "Meta+ArrowRight" : "End");
