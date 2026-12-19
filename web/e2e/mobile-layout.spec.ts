/** 좁은 화면(390·360px) 배치 — 2026-12-15 모바일 점검 상위 3건.
 *  ③ 생성 시작 오류가 누른 자리에서 보인다 · 초안 보기의 긴 알림 배지가 줄을 바꿔 가로로 넘치지 않고 근거 패널 [닫기] 가 화면 안 ·
 *  ④ 저장 막대가 낮고 메모 칸이 넓다 · 통합 검색 결과 창이 화면 폭을 쓴다.
 *  가짜 백엔드는 수치 알림을 내지 않으므로 /draft 응답에 긴 알림 하나를 끼워 넣고, 생성 시작 오류는 POST /v1/runs 를 가로채 만든다.
 *  RRA_MOBILE_SHOTS=<폴더> 이면 화면을 캡처한다(1280 비교 캡처 포함, 없으면 1280 시험은 건너뜀). */
import { expect, test, type Page } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";
import { fillIdea, goPrecheck, login, waitFiguresDone } from "./helpers";

test.afterEach(async ({ page }) => {
  await page.unrouteAll({ behavior: "ignoreErrors" });
});

const SHOTS = process.env.RRA_MOBILE_SHOTS ?? "";
const LONG_ALERT = "입력·근거에 없는 수치 12.5%, 340억원, 2027년, 1,200km: 보수 주기를 현행 대비 30% 단축하여 연간";

async function shot(page: Page, name: string, fullPage = false) {
  if (!SHOTS) return;
  fs.mkdirSync(SHOTS, { recursive: true });
  await page.screenshot({ path: path.join(SHOTS, `${name}.png`), fullPage });
}

/** 측정값 — 캡처할 때 SHOTS/measure.jsonl 에 남긴다(전후 비교용) */
function record(width: number, key: string, value: number) {
  if (!SHOTS) return;
  fs.mkdirSync(SHOTS, { recursive: true });
  fs.appendFileSync(path.join(SHOTS, "measure.jsonl"), JSON.stringify({ width, key, value }) + "\n");
}

async function overflow(page: Page) {
  return page.evaluate(() => ({
    scroll: document.scrollingElement!.scrollWidth,
    inner: window.innerWidth,
  }));
}

/** ①→②→브리핑→③ 보강 질문 화면까지 */
async function toClarify(page: Page) {
  await fillIdea(page);
  await goPrecheck(page);
  await page.getByRole("button", { name: /다음: 선행연구 브리핑/ }).click();
  await expect(page).toHaveURL(/\/new\/brief$/);
  await page.getByRole("button", { name: /다음: 보강 질문/ }).click();
  await expect(page).toHaveURL(/\/new\/clarify$/);
  await expect(page.getByRole("button", { name: /초안 생성 시작|답하고 생성 시작/ })).toBeVisible({ timeout: 30_000 });
}

/** 초안 응답의 근거 있는 첫 문장에 긴 수치 알림을 붙인다 */
async function injectLongAlert(page: Page, id: string) {
  await page.route(`**/v1/runs/${id}/draft`, async (route) => {
    const res = await route.fetch();
    const body = await res.json();
    // 이미 알림이 붙은 문장은 첫 알림만 배지로 보이므로, 알림 없는 문장(근거 있는 것 우선)에 붙인다
    type Sec = { key: string; sentences: { evidence: string[] }[] };
    const taken = new Set((body.problems as { section: string; sentence: number | null }[]).map((p) => `${p.section}:${p.sentence}`));
    const free = (body.sections as Sec[])
      .filter((s) => s.key !== "title")
      .flatMap((s) => s.sentences.map((x, i) => ({ key: s.key, i, ev: x.evidence.length })))
      .filter((x) => !taken.has(`${x.key}:${x.i}`));
    const target = free.find((x) => x.ev > 0) ?? free[0]!;
    const sec = { key: target.key };
    const idx = target.i;
    body.problems = [
      ...body.problems,
      {
        section: sec.key,
        code: "unsupported_number",
        severity: "warning",
        message: LONG_ALERT,
        sentence: idx,
      },
    ];
    await route.fulfill({ response: res, json: body });
  });
}

