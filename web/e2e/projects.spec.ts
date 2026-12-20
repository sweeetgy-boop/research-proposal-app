/** 과제 폴더 (ADR 0092) — 제안서를 만들면 내 과제에 과제가 하나 생기고, 과제 폴더에서 단계·기한·문서를 본다.
 *  - 제안서 만들기 → 내 과제 → 과제 폴더 → 제안서 열기, 완료예정일을 넣으면 다음 기한
 *  - 날짜를 키보드로 한 자씩 쳐도 치는 도중의 값은 저장되지 않는다(칸을 벗어나거나 Enter 를 누를 때 한 번)
 *  - 좁은 화면(390·360px)에서 목록·폴더가 넘치지 않는다
 *  - 공용 계정도 자기 과제를 본다, 남의 과제는 안내
 *  - 서버가 과제 폴더를 껐을 때(`/healthz features.projects === false`): 메뉴는 종전 내 제안서, `/projects` 는 안내만 —
 *    스위치를 받기 전에 꺼진 화면이 잠깐 그려지지 않는다 (응답 가로채기)
 *  RRA_PROJECT_SHOTS=<폴더> 이면 화면을 캡처한다(docs/history/screens). */
import { expect, test, type Page } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";
import { createRun, expectNoRunWord, login, loginGuest, loginStaff, mainNav } from "./helpers";
import { expectNoInternalIds } from "./helpers-text";

const SHOTS = process.env.RRA_PROJECT_SHOTS ?? "";

async function shot(page: Page, name: string) {
  if (!SHOTS) return;
  fs.mkdirSync(SHOTS, { recursive: true });
  await page.screenshot({ path: path.join(SHOTS, `${name}.png`), fullPage: true });
}

async function projectOf(page: Page, runId: string): Promise<string> {
  const r = await page.request.get(`/v1/runs/${runId}/project`);
  expect(r.ok()).toBeTruthy();
  return ((await r.json()) as { project: { id: string } }).project.id;
}

async function noOverflow(page: Page) {
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  expect(overflow, "가로 넘침").toBeLessThanOrEqual(0);
}

/** 오늘에서 days 일 뒤 (YYYY-MM-DD, 브라우저 날짜 입력과 같은 꼴) */
function dayFromNow(days: number): string {
  const d = new Date();
  d.setDate(d.getDate() + days);
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}

type DateOrder = "ymd" | "mdy" | "dmy";

/** 이 브라우저의 날짜 칸이 연·월·일을 어떤 순서로 받는지 — 시험용 칸에 실제로 쳐 보고 안다
 *  (날짜 칸의 표시 순서는 브라우저 화면 언어를 따른다 — 한국어 꼴은 연-월-일, 영어 꼴은 월-일-연). */
async function dateOrder(page: Page): Promise<DateOrder> {
  await page.evaluate(() => {
    const probe = document.createElement("input");
    probe.type = "date";
    probe.id = "date-order-probe";
    probe.setAttribute("aria-label", "날짜 순서 확인");
    document.body.appendChild(probe);
    probe.focus();
  });
  await page.keyboard.type("01022003", { delay: 20 });
  const value = await page.evaluate(() => {
    const probe = document.getElementById("date-order-probe") as HTMLInputElement;
    const v = probe.value;
    probe.remove();
    return v;
  });
  if (value === "2003-01-02") return "mdy";
  if (value === "2003-02-01") return "dmy";
  return "ymd";
}

/** 날짜를 사람이 치듯 한 자씩 친다 (`fill()` 은 값을 한 번에 넣어 치는 도중의 문제를 못 잡는다) */
async function typeDate(page: Page, label: string, iso: string, order: DateOrder) {
  const [y, m, d] = iso.split("-") as [string, string, string];
  const digits = { ymd: y + m + d, mdy: m + d + y, dmy: d + m + y }[order];
  await page.getByLabel(label).focus();
  await page.keyboard.type(digits, { delay: 40 });
}

