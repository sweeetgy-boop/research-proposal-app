/** 성과 홍보문 (ADR 0106) — 가짜 모드(가짜 AI·이 기능에만 겹친 지어낸 공시 요약문).
 *  - 메뉴 "연구정보실 › 성과 홍보문" → /promo
 *  - 과제명을 한 자씩 쳐도 찾지 않는다 → [찾기] → 고를 수 있는 요약문 하나(일반 요약·진행 중·만료는 없다)
 *  - 세 갈래 → [초안 만들기] → 맨 위 안내·근거·뺀 문장 수, 갈래별 탭, 영상 대본 표
 *  - 고치기: 요약문에 없는 수치는 저장되지 않는다(안내), 고친 글은 저장된다 — 치는 동안 저장 요청 없음
 *  - 한글 파일 내려받기(zip — mimetype 이 맨 앞), 좁은 화면(390px) 넘침 없음, 화면에 내부 번호·"run" 없음
 *  RRA_PROMO_SHOTS=<폴더> 이면 화면을 캡처한다(docs/history/screens). */
import { expect, test, type Page } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";
import { expectNoRunWord, loginStaff, mainNav } from "./helpers";
import { expectNoInternalIds } from "./helpers-text";

const SHOTS = process.env.RRA_PROMO_SHOTS ?? "";
const TITLE = "선로 배수 상태 영상 판독 연구 (가짜)";

async function shot(page: Page, name: string, fullPage = true) {
  if (!SHOTS) return;
  fs.mkdirSync(SHOTS, { recursive: true });
  await page.screenshot({ path: path.join(SHOTS, `${name}.png`), fullPage });
}

async function noOverflow(page: Page) {
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  expect(overflow, "가로 넘침").toBeLessThanOrEqual(0);
}

/** 과제명을 한 자씩 → [찾기] → 고르기 → [초안 만들기]. 치는 동안 요청하지 않는 것을 함께 본다 */
async function makeDraft(page: Page, shotName = "") {
  const asked: string[] = [];
  page.on("request", (req) => {
    if (req.url().includes("/v1/promo/sources") || (req.method() === "POST" && req.url().includes("/v1/promo/"))) asked.push(req.url());
  });
  const search = page.getByRole("search", { name: "공시 요약문 찾기" });
  await search.getByLabel("과제명").pressSequentially("선로 배수", { delay: 30 });
  expect(asked, "치는 동안 찾지 않는다").toEqual([]);
  await search.getByRole("button", { name: "찾기" }).click();
  const picker = page.getByRole("group", { name: "공시 요약문 고르기" });
  await expect(picker.getByRole("radio")).toHaveCount(1); // 일반 요약·진행 중·만료 자료는 없다
  await picker.getByRole("radio", { name: new RegExp(TITLE.replace(/[()]/g, "\\$&")) }).check();
  const kinds = page.getByRole("group", { name: "만들 글" });
  for (const name of [/보도자료/, /사내 소식/, /영상 대본/]) await expect(kinds.getByRole("checkbox", { name })).toBeChecked();
  await expectNoInternalIds(page); // 고르기 목록에도 저장소 문서 번호가 보이지 않는다
  if (shotName) await shot(page, shotName);
  await page.getByRole("button", { name: "초안 만들기" }).click();
  await expect(page.getByRole("heading", { level: 1, name: TITLE })).toBeVisible({ timeout: 30_000 });
  expect(asked.filter((u) => u.endsWith("/v1/promo/ai/draft"))).toHaveLength(1);
  await expect(page).toHaveURL(/\/promo\/d-[0-9a-f]{12}$/);
}

