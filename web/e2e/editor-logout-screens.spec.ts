/** 로그아웃하면 앞사람의 내용이 남지 않는다 — **등록된 모든 화면**을 돈다 (ADR 0142). 가짜 모드, 편집 화면·연구보고서를 켠 서버.
 *
 *  화면 목록은 기능 등록 파일(`features/<기능>/feature.tsx`)과 `App.tsx` 에서 뽑는다 — 새 화면은 저절로 들어오고, 여는 주소를 적지 않으면
 *  실패한다. 사번 A 가 표식이 든 자료로 모든 화면을 한 창에서 연 뒤 네 가지를 하고, 그 창으로 모든 화면을 다시 연다.
 *  `RRA_E2E_TABLE=<파일>` 이면 화면마다의 결과를 JSON 으로 남긴다(고치기 전과 견줄 때). */
import { existsSync, readFileSync, readdirSync, writeFileSync } from "node:fs";
import path from "node:path";
import { expect, test, type Page } from "@playwright/test";
import { fillIdea } from "./helpers";
import { makeRun, signIn } from "./helpers-editor";

const SRC = path.resolve(import.meta.dirname, "../src");
/** 표식 글, 표식 수, 제안서를 만들 때 넣은 글(`fillIdea`), 메일 주소 */
const MARK = /ZQ[A-Z0-9]\w*|7301\d{5}|다짐 효과가 오래 가지 않음|zqmail/;
const IDEA = "ZQIDEA";

interface Ids { run: string; project: string; [kind: string]: string }
/** 주소 꼴 → A 의 자료로 여는 주소. 여러 종류를 한 주소로 여는 화면은 여럿 */
const OPEN: Record<string, (id: Ids) => string[]> = {
  "/": () => ["/"],
  "/new": () => ["/new"],
  "/new/precheck": () => ["/new/precheck"],
  "/new/brief": () => ["/new/brief"],
  "/new/clarify": () => ["/new/clarify"],
  ...Object.fromEntries(
    ["", "/idea", "/precheck", "/draft", "/edit", "/versions", "/final-review", "/submit-check", "/finalize"].map((x) => [`/runs/:id${x}`, (id: Ids) => [`/runs/${id.run}${x}`]]),
  ),
  "/runs": () => ["/runs"],
  "/projects": () => ["/projects"],
  "/projects/:id": (id) => [`/projects/${id.project}`],
  "/budget/:docId": (id) => [`/budget/${id.budget_estimate}`],
  "/deadlines": () => ["/deadlines"],
  "/editor/:docRef": (id) => [`/editor/${id.run}`, `/editor/${id.research_plan}`, `/editor/${id.report}`],
  "/feasibility": () => ["/feasibility"],
  "/feasibility/:docId": (id) => [`/feasibility/${id.feasibility_review}`, `/feasibility/${id.self_check}`],
  "/feasibility/self-check": (id) => [`/feasibility/self-check?project=${id.project}`],
  "/final-reports/:docId": (id) => [`/final-reports/${id.final_report}`],
  "/outcomes/:docId": (id) => [`/outcomes/${id.expected_outcomes}`],
  "/patents": () => ["/patents"],
  "/patents/:id": (id) => [`/patents/${id.prior_art}`, `/patents/${id.invention_disclosure}`, `/patents/${id.patent_spec}`],
  "/plans/:docId": (id) => [`/plans/${id.research_plan}`, `/plans/${id.plan_self_eval}`],
  "/plans/:docId/self-eval": (id) => [`/plans/${id.research_plan}/self-eval`],
  "/plans/new": (id) => [`/plans/new?project=${id.project}`],
  "/promo": () => ["/promo"],
  "/promo/:id": (id) => [`/promo/${id.promo}`],
  "/refine": () => ["/refine"],
  "/refine/:docId": (id) => [`/refine/${id.refined_proposal}`],
  "/shares/docs/:docId": (id) => [`/shares/docs/${id.research_plan}`, `/shares/docs/${id.run}`, `/shares/docs/${id.shared}`],
  "/slides/:docId": (id) => [`/slides/${id.slides}`],
  "/slides/new": (id) => [`/slides/new?project=${id.project}`],
  "/trends": () => ["/trends"],
  "/trends/:id": (id) => [`/trends/${id.trend_report}`],
  RECEIVED_PATH: () => ["/shares/received"],
  SETTINGS_PATH: () => ["/notifications/settings"],
};
/** 돌지 않는 화면과 까닭 — 사용자의 내용이 없다 */
const NOTHING_OF_MINE: Record<string, string> = {
  "/login": "홈으로 넘기기만 한다",
  "/guide": "작성 가이드 — 모두에게 같은 글",
  "/search": "모두가 함께 보는 자료의 검색 — 검색어는 주소에 있어 브라우저의 방문 기록과 함께 남는다(ADR 0142 한계)",
  "/sources": "자료원 상태 — 모두에게 같은 글",
  "/examples": "지어낸 예시 — 모두에게 같은 글",
  "/examples/:id": "지어낸 예시 — 모두에게 같은 글",
  "/trends/periodicals": "주간·월간 정기 보고서의 목록 — 주인이 없는 문서라 다음 사람에게도 같은 것이 보인다",
  "/trends/periodicals/:id":
    "저장된 것은 직원 모두의 것이라 다음 사번에게도 보인다. 저장하기 전의 내 글은 있다 — 이 창의 기억에만 두고, 다른 계정이면 비운다. 표식으로는 둘을 나눌 수 없어 periodicals-draft.spec.ts 가 따로 본다",
  ADMIN_PATH: "관리자 토큰으로만 열린다 — 사번 계정에는 내용이 오지 않는다",
};