/** 날짜 저장 요청(PATCH)의 몸통을 모은다 */
function watchPatches(page: Page): Record<string, unknown>[] {
  const bodies: Record<string, unknown>[] = [];
  page.on("request", (req) => {
    if (req.method() === "PATCH" && /\/v1\/projects\//.test(req.url())) bodies.push(req.postDataJSON() as Record<string, unknown>);
  });
  return bodies;
}

test.afterEach(async ({ page }) => {
  await page.unrouteAll({ behavior: "ignoreErrors" });
});

test("제안서 만들기 → 내 과제에 과제가 생김 → 폴더에서 제안서 열기, 날짜를 넣으면 다음 기한", async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  await loginStaff(page);
  const runId = await createRun(page);
  const projectId = await projectOf(page, runId);

  // 내 과제 — 방금 만든 제안서가 과제 하나로 들어와 있다
  await mainNav(page).getByRole("link", { name: /내 과제/ }).click();
  await expect(page).toHaveURL(/\/projects$/);
  await expect(page.getByRole("heading", { level: 1, name: "내 과제" })).toBeVisible();
  await expect(mainNav(page).getByRole("link", { name: /내 과제/ })).toHaveAttribute("aria-current", "page");
  const row = page.getByRole("list", { name: "과제 목록" }).getByRole("listitem").filter({ has: page.locator(`a[href="/projects/${projectId}"]`) });
  await expect(row).toBeVisible();
  await expect(row.getByText("현재 단계: 제안")).toBeVisible();
  await expect(row.getByText("문서 1건")).toBeVisible();
  await expect(row.getByText("다음 기한 없음")).toBeVisible();
  await expectNoRunWord(page);
  await expectNoInternalIds(page);
  await shot(page, "projects-list");

  // 과제 폴더 — 제목은 제안서 제목, 문서는 제안서 한 건
  await row.locator(`a[href="/projects/${projectId}"]`).click();
  await expect(page).toHaveURL(new RegExp(`/projects/${projectId}$`));
  await expect(page.getByRole("list", { name: "문서 목록" })).toBeVisible(); // 폴더가 그려진 뒤에 제목을 읽는다
  const title = await page.getByRole("heading", { level: 1 }).innerText();
  expect(title.trim().length).toBeGreaterThan(0);
  const crumbs = page.getByRole("navigation", { name: "현재 위치" });
  await expect(crumbs.locator('[aria-current="page"]')).toHaveText(title.trim()); // 경로 표시의 마지막 칸 = 과제 제목
  await expect(crumbs.getByRole("link", { name: "내 과제" })).toHaveAttribute("href", "/projects");
  await expect(page.locator('ol[aria-label$="과제 단계"] [aria-current="step"]')).toContainText("제안");
  const docs = page.getByRole("list", { name: "문서 목록" }).getByRole("listitem");
  await expect(docs).toHaveCount(1);
  await expect(docs.first().getByText("제안서", { exact: true })).toBeVisible();
  await expect(page.getByText("완료예정일을 넣으면 여기에 기한이 보입니다.")).toBeVisible();

  // 완료예정일을 넣으면 다음 기한이 보인다 (새로 고쳐도 남는다)
  await page.getByLabel("완료예정일").fill(dayFromNow(40));
  await page.getByLabel("완료예정일").blur(); // 칸을 벗어날 때 저장한다
  // 규정 기한(ADR 0096)이 켜져 있으면 최종보고회·연구완료보고서가 함께 나온다 — 완료예정일 줄과 다음 기한 표시를 따로 본다
  const next = page.getByRole("list", { name: "기한 목록" }).getByRole("listitem");
  const dueRow = next.filter({ hasText: "완료예정일" });
  await expect(dueRow).toHaveCount(1);
  await expect(dueRow).toContainText("D-40");
  await expect(next.first()).toHaveAttribute("data-next", "true");
  await expect(next.first()).toContainText("다음 기한");
  // 착수일이 오늘이거나 지났으면 수행 단계
  await page.getByLabel("착수일").fill(dayFromNow(-1));
  await page.getByLabel("착수일").blur(); // 칸을 벗어날 때 저장한다
  await expect(page.locator('ol[aria-label$="과제 단계"] [aria-current="step"]')).toContainText("수행");
  await page.reload();
  await expect(page.getByLabel("완료예정일")).toHaveValue(dayFromNow(40));
  await expect(page.getByRole("list", { name: "기한 목록" }).getByRole("listitem").filter({ hasText: "완료예정일" })).toContainText("D-40");
  await expectNoRunWord(page);
  await expectNoInternalIds(page);
  await shot(page, "project-folder");

  // 목록에도 다음 기한·단계가 보인다
  await page.getByRole("link", { name: "내 과제" }).first().click();
  const again = page.getByRole("list", { name: "과제 목록" }).getByRole("listitem").filter({ has: page.locator(`a[href="/projects/${projectId}"]`) });
  await expect(again.getByText(/다음 기한: .*\(D-\d+\)/)).toBeVisible();
  await expect(again.getByText("현재 단계: 수행")).toBeVisible();

  // 폴더에서 제안서 열기 → 제안서 화면, 경로 표시의 목록 칸은 내 과제
  await again.locator(`a[href="/projects/${projectId}"]`).click();
  await page.getByRole("list", { name: "문서 목록" }).getByRole("link", { name: /제안서 열기/ }).click();
  await expect(page).toHaveURL(new RegExp(`/runs/${runId}`));
  await expect(page.getByRole("navigation", { name: "제안서 화면 메뉴" })).toBeVisible();
  await expect(page.getByRole("navigation", { name: "현재 위치" }).getByRole("link", { name: "내 과제" })).toHaveAttribute("href", "/projects");
});

