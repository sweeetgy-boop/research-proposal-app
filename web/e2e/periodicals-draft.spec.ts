/** 정기 보고서를 함께 고칠 때 글을 잃지 않는다 (ADR 0142·0143·0147) — 단추나 안내가 아니라 **서버에 저장된 글**을 견준다.
 *  호는 기간마다 하나라 시험마다 다른 기간을 쓴다(periodicals.spec.ts 는 주간 1·9번째와 월간). 글은 모두 지어낸 것이다. */
import { expect, test, type Browser, type Page } from "@playwright/test";
import { loginGuest } from "./helpers";
import { Ime, signIn } from "./helpers-editor";

const V = "/v1/periodicals";
interface Sentence { text: string }
interface Issue {
  id: string;
  version: number;
  status: string;
  picks: string[];
  items: { id: string }[];
  cover_work: { title: string; subtitle: string; topics: { id: string; title: string }[]; strip: { x: number; y: number } | null };
  content: { lead: { title: Sentence; body: Sentence[] } };
}

async function api<T = Issue>(page: Page, method: string, path: string, data?: object): Promise<T> {
  const csrf = await page.evaluate(() => sessionStorage.getItem("rra-csrf") ?? "");
  const r = await page.request.fetch(V + path, { method, headers: { "X-RRA-CSRF": csrf }, ...(data && { data }) });
  expect(r.ok(), `${method} ${path} ${await r.text()}`).toBeTruthy();
  return (await r.json()) as T;
}
const stored = (page: Page, id: string) => api(page, "GET", `/${id}`);
const bodyOf = (issue: Issue) => issue.content.lead.body.map((s) => s.text).join("|");
async function job(page: Page, id: string, what: string) {
  await api(page, "POST", `/${id}/ai/${what}`, {});
  await expect.poll(async () => (await api<{ job: { status: string } }>(page, "GET", `/${id}/progress`)).job.status, { timeout: 60_000 }).toBe("done");
}
/** 글까지 쓴 호 하나. `ready` 면 바로 확정할 수 있게 */
async function make(page: Page, nth: number, ready = false): Promise<string> {
  const { periods } = await api<{ periods: { start: string }[] }>(page, "GET", "/periods?kind=weekly");
  const { id } = await api(page, "POST", "", { kind: "weekly", day: periods[nth]!.start });
  for (const what of ["find", "write", "topics"]) await job(page, id, what);
  if (ready) {
    let d = await stored(page, id);
    d = await api(page, "PUT", `/${id}/cover`, { base_version: d.version, topic: d.cover_work.topics[0]!.id });
    d = await api(page, "PUT", `/${id}/cover`, { base_version: d.version, image: "default" });
    await api(page, "PUT", `/${id}/proposals`, { base_version: d.version, slot: "lead.meaning", checked: true });
  }
  await page.goto(`/trends/periodicals/${id}`);
  await expect(nav(page)).toBeVisible();
  return id;
}
const nav = (page: Page) => page.getByRole("navigation", { name: "만드는 단계" });
const step = (page: Page, name: RegExp) => nav(page).getByRole("button", { name }).click();
/** 핵심 기사 글의 첫 문장 칸 */
async function lead(page: Page) {
  await step(page, /고치기/);
  const box = page.locator("details", { has: page.locator("summary", { hasText: "핵심 기사 글" }) }).first();
  if ((await box.getAttribute("open")) === null) await box.locator("summary").click();
  return box.getByRole("textbox").first();
}
const save = (page: Page) => page.getByRole("button", { name: "저장", exact: true });
/** 같은 호를 보는 다른 화면 */
async function colleague(browser: Browser): Promise<Page> {
  const page = await (await browser.newContext({ locale: "ko-KR" })).newPage();
  await signIn(page);
  return page;
}
/** 저장을 붙잡아 둔다 — 돌려준 것을 부르면 서버로 간다 */
async function hold(page: Page, what: string) {
  let go = () => {};
  const until = new Promise<void>((r) => (go = r));
  const arrived = page.waitForRequest((r) => r.method() !== "GET" && r.url().endsWith(what));
  await page.route(`**${what}`, async (route) => {
    if (route.request().method() === "GET") return route.fallback();
    await until;
    await route.continue();
  });
  return { arrived, go };
}
const storage = (page: Page) => page.evaluate(() => JSON.stringify([{ ...sessionStorage }, { ...localStorage }]));
const holds = (page: Page) => page.evaluate(() => !window.dispatchEvent(new Event("beforeunload", { cancelable: true })));
async function login(page: Page, no: string) {
  const box = page.getByRole("dialog", { name: "로그인" });
  await expect(box).toBeVisible();
  await box.getByRole("tab", { name: "철도연구원 직원(사번)" }).click();
  await box.getByLabel("사번", { exact: true }).fill(no);
  await box.getByRole("button", { name: "로그인", exact: true }).click();
  await expect(box).toBeHidden();
}
test.afterEach(async ({ page }) => page.unrouteAll({ behavior: "ignoreErrors" }));
test.setTimeout(120_000);

