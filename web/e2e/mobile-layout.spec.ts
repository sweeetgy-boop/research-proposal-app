/** 좁은 화면(390·360px) 배치 — 2026-12-15 모바일 점검 상위 3건.
 *  ③ 생성 시작 오류가 누른 자리에서 보인다 · 초안 보기의 긴 알림 배지가 줄을 바꿔 가로로 넘치지 않고 근거 패널 [닫기] 가 화면 안 ·
 *  ④ 저장 막대가 낮고 메모 칸이 넓다 · 통합 검색 결과 창이 화면 폭을 쓴다.
 *  가짜 백엔드는 수치 알림을 내지 않으므로 /draft 응답에 긴 알림 하나를 끼워 넣고, 생성 시작 오류는 POST /v1/runs 를 가로채 만든다.
 *  [오류·건의] 떠 있는 단추(ADR 0098) — 주요 화면(홈·새 제안서 ①~⑥·과제 폴더·연구계획서·공유 문서·특허·발표자료·홍보문)에서
 *  스크롤을 멈춘 자리(맨 위·가운데·맨 아래)마다 단추가 늘 다 보이고(기본 자리 또는 그 위 한정 범위 안) 막대·고정 요소와 겹치지 않으며,
 *  본문 조작 요소(입력 칸·글 칸 모서리·단추·링크)는 빈자리가 없는 화면(MAY_COVER)에서만 가린다.
 *  RRA_MOBILE_SHOTS=<폴더> 이면 화면을 캡처한다(1280 비교 캡처 포함, 없으면 1280 시험은 건너뜀). */
import { expect, test, type Page } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";
import { fillIdea, goPrecheck, login, loginStaff, waitFiguresDone } from "./helpers";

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

/** 멈춘 뒤 본문 조작 요소를 피해 기본 자리에서 위로 옮기는 한도(px) — `features/feedback/clearance.ts REST_RANGE` 와 같다 */
const REST_RANGE = 160;

/** [오류·건의] 단추 점검 — "자리"(늘 다 보이는가·기본 자리 또는 한정 범위 안인가), "고정"(막대·쪽지와 겹침),
 *  "조작"(본문 조작 요소를 가림 — 한정 범위 안에 빈자리가 없는 화면에서는 받아들인다). 화면에 보이는 것만(닫힌 펼침
 *  안은 뺀다), 단추 가장자리 2px 안쪽으로 본다(둥근 단추의 네모 모서리 1px 걸침은 겹침이 아니다). */