test("새 과제 만들기·제목 고치기·빈 과제 지우기", async ({ page }) => {
  await loginStaff(page);
  await page.goto("/projects");
  await page.getByRole("button", { name: "새 과제" }).click();
  const form = page.getByRole("form", { name: "새 과제 만들기" });
  await form.getByLabel("과제 제목").fill("시험용 빈 과제 가");
  await form.getByRole("button", { name: "과제 만들기" }).click();
  await expect(page).toHaveURL(/\/projects\/p-[a-z0-9]{12}$/);
  await expect(page.getByRole("heading", { level: 1, name: "시험용 빈 과제 가" })).toBeVisible();
  await expect(page.getByText("아직 문서가 없습니다")).toBeVisible();

  await page.getByRole("button", { name: "제목 고치기" }).click();
  const edit = page.getByRole("form", { name: "과제 제목 고치기" });
  await edit.getByLabel("과제 제목").fill("시험용 빈 과제 나");
  await edit.getByRole("button", { name: "저장" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "시험용 빈 과제 나" })).toBeVisible();

  // 완료예정일이 착수일보다 빠르면 서버가 거절한 문구를 보인다
  await page.getByLabel("착수일").fill(dayFromNow(10));
  await page.getByLabel("착수일").blur(); // 칸을 벗어날 때 저장한다
  await expect(page.getByLabel("착수일")).toHaveValue(dayFromNow(10));
  await page.getByLabel("완료예정일").fill(dayFromNow(5));
  await page.getByLabel("완료예정일").blur(); // 칸을 벗어날 때 저장한다
  await expect(page.getByRole("alert").filter({ hasText: "완료예정일이 착수일보다 빠릅니다." })).toBeVisible();

  await page.getByRole("button", { name: "과제 지우기" }).click();
  await page.getByRole("group", { name: "과제 지우기 확인" }).getByRole("button", { name: "지우기" }).click();
  await expect(page).toHaveURL(/\/projects$/);
  await expect(page.getByText("시험용 빈 과제 나")).toHaveCount(0);
});