test("저장하는 동안 한글로 이어 쓴 글과, 함께 고친 칸이 저장된 글에서 사라지지 않는다", async ({ page, browser }) => {
  await signIn(page);
  const id = await make(page, 2);
  const text = await lead(page);
  const first = await text.inputValue();
  await text.fill(`${first} 먼저 쓴 글이다.`);
  const put = await hold(page, "/content");
  await save(page).click();
  await put.arrived;
  await text.click();
  await page.keyboard.press("ControlOrMeta+ArrowDown");
  const ime = await Ime.on(page);
  await ime.type(" 이어 친다");
  await ime.compose("가");
  put.go();
  await expect.poll(async () => bodyOf(await stored(page, id))).toContain("먼저 쓴 글이다.");
  await ime.commit("각");
  await expect(text).toHaveValue(`${first} 먼저 쓴 글이다. 이어 친다각`);
  await expect(save(page)).toBeEnabled();
  await save(page).click();
  await expect(page.getByText("모두 저장됨")).toBeVisible();
  const mine = await stored(page, id);
  expect(mine.content.lead.body[0]!.text).toBe(`${first} 먼저 쓴 글이다. 이어 친다각`);
  // 옆의 쪽도 방금 저장한 판이다 — 저장 뒤 뒤로 가기 칸을 정리하면서 옛 쪽으로 돌아가지 않는다
  await page.waitForTimeout(500);
  const shown = page.frames().filter((f) => f !== page.mainFrame()).map((f) => new URL(f.url()).search);
  expect(shown).toEqual([`?v=${mine.version}`]);
  expect(new URL(page.url()).pathname).toBe(`/trends/periodicals/${id}`);
  await expect(nav(page)).toBeVisible();

  // 동료가 같은 칸을 고치고, 내가 정하기 전에 다른 칸을 또 고친다
  const other = await colleague(browser);
  await text.fill(`${first} 나의 문장이다.`);
  const theirs = structuredClone(mine.content);
  theirs.lead.body[0]!.text = `${first} 동료의 문장이다.`;
  let d = await api(other, "PUT", `/${id}/content`, { base_version: mine.version, content: theirs });
  await save(page).click();
  const clash = page.getByRole("list", { name: "겹친 칸" });
  await expect(clash).toContainText("핵심 기사 글 · 글 1");
  await expect(clash).toContainText("동료의 문장이다.");
  await expect(page.getByText(/그 내용을 이 화면에 합쳐 놓았습니다/)).toBeVisible();
  const again = structuredClone(d.content);
  again.lead.title.text = "동료가 또 고친 제목";
  d = await api(other, "PUT", `/${id}/content`, { base_version: d.version, content: again });
  await step(page, /표지 고르기/);
  const palettes = page.getByRole("group", { name: "색 묶음 고르기" }).getByRole("radio");
  await palettes.nth(1).click(); // 거절되고 새 내용을 읽는다
  await expect(page.getByText(/방금 누른 것은 저장하지 못했습니다/)).toBeVisible();
  await step(page, /고치기/);
  await expect(clash).toContainText("동료의 문장이다.");
  await expect(save(page)).toBeDisabled();
  expect(bodyOf(await stored(page, id))).toContain("동료의 문장이다.");
  await clash.getByRole("button", { name: "내 것으로 두기" }).click();
  await save(page).click();
  await expect(page.getByText("모두 저장됨")).toBeVisible();
  const last = await stored(page, id);
  expect(last.content.lead.body[0]!.text).toBe(`${first} 나의 문장이다.`);
  expect(last.content.lead.title.text).toBe("동료가 또 고친 제목");
  await other.context().close();
});