test.describe("넓은 화면", () => {
  test.use({ viewport: { width: 1280, height: 900 } });

  test("메뉴 → 요약문 고르기 → 세 갈래 → 고치기 → 한글 파일", async ({ page }) => {
    await loginStaff(page);
    const nav = mainNav(page);
    await expect(nav.getByRole("link", { name: "연구정보실" })).toBeVisible();
    await nav.getByRole("link", { name: "성과 홍보문" }).click();
    await expect(page).toHaveURL(/\/promo$/);
    await expect(page.getByRole("heading", { level: 1, name: "성과 홍보문" })).toBeVisible();

    await makeDraft(page, "promo-pick");
    const notice = page.getByRole("status", { name: "초안 안내" });
    await expect(notice).toContainText("초안 — 홍보 담당 확인 전 배포하지 마십시오");
    await expect(notice).toContainText(`근거: 「${TITLE}」 공시 요약문 (2024, 기술연구처)`);
    await expect(notice).toContainText("요약문에서 확인되지 않아 뺀 문장·칸 6개"); // 가짜 AI 가 섞은 지어낸 문장
    const tabs = page.getByRole("tablist", { name: "갈래" });
    await expect(tabs.getByRole("tab")).toHaveText(["보도자료", "사내 소식", "영상 대본"]);
    const press = page.getByTestId("promo-press");
    await expect(press).toContainText("선로 배수로 막힘을 영상으로 자동 판독하는 방법을 개발하였다.");
    await expect(press).toContainText("빈칸 — 홍보 담당이 적습니다");
    await expect(press).not.toContainText("99%");
    await expect(press).not.toContainText("홍길동");
    await expectNoInternalIds(page);
    await expectNoRunWord(page);
    await shot(page, "promo-draft");

    await tabs.getByRole("tab", { name: "영상 대본" }).click();
    const table = page.getByRole("table", { name: "영상 대본" });
    await expect(table.getByRole("columnheader")).toHaveText(["번호", "화면", "자막", "내레이션"]);
    await expect(table.getByRole("row")).toHaveCount(4); // 머리 + 장면 3 (지어낸 수치 장면은 빠졌다)

    // 고치기 — 요약문에 없는 수치는 저장되지 않는다, 치는 동안 저장하지 않는다
    await tabs.getByRole("tab", { name: "사내 소식" }).click();
    await page.getByRole("button", { name: "사내 소식 고치기" }).click();
    const editor = page.getByRole("group", { name: "사내 소식 고치기" });
    const puts: string[] = [];
    page.on("request", (req) => {
      if (req.method() === "PUT") puts.push(req.url());
    });
    const body = editor.getByLabel("사내 소식 본문");
    await body.fill("");
    await body.pressSequentially("시험 구간 13곳에서 견주었다.", { delay: 20 });
    expect(puts, "치는 동안 저장하지 않는다").toEqual([]);
    await editor.getByRole("button", { name: "저장" }).click();
    await expect(editor.getByRole("alert")).toContainText("요약문에 없는 수치");
    await body.fill("");
    await body.pressSequentially("시험 구간 12곳에서 판독 결과를 견주었다.", { delay: 20 });
    await editor.getByRole("button", { name: "저장" }).click();
    await expect(page.getByTestId("promo-news")).toContainText("시험 구간 12곳에서 판독 결과를 견주었다.");

    // 한글 파일
    const [download] = await Promise.all([page.waitForEvent("download"), page.getByRole("button", { name: "한글 파일 내려받기" }).click()]);
    expect(download.suggestedFilename()).toMatch(/\.hwpx$/);
    const head = fs.readFileSync(await download.path()).subarray(0, 40).toString("latin1");
    expect(head.startsWith("PK")).toBe(true);
    expect(head).toContain("mimetype");

    // 내 홍보문 목록에 남는다
    await nav.getByRole("link", { name: "성과 홍보문" }).click();
    await expect(page.getByRole("list", { name: "내 홍보문 목록" }).getByRole("link", { name: TITLE })).toBeVisible();
  });
});

test.describe("좁은 화면 (390px)", () => {
  test.use({ viewport: { width: 390, height: 844 } });

  test("고르기·초안·영상 대본 표·고치기가 넘치지 않는다", async ({ page }) => {
    await loginStaff(page);
    await page.goto("/promo");
    await expect(page.getByRole("heading", { level: 1, name: "성과 홍보문" })).toBeVisible();
    await noOverflow(page);
    await makeDraft(page);
    await noOverflow(page);
    await page.getByRole("tab", { name: "영상 대본" }).click();
    await expect(page.getByRole("table", { name: "영상 대본" })).toBeVisible();
    await noOverflow(page);
    await page.getByRole("button", { name: "영상 대본 고치기" }).click();
    const editor = page.getByRole("group", { name: "영상 대본 고치기" });
    await expect(editor).toBeVisible();
    await noOverflow(page);
    const caption = editor.getByLabel("장면 1 자막");
    await caption.fill("");
    await caption.pressSequentially("배수로 판독", { delay: 20 });
    await editor.getByRole("button", { name: "저장" }).click();
    await expect(page.getByTestId("promo-video")).toContainText("배수로 판독");
    await noOverflow(page);
    await expectNoInternalIds(page);
    await expectNoRunWord(page);
    // 좁은 화면은 화면 한 장(뷰포트)으로 — 전체 쪽 캡처는 위쪽 고정 막대가 가운데에 겹쳐 찍힌다
    await page.evaluate(() => window.scrollTo(0, 0));
    await shot(page, "promo-video-390", false);
  });
});