test("날짜를 키보드로 한 자씩 친다 — 치는 도중의 값은 저장되지 않고, 벗어나거나 Enter 를 누를 때 한 번 저장한다", async ({ page }) => {
  await loginStaff(page);
  await page.goto("/projects");
  await page.getByRole("button", { name: "새 과제" }).click();
  await page.getByRole("form", { name: "새 과제 만들기" }).getByLabel("과제 제목").fill("시험용 날짜 과제");
  await page.getByRole("form", { name: "새 과제 만들기" }).getByRole("button", { name: "과제 만들기" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "시험용 날짜 과제" })).toBeVisible();
  const order = await dateOrder(page);
  const patches = watchPatches(page);
  const deadline = page.getByRole("list", { name: "기한 목록" }).getByRole("listitem").filter({ hasText: "완료예정일" });

  // ① 빈 칸에 한 자씩 — 치는 동안에는 저장 요청이 없다, 칸을 벗어나면 끝까지 친 값이 한 번 저장된다
  const first = dayFromNow(40);
  await typeDate(page, "완료예정일", first, order);
  await expect(page.getByLabel("완료예정일")).toHaveValue(first);
  expect(patches).toEqual([]);
  await page.getByLabel("완료예정일").blur();
  await expect(deadline).toContainText("D-40");
  expect(patches).toEqual([{ due_on: first }]);
  await expect(page.getByLabel("완료예정일")).toBeEnabled();

  // ② 있던 날짜를 다시 한 자씩 치고 Enter — 도중의 값(연도가 한두 자리인 날짜 등)은 한 번도 가지 않는다
  const second = dayFromNow(75);
  await typeDate(page, "완료예정일", second, order);
  await page.keyboard.press("Enter");
  await expect(deadline).toContainText("D-75");
  expect(patches).toEqual([{ due_on: first }, { due_on: second }]);
  await expect(page.getByLabel("완료예정일")).toHaveValue(second);

  // ③ 일(day) 자리에 0 만 치고 벗어난다 — 있던 날짜가 지워지지 않는다
  await page.getByLabel("완료예정일").focus();
  for (let i = 0; i < { ymd: 2, mdy: 1, dmy: 0 }[order]; i += 1) await page.keyboard.press("ArrowRight");
  await page.keyboard.type("0");
  await page.getByLabel("완료예정일").blur();
  await page.waitForTimeout(300);
  expect(patches.some((b) => b.due_on === null)).toBe(false);
  await expect(deadline).toContainText("완료예정일");
  await page.reload();
  await expect(page.getByLabel("완료예정일")).toHaveValue(second); // 저장된 날짜는 그대로다

  // ④ 착수일도 같은 방식 — 한 번만 저장되고 단계가 바뀐다
  const start = dayFromNow(-3);
  const before = patches.length;
  await typeDate(page, "착수일", start, order);
  await page.getByLabel("착수일").blur();
  await expect(page.locator('ol[aria-label$="과제 단계"] [aria-current="step"]')).toContainText("수행");
  expect(patches.slice(before)).toEqual([{ started_on: start }]);
  // 지나온 단계에는 완료 표시가 없다 — 지금 단계만 강조
  await expect(page.locator('ol[aria-label$="과제 단계"] svg')).toHaveCount(0);
  await expect(page.locator('ol[aria-label$="과제 단계"] [data-state="past"]')).toHaveCount(3);
});

for (const width of [390, 360]) {
  test(`좁은 화면(${width}px) — 내 과제·과제 폴더가 넘치지 않는다`, async ({ page }) => {
    await page.setViewportSize({ width, height: 844 });
    await loginStaff(page);
    const runId = await createRun(page);
    const projectId = await projectOf(page, runId);
    await page.getByRole("button", { name: "메뉴 열기" }).click();
    await page.getByRole("dialog", { name: "메뉴" }).getByRole("link", { name: /내 과제/ }).click();
    await expect(page.getByRole("heading", { level: 1, name: "내 과제" })).toBeVisible();
    await expect(page.getByRole("list", { name: "과제 목록" }).getByRole("listitem").first()).toBeVisible();
    await noOverflow(page);
    // 누를 자리(과제 제목 링크·새 과제·새 제안서)가 화면 폭 안
    for (const target of [page.locator(`a[href="/projects/${projectId}"]`), page.getByRole("button", { name: "새 과제" }), page.getByRole("main").getByRole("link", { name: "새 제안서" })]) {
      const box = (await target.boundingBox())!;
      expect(box.x).toBeGreaterThanOrEqual(0);
      expect(box.x + box.width).toBeLessThanOrEqual(width);
    }

    await page.locator(`a[href="/projects/${projectId}"]`).click();
    await expect(page.getByRole("list", { name: "문서 목록" })).toBeVisible();
    await page.getByLabel("완료예정일").fill(dayFromNow(12));
    await page.getByLabel("완료예정일").blur(); // 칸을 벗어날 때 저장한다
    await expect(page.getByRole("list", { name: "기한 목록" }).getByRole("listitem").filter({ hasText: "완료예정일" })).toContainText("D-12");
    await noOverflow(page);
    for (const target of [page.getByLabel("착수일"), page.getByLabel("완료예정일"), page.getByRole("button", { name: "제목 고치기" }), page.getByRole("link", { name: /제안서 열기/ })]) {
      const box = (await target.boundingBox())!;
      expect(box.x).toBeGreaterThanOrEqual(0);
      expect(box.x + box.width).toBeLessThanOrEqual(width);
      expect(box.height, "누를 자리 높이").toBeGreaterThanOrEqual(32);
    }
    await expectNoRunWord(page);
    await expectNoInternalIds(page);
    if (width === 390 && SHOTS) {
      await page.waitForTimeout(9_000); // 제안서를 만들며 뜬 알림이 걷힌 뒤 캡처 (캡처할 때만 기다린다)
      await shot(page, "project-folder-mobile");
    }
  });
}