test("표지 제목·소식 고르기·머리 띠 — 저장하는 동안 바꾼 것과 저장하지 않은 제목이 남는다", async ({ page }) => {
  await signIn(page);
  const id = await make(page, 3);
  await step(page, /표지 고르기/);
  const cover = page.getByTestId("step-cover");
  const title = cover.getByLabel("제목", { exact: true });
  const subtitle = cover.getByLabel("부제", { exact: true });
  const saveTitle = cover.getByRole("button", { name: "제목 저장" });
  await title.fill("첫 제목");
  let put = await hold(page, "/cover");
  await saveTitle.click();
  await put.arrived;
  await subtitle.fill("저장하는 동안 쓴 부제");
  put.go();
  await expect.poll(async () => (await stored(page, id)).cover_work.title).toBe("첫 제목");
  await expect(saveTitle).toBeEnabled();
  await expect(subtitle).toHaveValue("저장하는 동안 쓴 부제");
  await saveTitle.click();
  await expect.poll(async () => (await stored(page, id)).cover_work.subtitle).toBe("저장하는 동안 쓴 부제");
  await page.unrouteAll();

  // 쓰던 제목이 있을 때 주제를 고르면 버리지 않고 묻는다
  await title.fill("쓰던 제목");
  await page.getByRole("group", { name: "표지 주제 고르기" }).getByRole("radio").first().click();
  const clash = cover.getByRole("list", { name: "겹친 칸" });
  await expect(clash).toContainText("표지 제목");
  await expect(title).toHaveValue("쓰던 제목");
  const topic = (await stored(page, id)).cover_work.topics[0]!.title;
  await expect(clash).toContainText(topic);
  await clash.getByRole("button", { name: "내 것으로 두기" }).first().click();
  await saveTitle.click();
  await expect.poll(async () => (await stored(page, id)).cover_work.title).toBe("쓰던 제목");

  // 머리 띠 — 저장하는 동안 더 움직인 자리가 마지막에 저장된다
  await cover.getByRole("radio", { name: /기본 표지/ }).click();
  const strip = cover.getByLabel("위아래");
  await expect(strip).toBeVisible();
  put = await hold(page, "/cover");
  await strip.focus();
  await strip.press("ArrowRight");
  await put.arrived;
  await strip.press("ArrowRight");
  await strip.press("ArrowRight");
  const at = Number(await strip.inputValue());
  put.go();
  await expect.poll(async () => Math.round(((await stored(page, id)).cover_work.strip?.y ?? 0) * 100)).toBe(at);
  await expect(strip).toHaveValue(String(at));
  await page.unrouteAll();

  // 고르기 — 저장하는 동안 누른 것
  await step(page, /소식 고르기/);
  const pick = page.getByTestId("step-pick");
  const boxes = pick.getByRole("checkbox");
  await boxes.nth(0).click();
  put = await hold(page, "/picks");
  await pick.getByRole("button", { name: "고르기 저장" }).click();
  await put.arrived;
  const was = await boxes.nth(2).isChecked();
  await boxes.nth(2).click();
  put.go();
  await expect(pick.getByText(/건 고름 · 저장 전/)).toBeVisible();
  await expect(pick.getByRole("button", { name: "고르기 저장" })).toBeEnabled();
  await expect(boxes.nth(2)).toBeChecked({ checked: !was });
  await pick.getByRole("button", { name: "고르기 저장" }).click();
  await expect(pick.getByText(/건 고름$/)).toBeVisible();
  expect((await stored(page, id)).picks).toHaveLength(await pick.getByRole("checkbox", { checked: true }).count());
});