async function fabOverlaps(page: Page): Promise<string[]> {
  return page.evaluate((range) => {
    const fab = document.querySelector('[data-testid="feedback-button"]');
    if (!fab) return ["자리 단추 없음"];
    const f = fab.getBoundingClientRect();
    const out: string[] = [];
    if (f.left < 0 || f.top < 0 || f.right > innerWidth || f.bottom > innerHeight) out.push(`자리 화면 밖 ${Math.round(f.left)},${Math.round(f.top)}`);
    // 기본 자리 = 단추 가운데 세로줄의 아래에 붙은 고정 요소(막대·쪽지)들 위 — 그 위로 range 안이어야 한다
    const cx = f.left + f.width / 2;
    let stack = innerHeight;
    const bars = Array.from(document.body.querySelectorAll("*"))
      .filter((e) => e !== fab && !fab.contains(e) && ["fixed", "sticky"].includes(getComputedStyle(e).position))
      .map((e) => e.getBoundingClientRect())
      .filter((b) => b.width > 0 && b.height > 0 && b.left <= cx && cx <= b.right && b.top > innerHeight * 0.4)
      .sort((a, b) => b.bottom - a.bottom);
    for (const b of bars) if (b.bottom >= stack - 56 && b.top < stack) stack = b.top;
    const base = stack >= innerHeight ? 16 : innerHeight - stack + 8;
    const offset = innerHeight - f.bottom;
    if (offset > base + range + 4) out.push(`자리 기본 자리(${Math.round(base)})에서 ${Math.round(offset - base)}px 위`);
    const r = { left: f.left + 2, right: f.right - 2, top: f.top + 2, bottom: f.bottom - 2 };
    const pinned = (el: Element | null): Element | null => {
      for (let e = el; e && e !== document.body && e !== document.documentElement; e = e.parentElement) {
        const p = getComputedStyle(e).position;
        if (p === "fixed" || p === "sticky") return e;
      }
      return null;
    };
    const CONTROLS =
      "button, a[href], input:not([type=hidden]), textarea, select, summary, [role=button], [role=link], [role=tab], [role=checkbox], [role=radio], [role=switch], [role=combobox]";
    const name = (e: Element) => `${e.tagName.toLowerCase()}${e.getAttribute("data-testid") ? "#" + e.getAttribute("data-testid") : ""} "${(e.getAttribute("aria-label") ?? e.textContent ?? "").trim().slice(0, 24)}"`;
    for (const el of Array.from(document.body.querySelectorAll("*"))) {
      if (el === fab || fab.contains(el) || el.contains(fab)) continue;
      const b = el.getBoundingClientRect();
      if (b.width < 1 || b.height < 1) continue;
      if (!(r.left < b.right && b.left < r.right && r.top < b.bottom && b.top < r.bottom)) continue;
      if (!el.checkVisibility({ opacityProperty: true, visibilityProperty: true, contentVisibilityAuto: true })) continue;
      const pin = pinned(el);
      if (pin) {
        // 고정 요소 안의 글·배경이 실제로 보이는 것만 — 투명한 틀(쪽지 자리 등)은 빼고
        const cs = getComputedStyle(el);
        const painted = cs.backgroundColor !== "rgba(0, 0, 0, 0)" || cs.borderTopWidth !== "0px" || el.matches(CONTROLS) || (el.childElementCount === 0 && (el.textContent ?? "").trim() !== "");
        if (painted) out.push(`고정 ${name(el)}`);
      } else if (el.matches(CONTROLS)) {
        out.push(`조작 ${name(el)}`);
      }
    }
    return out;
  }, REST_RANGE);
}

/** 단추 자리가 멈출 때까지(스크롤이 멈춘 뒤 한 번 더 재고, 0.15초 움직인다) */
async function fabSettled(page: Page) {
  await page.waitForTimeout(450);
  let last = "";
  await expect
    .poll(async () => {
      await page.waitForTimeout(200);
      const now = JSON.stringify(await page.getByTestId("feedback-button").boundingBox());
      const same = now === last;
      last = now;
      return same;
    })
    .toBe(true);
}

/** 스크롤을 멈춘 세 자리(맨 위·가운데·맨 아래)에서 모은다 — 조작 요소를 가린 것은 `covered`, 나머지는 `found` */
async function fabCheck(page: Page, screen: string, found: string[], covered: string[]) {
  await page.waitForLoadState("networkidle");
  await expect(page.getByTestId("feedback-button")).toBeVisible();
  const spots: [string, string][] = [
    ["맨 위", "0"],
    ["가운데", "document.scrollingElement.scrollHeight / 2 - innerHeight / 2"],
    ["맨 아래", "document.scrollingElement.scrollHeight"],
  ];
  for (const [label, y] of spots) {
    await page.evaluate((expr) => window.scrollTo(0, Math.max(0, Math.round(Number(eval(expr))))), y);
    await fabSettled(page);
    for (const hit of await fabOverlaps(page)) (hit.startsWith("조작") ? covered : found).push(`${screen} · ${label}: ${hit}`);
  }
  await page.evaluate(() => window.scrollTo(0, 0));
  await shot(page, `fab_${page.viewportSize()!.width}_${screen.replace(/[^0-9a-z가-힣]+/gi, "_")}`);
}

