/** 사용 실적 (ADR 0101)
 *  - 관리자 토큰 → /admin → [사용 실적] 탭 → 날짜를 한 자씩 쳐도 묻지 않고 [조회] 때만 묻는다 → 요약 숫자·표.
 *  - 사번 계정·공용 계정에게는 관리자 화면이 열리지 않고, 주소도 403.
 *  - 좁은 화면(390px)에서 가로로 넘치지 않는다.
 *  e2e 서버(가짜 모드)는 시험 사이에 상태를 쥐고 있다 — 숫자는 "적어도 n" 으로 본다. 제목은 지어낸 것이다.
 *  RRA_USAGE_SHOTS=<폴더> 이면 화면을 캡처한다(docs/history/screens). */
import { expect, test, type Browser, type Page } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";
import { expectNoRunWord, login, loginGuest, loginStaff } from "./helpers";
import { expectNoInternalIds } from "./helpers-text";

const SHOTS = process.env.RRA_USAGE_SHOTS ?? "";
const TITLE = `지어낸 사용 실적 시험 문서 ${Date.now().toString(36)}`;

async function shot(page: Page, name: string) {
  if (!SHOTS) return;
  fs.mkdirSync(SHOTS, { recursive: true });
  await page.screenshot({ path: path.join(SHOTS, `${name}.png`), fullPage: true });
}

async function noOverflow(page: Page) {
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  expect(overflow, "가로 넘침").toBeLessThanOrEqual(0);
}

/** 한국 날짜 오늘(YYYY-MM-DD) */
const kstToday = () => new Date(Date.now() + 9 * 3_600_000).toISOString().slice(0, 10);

/** 사번 계정으로 과제 하나와 작업 문서 하나를 만든다 — 사용 실적에 셀 것 */
async function staffMakesADoc(browser: Browser) {
  const context = await browser.newContext({ baseURL: test.info().project.use.baseURL, locale: "ko-KR" });
  const page = await context.newPage();
  await loginStaff(page);
  const csrf = await page.evaluate(() => sessionStorage.getItem("rra-csrf") ?? "");
  const made = await page.request.post("/v1/projects", { headers: { "X-RRA-CSRF": csrf }, data: { title: TITLE } });
  expect(made.status()).toBe(201);
  const project = (await made.json()).project.id as string;
  const doc = await page.request.post(`/v1/projects/${project}/docs`, {
    headers: { "X-RRA-CSRF": csrf },
    data: { kind: "report", title: TITLE },
  });
  expect(doc.status(), await doc.text()).toBe(201);
  await context.close();
}

async function openUsage(page: Page) {
  await login(page);
  await page.goto("/admin");
  await page.getByRole("tab", { name: "사용 실적" }).click();
  await expect(page).toHaveURL(/\/admin\?tab=usage$/);
  await expect(page.getByTestId("usage-report")).toBeVisible();
}

const count = async (page: Page, testId: string) => Number((await page.getByTestId(testId).locator("p").nth(1).innerText()).replace(/,/g, ""));