for (const width of [390, 360]) {
  test.describe(`${width}px`, () => {
    test.use({
      viewport: { width, height: 740 },
      isMobile: true,
      hasTouch: true,
    });

    test("③ 생성 시작 오류가 화면 안 · 초안 긴 알림 줄바꿈 · 근거 패널 · ④ 저장 막대", async ({ page }) => {
      test.setTimeout(150_000);
      await login(page);
      await toClarify(page);

      // ③ 아래 막대의 [다음: 초안 생성] 을 눌렀는데 서버가 실패 — 오류 안내가 지금 보이는 화면 안에 있어야 한다
      let failed = false;
      await page.route(/\/v1\/runs$/, async (route) => {
        if (route.request().method() !== "POST" || failed) return route.fallback();
        failed = true;
        await route.fulfill({
          status: 500,
          contentType: "application/problem+json",
          body: JSON.stringify({
            type: "about:blank",
            title: "error",
            status: 500,
            detail: "시험용 생성 시작 오류",
          }),
        });
      });
      await page.evaluate(() => window.scrollTo(0, document.scrollingElement!.scrollHeight));
      await page.getByRole("button", { name: "다음: 초안 생성" }).tap();
      const banner = page.getByRole("alert").filter({ hasText: "시험용 생성 시작 오류" });
      await expect(banner).toBeVisible();
      await expect.soft(banner).toBeInViewport();
      await page.waitForTimeout(600); // 부드러운 스크롤이 끝난 뒤 캡처
      const bb = await banner.boundingBox();
      record(width, "start_error_top", Math.round(bb!.y));
      await shot(page, `w${width}_C_start_error`);

      await page.unrouteAll({ behavior: "ignoreErrors" });
      await page.getByRole("button", { name: "다음: 초안 생성" }).tap();
      await expect(page).toHaveURL(/\/runs\/[0-9a-f-]+(\/draft)?$/, {
        timeout: 30_000,
      });
      const id = /\/runs\/([0-9a-f-]+)/.exec(page.url())![1]!;
      await expect(page.getByRole("heading", { name: "초안 본문" })).toBeVisible({ timeout: 30_000 });

      // ③ 초안 보기 — 긴 알림 배지가 있어도 가로 스크롤이 없다
      await injectLongAlert(page, id);
      await page.goto(`/runs/${id}/draft`);
      const row = page.locator("div[id^='sent-']", { hasText: LONG_ALERT });
      const badge = row.getByText(LONG_ALERT, { exact: true });
      await expect(badge).toBeVisible();
      await badge.scrollIntoViewIfNeeded();
      await shot(page, `w${width}_F_draft_badge`);
      const o = await overflow(page);
      record(width, "draft_scroll_width", o.scroll);
      expect.soft(o.scroll, `페이지 폭 ${o.scroll} > 화면 ${o.inner}`).toBeLessThanOrEqual(width);

      // 근거 패널 — [닫기] 가 화면 안에 다 들어온다
      const open = row.getByRole("button", { name: /근거 \d+건 보기/ });
      await open.evaluate((el) => el.scrollIntoView({ block: "center" })); // 아래 고정 막대에 가리지 않게
      await open.click();
      const dialog = page.getByRole("dialog", { name: "근거 보기" });
      await expect(dialog).toBeVisible();
      await shot(page, `w${width}_F_evidence_panel`);
      const close = await dialog.getByRole("button", { name: "닫기" }).boundingBox();
      const box = await dialog.boundingBox();
      record(width, "evidence_close_right", Math.round(close!.x + close!.width));
      record(width, "evidence_panel_right", Math.round(box!.x + box!.width));
      expect.soft(close!.x).toBeGreaterThanOrEqual(0);
      expect.soft(close!.x + close!.width).toBeLessThanOrEqual(width);
      expect.soft(box!.x).toBeGreaterThanOrEqual(0);
      expect.soft(box!.x + box!.width).toBeLessThanOrEqual(width);
      await page.keyboard.press("Escape");
      await expect(dialog).toBeHidden();

      // ④ 저장 막대 — 낮고(≤ 110px) 메모 칸이 넓다(360 에서 ≥ 280px)
      await page.unrouteAll({ behavior: "ignoreErrors" });
      await waitFiguresDone(page, id);
      await page.goto(`/runs/${id}/edit`);
      const note = page.locator("#note");
      await expect(note).toBeVisible({ timeout: 30_000 });
      await page.waitForTimeout(500);
      await shot(page, `w${width}_BH_edit_bar`);
      const bar = await note.locator("xpath=ancestor::div[contains(@class,'sticky')][1]").boundingBox();
      const input = await note.boundingBox();
      record(width, "save_bar_height", Math.round(bar!.height));
      record(width, "memo_width", Math.round(input!.width));
      expect.soft(bar!.height, `저장 막대 높이 ${bar!.height}`).toBeLessThanOrEqual(110);
      expect.soft(input!.width, `메모 칸 폭 ${input!.width}`).toBeGreaterThanOrEqual(width - 80);
      await expect(note).toHaveAccessibleName(/저장 메모/);
      const eo = await overflow(page);
      expect.soft(eo.scroll).toBeLessThanOrEqual(width);
    });

    test("접는 메뉴(묶음 머리글·접기 단추·공통 메뉴)가 화면 안에 들어온다", async ({ page }) => {
      await login(page);
      await page.getByRole("button", { name: "메뉴 열기" }).tap();
      const menu = page.getByRole("dialog", { name: "메뉴" });
      await expect(menu).toBeVisible();
      const nav = menu.getByRole("navigation", { name: "주 메뉴(접는 메뉴)" });
      await shot(page, `w${width}_M_menu`);
      const panel = await menu.boundingBox();
      expect(panel!.x).toBeGreaterThanOrEqual(0);
      expect(panel!.x + panel!.width, `메뉴 폭 ${panel!.width}`).toBeLessThanOrEqual(width);
      // 머리글 글자·접기 단추·항목·공통 메뉴가 모두 메뉴 폭 안, 글자가 잘리지 않는다
      const parts = [
        nav.getByRole("link", { name: "연구작업실" }),
        nav.getByRole("button", { name: "연구작업실 메뉴 접기" }),
        nav.getByRole("link", { name: "새 제안서" }),
        nav.getByRole("link", { name: /내 제안서/ }),
        nav.getByRole("link", { name: "작성 가이드" }),
        nav.getByRole("link", { name: "자료 현황" }),
      ];
      for (const part of parts) {
        await expect(part).toBeVisible();
        const b = await part.boundingBox();
        expect(b!.x).toBeGreaterThanOrEqual(panel!.x);
        expect(b!.x + b!.width).toBeLessThanOrEqual(panel!.x + panel!.width);
        expect(b!.height, "누를 자리 높이").toBeGreaterThanOrEqual(36);
      }
      const clipped = await nav.locator("span.truncate").evaluateAll((els) => els.filter((el) => el.scrollWidth > el.clientWidth).map((el) => el.textContent));
      expect(clipped, `잘린 메뉴 글자: ${clipped.join(", ")}`).toEqual([]);
      // 접기 단추는 손가락으로 눌러도 접힌다
      await nav.getByRole("button", { name: "연구작업실 메뉴 접기" }).tap();
      await expect(nav.getByRole("link", { name: "새 제안서" })).toBeHidden();
      await nav.getByRole("button", { name: "연구작업실 메뉴 펴기" }).tap();
      await expect(nav.getByRole("link", { name: "새 제안서" })).toBeVisible();
      const o = await overflow(page);
      expect(o.scroll).toBeLessThanOrEqual(width);
    });

    test("통합 검색 결과 창이 화면 폭을 쓴다", async ({ page }) => {
      await login(page);
      const box = page.getByRole("combobox", { name: "제안서·자료 통합 검색" });
      await box.tap();
      await box.fill("궤도");
      const list = page.getByRole("listbox", { name: "통합 검색 결과" });
      await expect(list.getByRole("group", { name: "자료" }).getByRole("option").first()).toBeVisible();
      await shot(page, `w${width}_A_search_results`);
      const r = await list.boundingBox();
      record(width, "search_panel_width", Math.round(r!.width));
      expect(r!.width, `결과 창 폭 ${r!.width}`).toBeGreaterThanOrEqual(width - 32);
      expect(r!.x).toBeGreaterThanOrEqual(0);
      expect(r!.x + r!.width).toBeLessThanOrEqual(width);
      const o = await overflow(page);
      expect(o.scroll).toBeLessThanOrEqual(width);
    });
  });
}