/** 그림 카드의 단추 줄이 떠 있는 단추 높이를 지나는 동안 8px 마다 — 세 자리만 보면 20px 짜리 좁은 겹침을 놓친다 */
async function fabPastFigureButtons(page: Page, covered: string[]) {
  const last = page.getByRole("button", { name: /그림 빼기$/ }).first();
  await last.waitFor();
  const top = await last.evaluate((el) => el.getBoundingClientRect().top + scrollY);
  for (let at = 640; at >= 440; at -= 8) {
    await page.evaluate((y) => window.scrollTo(0, y), Math.round(top - at));
    await fabSettled(page);
    for (const hit of await fabOverlaps(page)) covered.push(`④ 그림 카드 · ${at}px: ${hit}`);
  }
}

/** 조작 요소가 촘촘해 한정 범위(REST_RANGE) 안에 빈자리가 없을 수 있는 화면 — 여기서만 단추가 조작 요소의 오른쪽 끝을
 *  가려도 된다(메뉴의 "오류·건의"로도 같은 일을 한다). 나머지 화면은 가림 0. */
const MAY_COVER = new Set<string>([
  "홈(로그인 전)", // 간편 입력 칸이 화면 아래쪽에 걸린다(390)
  "홈", // 제안서 목록의 단추가 촘촘하다(가운데)
  "① 입력", // 간편 입력 칸·[네 칸으로 나누기] (첫 화면)
  "연구계획서", // 여러 문장 칸이 이어진다(가운데)
]);