test("공용 계정도 자기 과제를 보고, 사번 계정은 그 과제를 열 수 없다", async ({ page }) => {
  await loginGuest(page);
  const runId = await createRun(page);
  const projectId = await projectOf(page, runId);
  await page.goto("/projects");
  await expect(page.locator(`a[href="/projects/${projectId}"]`)).toBeVisible();
  await page.locator(`a[href="/projects/${projectId}"]`).click();
  await expect(page.getByRole("list", { name: "문서 목록" }).getByRole("listitem")).toHaveCount(1);
  await page.getByRole("button", { name: "로그아웃" }).click();

  await loginStaff(page, "E2E-0002");
  await page.goto(`/projects/${projectId}`);
  await expect(page.getByText("과제를 찾을 수 없습니다")).toBeVisible();
  await expect(page.getByRole("link", { name: "내 과제로" })).toBeVisible();
  await expect(page.getByRole("alert")).toHaveCount(0); // 오류 화면이 아니라 안내
});

test("서버가 과제 폴더를 껐으면 — 메뉴는 종전 내 제안서, /projects 는 안내만 (응답 전에 잠깐도 그려지지 않는다)", async ({ page }) => {
  await login(page);
  const runId = await createRun(page); // 스위치를 끄기 전에 만든 제안서 — 홈과 경로 표시를 볼 때 쓴다
  let healthCalls = 0;
  let projectCalls = 0;
  let release: () => void = () => undefined;
  const gate = new Promise<void>((resolve) => {
    release = resolve;
  });
  await page.route("**/healthz", async (route) => {
    healthCalls += 1;
    const res = await route.fetch();
    const body = (await res.json()) as Record<string, unknown>;
    await gate; // 스위치 응답을 붙잡아 둔다
    await route.fulfill({ response: res, json: { ...body, features: { ...((body.features as object) ?? {}), projects: false } } });
  });
  await page.route("**/v1/projects**", async (route) => {
    projectCalls += 1;
    await route.continue();
  });

  await page.goto("/projects");
  // 응답이 오기 전: 화면 틀은 그대로, 내 과제 화면도 꺼짐 안내도 아직 없다
  await expect(page.getByRole("navigation", { name: "현재 위치" })).toBeVisible();
  await page.waitForTimeout(600);
  await expect(page.getByRole("heading", { level: 1, name: "내 과제" })).toHaveCount(0);
  await expect(page.getByTestId("feature-off")).toHaveCount(0);
  expect(healthCalls).toBe(1);
  release();

  await expect(page.getByTestId("feature-off")).toBeVisible();
  await expect(page.getByRole("heading", { level: 1, name: "내 과제" })).toHaveCount(0);
  await expect(mainNav(page).getByRole("link", { name: /내 제안서/ })).toHaveAttribute("href", "/runs");
  await expect(mainNav(page).getByRole("link", { name: /내 과제/ })).toHaveCount(0);
  expect(projectCalls).toBe(0); // 꺼진 기능의 API 는 한 번도 부르지 않았다
  expect(healthCalls).toBe(1); // 스위치 조회는 한 번뿐

  // 종전 목록은 그대로 쓴다
  await mainNav(page).getByRole("link", { name: /내 제안서/ }).click();
  await expect(page).toHaveURL(/\/runs$/);
  await expect(page.getByRole("heading", { level: 1, name: "내 제안서" })).toBeVisible();
  await expect(page.getByTestId("run-rows").or(page.getByRole("main").getByText("아직 만든 제안서가 없습니다"))).toBeVisible();

  // 홈의 [전체 보기]와 제안서 화면의 경로 표시도 스위치를 따른다 — 내 제안서(/runs)
  await page.goto("/");
  await expect(page.getByRole("link", { name: "전체 보기", exact: true })).toHaveAttribute("href", "/runs");
  await page.goto(`/runs/${runId}/draft`);
  const crumbs = page.getByRole("navigation", { name: "현재 위치" });
  await expect(crumbs.getByRole("link", { name: "내 제안서" })).toHaveAttribute("href", "/runs");
  await expect(crumbs.getByRole("link", { name: "내 과제" })).toHaveCount(0);
});

test("스위치 조회가 실패하면 전부 켜진 것으로 보고 그린다", async ({ page }) => {
  await login(page);
  await page.route("**/healthz", (route) => route.fulfill({ status: 503, body: "down" }));
  await page.goto("/projects");
  await expect(page.getByRole("heading", { level: 1, name: "내 과제" })).toBeVisible();
  await expect(mainNav(page).getByRole("link", { name: /내 과제/ })).toBeVisible();
});