/** 등록된 모든 주소 꼴 */
function registered(): string[] {
  const out = new Set(["/"]);
  for (const f of readdirSync(path.join(SRC, "features"), { recursive: true, encoding: "utf8" }).filter((x) => x.endsWith("feature.tsx")))
    for (const m of readFileSync(path.join(SRC, "features", f), "utf8").matchAll(/\bpath: (?:"([^"]+)"|(\w+))/g)) out.add(m[1] ?? m[2]!);
  let parent = "";
  for (const line of readFileSync(path.join(SRC, "App.tsx"), "utf8").split("\n")) {
    const m = /<Route (index|path="([^"]+)")/.exec(line);
    if (!m || m[2] === "*") continue;
    if (line.includes("<RunLayout")) parent = m[2]!;
    out.add(m[2]?.startsWith("/") ? m[2] : m[2] ? `${parent}/${m[2]}` : parent || "/");
  }
  return [...out];
}

test("등록된 모든 화면이 목록에 있다", () => {
  const known = new Set([...Object.keys(OPEN), ...Object.keys(NOTHING_OF_MINE)]);
  expect(registered().filter((p) => !known.has(p)), "새 화면은 OPEN 에 여는 주소를, 내용이 없으면 NOTHING_OF_MINE 에 까닭을").toEqual([]);
});

let ids: Ids;
let screens: string[] = [];
test.beforeAll(async ({ browser, request }) => {
  test.setTimeout(180_000);
  const run = await makeRun(browser);
  const page = await (await browser.newContext({ locale: "ko-KR" })).newPage();
  await signIn(page);
  const headers = { "X-RRA-CSRF": await page.evaluate(() => sessionStorage.getItem("rra-csrf") ?? "") };
  const made = await page.request.post("/v1/projects", { headers, data: { title: "ZQPROJECT 과제" } });
  expect(made.ok(), await made.text()).toBeTruthy();
  const { project } = (await made.json()) as { project: { id: string } };
  const seeded = await page.request.post(`/e2e/seed?project_id=${project.id}`);
  expect(seeded.ok(), await seeded.text()).toBeTruthy();
  // 제안서에도 표식을 넣는다 — 저장된 본문 한 칸
  const { version } = (await (await page.request.get(`/v1/editor/${run}`)).json()) as { version: number };
  const edited = await page.request.post(`/v1/runs/${run}/edits`, { headers, data: { base_version: version, sections: [{ section: "title", texts: ["ZQNAME 보선 연구"] }, { section: "objective", texts: ["ZQOBJECTIVE 목적이다."] }] } });
  expect(edited.ok(), await edited.text()).toBeTruthy();
  const mail = await page.request.put("/v1/notifications/prefs", { headers, data: { email: "zqmail@korail.com", mail_off: true } });
  expect(mail.ok(), await mail.text()).toBeTruthy();
  // 남이 공유해 준 문서 — A 도 B 도 아닌 셋째 사번이 만들어 A 에게 공유한다
  const third = (await (await request.post("/v1/session", { data: { kind: "staff", staff_no: "E2E-0003" } })).json()) as { csrf: string };
  const theirHeaders = { "X-RRA-CSRF": third.csrf };
  const other = (await (await request.post("/v1/projects", { headers: theirHeaders, data: { title: "ZQOTHER 과제" } })).json()) as { project: { id: string } };
  const theirs = (await (await request.post(`/e2e/seed?project_id=${other.project.id}`)).json()) as Record<string, string>;
  const shared = await request.post("/v1/shares", { headers: theirHeaders, data: { doc_id: theirs.research_plan, staff_no: "E2E-0002", level: "comment" } });
  expect(shared.ok(), await shared.text()).toBeTruthy();
  ids = { ...((await seeded.json()) as Record<string, string>), run, project: project.id, shared: theirs.research_plan! };
  screens = registered().flatMap((p) => OPEN[p]?.(ids) ?? []);
  await page.context().close();
});