async function projectOfRun(page: Page, runId: string): Promise<string> {
  const r = await page.request.get(`/v1/runs/${runId}/project`);
  expect(r.ok()).toBeTruthy();
  return ((await r.json()) as { project: { id: string } }).project.id;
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

    test("[오류·건의] 단추가 주요 화면에서 막대·고정 요소·본문 조작 요소를 가리지 않는다", async ({ page }) => {
      test.setTimeout(420_000);
      const found: string[] = [];
      const covered: string[] = [];
      // 이 시험이 만든 작업 문서 — 끝나면 지운다(같은 서버를 쓰는 다른 spec 의 "내 … 목록" 건수·제목이 바뀌지 않게)
      const made: string[] = [];
      const docOf = (url: string) => /\/(d-[0-9a-z]{12})$/.exec(url)?.[1];
      const csrf = () => page.evaluate(() => sessionStorage.getItem("rra-csrf") ?? "");
      try {
        await page.goto("/");
        await fabCheck(page, "홈(로그인 전)", found, covered);
        await loginStaff(page);
        await fabCheck(page, "① 입력", found, covered);
        await fillIdea(page);
        await goPrecheck(page);
        await expect(page.getByRole("button", { name: /다음: 선행연구 브리핑/ })).toBeVisible({ timeout: 60_000 });
        await fabCheck(page, "② 유사과제 확인", found, covered);
        await page.getByRole("button", { name: /다음: 선행연구 브리핑/ }).click();
        await expect(page).toHaveURL(/\/new\/brief$/);
        await fabCheck(page, "② 선행연구 브리핑", found, covered);
        await page.getByRole("button", { name: /다음: 보강 질문/ }).click();
        await expect(page.getByRole("button", { name: /초안 생성 시작|답하고 생성 시작/ })).toBeVisible({ timeout: 30_000 });
        await fabCheck(page, "③ 보강 질문", found, covered);
        await page.getByRole("button", { name: /초안 생성 시작|답하고 생성 시작/ }).click();
        await expect(page.getByRole("heading", { name: "초안 본문" })).toBeVisible({ timeout: 30_000 });
        const runId = /\/runs\/([0-9a-f-]+)/.exec(page.url())![1]!;
        await waitFiguresDone(page, runId);
        const runScreens: [string, string][] = [
          ["", "제안서 진행"],
          ["idea", "① 입력 다시 보기"],
          ["draft", "③ 초안 보기"],
          ["edit", "④ 직접 수정"],
          ["versions", "버전"],
          ["final-review", "⑤ 최종 검토"],
          ["submit-check", "제출 전 점검"],
          ["finalize", "⑥ 최종 마무리"],
        ];
        for (const [sub, screen] of runScreens) {
          await page.goto(`/runs/${runId}${sub ? "/" + sub : ""}`);
          await fabCheck(page, screen, found, covered);
          if (sub === "edit") await fabPastFigureButtons(page, covered);
        }
        await page.goto("/");
        await fabCheck(page, "홈", found, covered);
        const projectId = await projectOfRun(page, runId);
        await page.goto(`/projects/${projectId}`);
        await fabCheck(page, "과제 폴더", found, covered);

        await page.getByRole("link", { name: "연구계획서로 이어 쓰기" }).click();
        await page.getByRole("button", { name: "이어 쓰기 시작" }).click();
        await expect(page).toHaveURL(/\/plans\/d-[a-z0-9]+$/, { timeout: 60_000 });
        made.push(docOf(page.url())!);
        await fabCheck(page, "연구계획서", found, covered);

        await page.goto(`/slides/new?project=${projectId}`);
        await page.getByRole("button", { name: "초안 만들기" }).click();
        await expect(page).toHaveURL(/\/slides\/d-[a-z0-9]+$/, { timeout: 60_000 });
        made.push(docOf(page.url())!);
        await fabCheck(page, "발표자료", found, covered);

        await page.goto("/patents");
        await page.getByLabel("과제", { exact: true }).selectOption(projectId);
        await page.getByRole("button", { name: "선행기술 조사 시작" }).click();
        await expect(page).toHaveURL(/\/patents\/d-[0-9a-f]{12}$/, { timeout: 60_000 });
        made.push(docOf(page.url())!);
        await fabCheck(page, "특허 문서", found, covered);

        await page.goto("/promo");
        const search = page.getByRole("search", { name: "공시 요약문 찾기" });
        await search.getByLabel("과제명").fill("선로 배수");
        await search.getByRole("button", { name: "찾기" }).click();
        await page.getByRole("group", { name: "공시 요약문 고르기" }).getByRole("radio").first().check();
        await page.getByRole("button", { name: "초안 만들기" }).click();
        await expect(page).toHaveURL(/\/promo\/d-[0-9a-f]{12}$/, { timeout: 30_000 });
        made.push(docOf(page.url())!);
        await fabCheck(page, "연구과제 홍보문", found, covered);

        // 공유 문서 — 공용 경로로 만들 수 있는 서식 문서 하나(지어낸 값)
        const res = await page.request.post(`/v1/projects/${projectId}/docs`, {
          headers: { "X-RRA-CSRF": await csrf() },
          data: { kind: "report", title: "지어낸 공유 시험 보고서", form_id: "bylaw_annex06", content: { values: { project_title: "지어낸 배수 개선 연구" } } },
        });
        expect(res.status()).toBe(201);
        const shared = (await res.json()).doc.id as string;
        made.push(shared);
        await page.goto(`/shares/docs/${shared}`);
        await fabCheck(page, "공유 문서", found, covered);

        // 단추는 늘 다 보이고 기본 자리 또는 한정 범위 안, 막대·쪽지와는 겹치지 않는다
        expect(found, found.join("\n")).toEqual([]);
        // 본문 조작 요소 — 한정 범위 안에 빈자리가 없는 화면만 가린다(그 목록은 시험 기록에 남긴다)
        test.info().annotations.push({ type: "fab-covered", description: covered.join("\n") || "없음" });
        console.log(`[fab-covered ${width}px]\n${covered.join("\n") || "없음"}`);
        const screensOf = (list: string[]) => list.map((c) => c.split(" · ")[0]);
        const unexpected = covered.filter((c) => !MAY_COVER.has(screensOf([c])[0]!));
        expect(unexpected, unexpected.join("\n")).toEqual([]);
      } finally {
        const headers = { "X-RRA-CSRF": await csrf().catch(() => "") };
        for (const id of made.filter(Boolean)) await page.request.delete(`/v1/docs/${id}`, { headers }).catch(() => undefined);
      }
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
        nav.getByRole("link", { name: /내 과제/ }),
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