test("접속이 만료돼도 같은 사번이면 이어 쓰고, 다른 사번이나 공용 계정이면 남지 않는다", async ({ page, browser }) => {
  await signIn(page);
  const id = await make(page, 4);
  const MINE = "만료 뒤에도 남을 글이다.";
  const text = await lead(page);
  const first = await text.inputValue();
  const expire = async () => {
    await (await lead(page)).fill(`${first} ${MINE}`);
    await page.context().clearCookies();
    await save(page).click();
    await expect(page.getByRole("dialog", { name: "로그인" })).toBeVisible();
    expect(await storage(page)).not.toContain(MINE);
  };
  const entry = page.getByRole("form", { name: "자료 직접 넣기" });
  await step(page, /자료 찾기/);
  await entry.getByLabel("참고할 본문").fill("붙여 넣다 만 본문");
  expect(await storage(page)).not.toContain("붙여 넣다 만 본문");
  await expire();
  expect(await holds(page)).toBe(true); // 이 창에만 있는 글이라 닫을 때 붙잡는다
  await login(page, "E2E-0002");
  await step(page, /자료 찾기/);
  await expect(entry.getByLabel("참고할 본문")).toHaveValue("붙여 넣다 만 본문");
  await entry.getByLabel("참고할 본문").fill("");
  await expect(await lead(page)).toHaveValue(`${first} ${MINE}`);
  await save(page).click();
  await expect(page.getByText("모두 저장됨")).toBeVisible();
  expect((await stored(page, id)).content.lead.body[0]!.text).toBe(`${first} ${MINE}`);

  const SECRET = "다른 사람에게 보이면 안 되는 글이다.";
  await (await lead(page)).fill(`${first} ${SECRET}`);
  await page.context().clearCookies();
  await save(page).click();
  await login(page, "E2E-0001");
  await page.goto(`/trends/periodicals/${id}`);
  await expect(await lead(page)).toHaveValue(`${first} ${MINE}`);
  expect(await page.content()).not.toContain(SECRET);
  expect(await holds(page)).toBe(false);

  const guest = await (await browser.newContext({ locale: "ko-KR" })).newPage();
  await loginGuest(guest);
  await guest.goto(`/trends/periodicals/${id}`);
  await expect(guest.getByRole("alert")).toBeVisible();
  await expect(nav(guest)).toHaveCount(0);
  await guest.context().close();
});

test("로그아웃하면 쓰던 글을 저장하고 묻지 않는다. 저장할 수 없는 글이 있을 때만 묻는다", async ({ page, browser }) => {
  await signIn(page);
  const id = await make(page, 5);
  const text = await lead(page);
  const first = await text.inputValue();
  await text.fill(`${first} 길이는 777km다.`); // 출처에 없는 수라 거절된다
  const logout = page.getByRole("button", { name: "로그아웃", exact: true });
  await logout.click();
  await expect(page.getByRole("dialog", { name: "저장하지 못한 글이 있습니다" })).toBeVisible();
  await page.getByRole("button", { name: "머물기" }).click();
  await expect(text).toHaveValue(`${first} 길이는 777km다.`);
  await text.fill(`${first} 로그아웃 직전 문장이다.`);
  await step(page, /표지 고르기/);
  await page.getByTestId("step-cover").getByLabel("제목", { exact: true }).fill("직전 제목");
  await logout.click();
  await expect(page.getByLabel("로그인 전")).toBeVisible();
  expect(await storage(page)).not.toContain("로그아웃 직전 문장이다.");
  const other = await colleague(browser);
  const d = await stored(other, id);
  expect(d.content.lead.body[0]!.text).toBe(`${first} 로그아웃 직전 문장이다.`);
  expect(d.cover_work.title).toBe("직전 제목");

  // 다른 탭에서 로그아웃해도 이 탭의 글을 먼저 저장한다
  await other.goto(`/trends/periodicals/${id}`);
  await (await lead(other)).fill(`${first} 다른 탭이 로그아웃하기 전 문장이다.`);
  const [tab] = await Promise.all([other.waitForEvent("popup"), other.evaluate(() => void window.open("/guide"))]);
  await tab.getByRole("button", { name: "로그아웃", exact: true }).click();
  await expect(tab.getByLabel("로그인 전")).toBeVisible();
  await other.context().close();
  await signIn(page);
  expect((await stored(page, id)).content.lead.body[0]!.text).toBe(`${first} 다른 탭이 로그아웃하기 전 문장이다.`);
});