/** 앱 안에서 옮긴다 — 창(메모리)은 그대로다 */
const go = (page: Page, to: string) =>
  page.evaluate((x) => {
    history.pushState({}, "", x);
    dispatchEvent(new PopStateEvent("popstate", { state: {} }));
  }, to);
/** 사람에게 보이는 글과 입력 칸의 값에서 찾은 표식 */
const seen = (page: Page) =>
  page
    .evaluate(() => [document.title, document.body.innerText, ...Array.from(document.querySelectorAll<HTMLInputElement>("input, textarea"), (x) => x.value)].join("\n"))
    .then((text) => MARK.exec(text)?.[0] ?? null)
    .catch(() => null); // 새로 여는 중
/** ⌘K 는 주소가 없다 — 칸에 적어 본다 */
const palette = async (page: Page) => {
  const box = page.getByRole("combobox", { name: "제안서·자료 통합 검색" });
  await box.fill("보선").catch(() => undefined);
  await page.waitForTimeout(500);
  const found = await page.getByRole("listbox", { name: "통합 검색 결과" }).innerText({ timeout: 1_000 }).catch(() => "");
  await box.fill("").catch(() => undefined);
  await page.keyboard.press("Escape");
  return MARK.exec(found)?.[0] ?? null;
};
const PALETTE = "⌘K 통합 검색";

/** A 로 모든 화면을 연다 → 표식이 보인 화면 */
async function visitAll(page: Page): Promise<Record<string, string | null>> {
  const out: Record<string, string | null> = {};
  for (const s of screens) {
    await go(page, s);
    let mark: string | null = null;
    for (let i = 0; i < 12 && !mark; i++) {
      await page.waitForTimeout(100);
      mark = await seen(page);
    }
    out[s] = mark;
  }
  out[PALETTE] = await palette(page);
  return out;
}
/** 같은 창으로 모든 화면을 다시 연다 — 그리는 동안 잠깐이라도 보이면 샌 것이다 */
async function lookAgain(page: Page): Promise<Record<string, string | null>> {
  const out: Record<string, string | null> = {};
  for (const s of screens) {
    await go(page, s).catch(() => undefined);
    let mark: string | null = null;
    for (const wait of [0, 60, 250]) {
      await page.waitForTimeout(wait);
      mark ??= await seen(page);
    }
    out[s] = mark;
    if (await page.getByRole("dialog", { name: "로그인" }).isVisible()) await page.keyboard.press("Escape");
  }
  out[PALETTE] = await palette(page).catch(() => null);
  return out;
}
const loginAs = async (page: Page, no: string) => {
  const box = page.getByRole("dialog", { name: "로그인" });
  if (!(await box.isVisible())) await page.getByRole("group", { name: "로그인 전" }).getByRole("button", { name: "로그인" }).click();
  await box.getByRole("tab", { name: "철도연구원 직원(사번)" }).click();
  await box.getByLabel("사번", { exact: true }).fill(no);
  await box.getByRole("button", { name: "로그인", exact: true }).click();
  await expect(page.getByLabel("로그인 종류: 직원")).toBeVisible();
  await expect(box).toBeHidden();
};
const logout = async (page: Page) => {
  await page.getByRole("button", { name: "로그아웃" }).click();
  await page.getByRole("button", { name: "지우고 로그아웃" }).click(); // ① 에 쓰던 글이 있어 묻는다
  await expect(page.getByLabel("로그인 전")).toBeVisible();
};