test.describe("사용 실적", () => {
  test("관리자 — 탭을 열면 최근 30일, 날짜는 [조회] 때만 묻고, 숫자·표가 보인다", async ({ page, browser }) => {
    await staffMakesADoc(browser);
    const asked: string[] = [];
    page.on("request", (r) => {
      if (r.url().includes("/v1/admin/usage")) asked.push(r.url());
    });
    await openUsage(page);
    // 끝일 = 서버의 오늘(운영은 한국 날짜 — 시험 서버의 시간대에 따라 하루 다를 수 있어 칸에서 읽는다)
    await expect(page.getByTestId("usage-period")).toContainText("(30일, 일 단위)");
    const today = await page.getByLabel("끝일").inputValue();
    expect([kstToday(), new Date().toISOString().slice(0, 10)]).toContain(today);
    await expect(page.getByTestId("usage-period")).toContainText(`~ ${today} (30일`);
    await expect(page.getByTestId("usage-features").getByRole("row", { name: /유사과제 확인/ })).toContainText("—"); // 가짜 모드는 선택 기록 파일이 없다
    await expect(page.getByTestId("usage-series").getByRole("row")).toHaveCount(31);
    await expect(page.locator("body")).not.toContainText(TITLE);
    await expectNoRunWord(page);
    await expectNoInternalIds(page);
    await shot(page, "usage-tab");

    // 시작일을 한 자씩 친다 — 치는 동안은 묻지 않는다
    const before = asked.length;
    const since = page.getByLabel("시작일");
    // 시험 브라우저(Chromium)의 날짜 칸은 화면 언어와 관계없이 월·일·연도 순서로 칸이 넘어간다
    await since.focus();
    await since.pressSequentially(`${today.slice(5, 7)}01${today.slice(0, 4)}`, { delay: 30 });
    await expect(since).toHaveValue(`${today.slice(0, 8)}01`);
    await page.getByLabel("묶음").selectOption("week");
    expect(asked.length, "치는 동안 묻지 않는다").toBe(before);
    await page.getByRole("button", { name: "조회" }).click();
    await expect(page.getByTestId("usage-period")).toContainText(`${today.slice(0, 8)}01 ~ ${today}`);
    await expect(page.getByTestId("usage-period")).toContainText("주 단위");
    expect(asked.length).toBe(before + 1);
    expect(asked.at(-1)).toContain(`since=${today.slice(0, 8)}01`);
    expect(asked.at(-1)).toContain("group=week");

    // [최근 7일] — 화면이 한국 날짜로 기간을 정해 바로 묻는다. 방금 만든 문서가 세어진다
    await page.getByRole("button", { name: "최근 7일" }).click();
    await expect(page.getByTestId("usage-period")).toContainText(`~ ${kstToday()} (7일, 주 단위)`);
    expect(await count(page, "usage-users")).toBeGreaterThanOrEqual(1);
    expect(await count(page, "usage-docs")).toBeGreaterThanOrEqual(1);
    const report = page.getByTestId("usage-documents").getByRole("row", { name: /^보고서/ });
    expect(Number((await report.locator("td").innerText()).replace(/,/g, ""))).toBeGreaterThanOrEqual(1);
    await expect(page.locator("body")).not.toContainText(TITLE);

    // 응답 글에도 제목·소유자 키가 없다
    const r = await page.request.get("/v1/admin/usage");
    expect(r.status()).toBe(200);
    const text = await r.text();
    expect(text).not.toContain(TITLE);
    expect(text).not.toMatch(/staff-[0-9a-f]{12}|guest-e2e/);
    // 주소에 잘못된 날짜 — 한국어 안내
    const bad = await page.request.get("/v1/admin/usage?since=2026-13-01");
    expect(bad.status()).toBe(422);
    expect((await bad.json()).detail).toContain("2026-12-01 꼴로");
    await expect(page.getByTestId("usage-features-notes")).toContainText("② 실행 횟수가 아닙니다");
  });

  test("사번 계정·공용 계정 — 관리자 화면·사용 실적 탭이 없고 주소는 403", async ({ page, browser }) => {
    await loginStaff(page);
    await page.goto("/admin?tab=usage");
    await expect(page.getByTestId("access-admin")).toContainText("관리자만 볼 수 있는 화면입니다.");
    await expect(page.getByRole("tab", { name: "사용 실적" })).toHaveCount(0);
    expect((await page.request.get("/v1/admin/usage")).status()).toBe(403);

    const context = await browser.newContext({ baseURL: test.info().project.use.baseURL, locale: "ko-KR" });
    const other = await context.newPage();
    await loginGuest(other);
    expect((await other.request.get("/v1/admin/usage")).status()).toBe(403);
    await context.close();
  });

  test("좁은 화면 390px — 기간 칸·요약·표가 넘치지 않는다", async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await openUsage(page);
    await noOverflow(page);
    await page.getByRole("button", { name: "최근 1년" }).click();
    await page.getByLabel("묶음").selectOption("month");
    await page.getByRole("button", { name: "조회" }).click();
    await expect(page.getByTestId("usage-period")).toContainText("월 단위");
    await noOverflow(page);
    const button = await page.getByRole("button", { name: "조회" }).boundingBox();
    expect(button!.x + button!.width).toBeLessThanOrEqual(390);
    await shot(page, "usage-390");
  });
});