test("동료가 확정해도 쓰던 글이 남고, 다시 고치기로 이어 저장한다. 내가 확정하는 동안에는 칸이 잠긴다", async ({ page, browser }) => {
  await signIn(page);
  const id = await make(page, 6, true);
  const text = await lead(page);
  const first = await text.inputValue();
  await text.fill(`${first} 내가 길게 쓴 문장이다.`);
  const other = await colleague(browser);
  await api(other, "POST", `/${id}/fix`, { base_version: (await stored(other, id)).version });
  await other.context().close();
  await save(page).click();
  await expect(page.getByText(/다른 사람이 이 호를 확정했습니다/)).toBeVisible();
  await page.getByRole("button", { name: "다시 고치기" }).click();
  await page.getByRole("alertdialog").getByRole("button", { name: "다시 고치기" }).click();
  const back = await lead(page);
  await expect(back).toHaveValue(`${first} 내가 길게 쓴 문장이다.`);
  await save(page).click();
  await expect(page.getByText("모두 저장됨")).toBeVisible();
  const d = await stored(page, id);
  expect(d.content.lead.body[0]!.text).toBe(`${first} 내가 길게 쓴 문장이다.`);

  await api(page, "PUT", `/${id}/proposals`, { base_version: d.version, slot: "lead.meaning", checked: true });
  await page.reload();
  const fix = await hold(page, "/fix");
  await step(page, /확정하고 발행/);
  await page.getByTestId("step-fix").getByRole("button", { name: "확정하고 발행" }).click();
  await page.getByRole("alertdialog").getByRole("button", { name: "확정하고 발행" }).click();
  await fix.arrived;
  await expect(await lead(page)).toBeDisabled();
  fix.go();
  await expect(page.getByRole("heading", { level: 1 })).toContainText(/제\d+호/, { timeout: 60_000 });

  // 휴대전화와 세워 든 태블릿은 이어 읽기로 시작하고, 넓은 화면은 종이 모양으로 시작한다
  for (const [width, paper] of [[390, false], [414, false], [430, false], [768, false], [1280, true]] as const) {
    await page.setViewportSize({ width, height: 900 });
    await page.reload();
    await expect(page.locator("iframe")).toBeVisible();
    await expect.poll(() => page.locator("iframe").evaluate((e: HTMLElement) => e.style.transform !== ""), String(width)).toBe(paper);
    await expect(page.getByRole("group", { name: "보는 방법" })).toHaveCount(width < 768 ? 0 : 1);
  }
});

test("그림과 글쓰기는 실패해도 스스로 다시 부르지 않는다", async ({ page }) => {
  await signIn(page);
  const id = await make(page, 7);
  const d = await stored(page, id);
  await api(page, "PUT", `/${id}/cover`, { base_version: d.version, topic: d.cover_work.topics[0]!.id });
  await page.reload();
  const sent: string[] = [];
  page.on("request", (r) => r.method() === "POST" && r.url().includes("/ai/") && sent.push(r.url().split("/").pop()!));
  await page.route("**/ai/*", (r) => (sent.length % 2 ? r.abort() : r.fulfill({ status: 503, contentType: "application/problem+json", body: JSON.stringify({ status: 503, detail: "잠시 안 됩니다." }) })));
  await step(page, /표지 고르기/);
  await page.getByRole("button", { name: "AI로 그림 그리기" }).click();
  await expect(page.getByTestId("step-cover").getByRole("alert")).toBeVisible();
  await step(page, /소식 고르기/);
  await page.getByRole("button", { name: "글과 도해 다시 쓰기" }).click();
  await expect(page.getByTestId("step-pick").getByRole("alert")).toBeVisible();
  await page.waitForTimeout(4_000); // 다시 부른다면 1~2초 뒤다
  expect(sent).toEqual(["cover", "write"]);
});