/** 만들 때마다 달라지는 번호 대신 종류로 적는다 */
const kindOf = (s: string) => Object.entries(ids).reduce((x, [k, v]) => x.replace(v, `<${k}>`), s);
const write = (name: string, found: Record<string, string | null>) => {
  const file = process.env.RRA_E2E_TABLE;
  if (!file) return;
  const all = existsSync(file) ? (JSON.parse(readFileSync(file, "utf8")) as object) : {}; // 실패하면 다음 시험은 새 프로세스다
  writeFileSync(file, JSON.stringify({ ...all, [name]: Object.fromEntries(Object.entries(found).map(([k, v]) => [kindOf(k), v])) }, null, 1));
};
const keep = (name: string, found: Record<string, string | null>) => {
  write(name, found);
  expect(Object.entries(found).filter(([, mark]) => mark).map(([screen, mark]) => `${screen}: ${mark}`), name).toEqual([]);
};
// rra-csrf 는 로그인마다 달라지는 임의 글자라 우연히 표식과 겹칠 수 있다 — 글이 아니므로 뺀다
const storage = (page: Page) => page.evaluate(() => JSON.stringify({ ...sessionStorage, ...localStorage, "rra-csrf": "" })).then((x) => MARK.exec(x)?.[0] ?? null);

async function openAll(page: Page) {
  await signIn(page);
  await fillIdea(page, ` ${IDEA}`);
  return visitAll(page);
}

test.describe("모든 화면", () => {
  test.setTimeout(300_000);

  test("표식 자료로 열면 화면마다 표식이 보인다 (점검이 헛돌지 않는다)", async ({ page }) => {
    const before = await openAll(page);
    write("열었을 때", before);
    expect(Object.keys(before).filter((s) => !before[s]).map(kindOf)).toEqual([]);
  });

  test("① 로그아웃 뒤 뒤로 가기", async ({ page }) => {
    await openAll(page);
    await logout(page);
    const found: Record<string, string | null> = { "브라우저 저장소": await storage(page) };
    for (let i = 0; i < screens.length; i++) {
      await page.goBack().catch(() => null);
      let mark: string | null = null;
      for (const wait of [0, 60, 200]) {
        await page.waitForTimeout(wait);
        mark ??= await seen(page);
      }
      const at = new URL(page.url());
      found[at.pathname + at.search] = mark;
      if (at.protocol === "about:") break;
    }
    keep("①", found);
  });

  test("② 로그아웃 뒤 다른 사번", async ({ page }) => {
    await openAll(page);
    await logout(page);
    await loginAs(page, "E2E-0001");
    const stored = await storage(page);
    keep("②", { "브라우저 저장소": stored, ...(await lookAgain(page)) });
  });

  test("③ 접속 만료 뒤 다른 사번", async ({ page }) => {
    await openAll(page);
    await page.context().clearCookies();
    await go(page, "/projects");
    await expect(page.getByRole("dialog", { name: "로그인" })).toBeVisible({ timeout: 15_000 }).catch(async () => {
      await go(page, "/trends");
      await expect(page.getByRole("dialog", { name: "로그인" })).toBeVisible();
    });
    await loginAs(page, "E2E-0001");
    const stored = await storage(page);
    keep("③", { "브라우저 저장소": stored, ...(await lookAgain(page)) });
  });

  test("④ 여러 탭 중 한 탭만 로그아웃", async ({ page }) => {
    await openAll(page);
    const [other] = await Promise.all([page.waitForEvent("popup"), page.evaluate(() => void window.open("/guide"))]);
    await expect(other.getByLabel("로그인 종류: 직원")).toBeVisible();
    await logout(other);
    await loginAs(other, "E2E-0001");
    const stored = await storage(page);
    keep("④", { "브라우저 저장소": stored, ...(await lookAgain(page)) });
  });
});