/** 넓은 화면 비교 캡처 — 캡처할 때만 */
test.describe("1280px 비교 캡처", () => {
  test.skip(!SHOTS, "RRA_MOBILE_SHOTS 가 없으면 건너뜀");
  test.use({ viewport: { width: 1280, height: 900 } });

  test("세 화면", async ({ page }) => {
    test.setTimeout(150_000);
    await login(page);
    const box = page.getByRole("combobox", { name: "제안서·자료 통합 검색" });
    await box.fill("궤도");
    await expect(page.getByRole("listbox", { name: "통합 검색 결과" }).getByRole("option").first()).toBeVisible();
    await shot(page, "w1280_A_search_results");
    await page.keyboard.press("Escape");
    await page.goto("/new");
    await toClarify(page);
    await page.route(/\/v1\/runs$/, async (route) => {
      if (route.request().method() !== "POST") return route.fallback();
      await route.fulfill({
        status: 500,
        contentType: "application/problem+json",
        body: JSON.stringify({
          title: "error",
          status: 500,
          detail: "시험용 생성 시작 오류",
        }),
      });
    });
    await page.getByRole("button", { name: /초안 생성 시작|답하고 생성 시작/ }).click();
    await expect.soft(page.getByRole("alert").filter({ hasText: "시험용 생성 시작 오류" })).toBeInViewport();
    await page.waitForTimeout(600);
    await shot(page, "w1280_C_start_error");
    await page.unrouteAll({ behavior: "ignoreErrors" });
    await page.getByRole("button", { name: /초안 생성 시작|답하고 생성 시작/ }).click();
    await expect(page).toHaveURL(/\/runs\/[0-9a-f-]+(\/draft)?$/, {
      timeout: 30_000,
    });
    const id = /\/runs\/([0-9a-f-]+)/.exec(page.url())![1]!;
    await injectLongAlert(page, id);
    await page.goto(`/runs/${id}/draft`);
    const badge = page.locator("div[id^='sent-']", { hasText: LONG_ALERT }).getByText(LONG_ALERT, { exact: true });
    await badge.scrollIntoViewIfNeeded();
    await shot(page, "w1280_F_draft_badge");
    await page.unrouteAll({ behavior: "ignoreErrors" });
    await waitFiguresDone(page, id);
    await page.goto(`/runs/${id}/edit`);
    await expect(page.locator("#note")).toBeVisible({ timeout: 30_000 });
    await page.waitForTimeout(500);
    await shot(page, "w1280_BH_edit_bar");
  });
});
