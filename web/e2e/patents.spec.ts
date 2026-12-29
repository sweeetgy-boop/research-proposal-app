/** 특허 문서 3종 (ADR 0104) — 가짜 모드(가짜 AI·가짜 특허 2건·시드 문서).
 *  메뉴 "특허 문서" → 과제 고르기 → 선행기술 조사서(선행 특허 표·검색식, 요약을 한 자씩 고쳐도 저장 요청 없음 → [저장])
 *  → 직무발명 신고서(발명자·기여도 빈칸, 고칠 칸 없음) → 명세서·청구항(부호·용어 점검 목록 → 한 자씩 고침 → [다시 점검] → [저장])
 *  → 한글 파일(첫 줄 "변리사 검토용 초안"). 모든 화면 맨 위 표시, 화면에 내부 번호·"run" 없음, 390px 넘침 없음.
 *  RRA_PATENTS_SHOTS=<폴더> 이면 화면을 캡처한다(docs/history/screens). */
import { expect, test, type Download, type Page } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";
import zlib from "node:zlib";
import { createRun, expectNoRunWord, loginStaff, mainNav } from "./helpers";
import { expectNoInternalIds } from "./helpers-text";
import { expectBoxNeverCovers } from "./helpers-ratings";

const SHOTS = process.env.RRA_PATENTS_SHOTS ?? "";
const BANNER = "변리사 검토용 초안 — 출원 서류로 바로 쓰지 마십시오";

/** 화면 캡처 — 뷰포트만(전체 쪽 캡처는 고정 사이드바·위쪽 막대가 본문과 겹쳐 찍힌다). focus 가 있으면 그 곳으로 굴린 뒤 */
async function shot(page: Page, name: string, focus?: ReturnType<Page["getByTestId"]>) {
  if (!SHOTS) return;
  fs.mkdirSync(SHOTS, { recursive: true });
  if (focus) await focus.evaluate((el) => el.scrollIntoView({ block: "center" }));
  else await page.evaluate(() => window.scrollTo(0, 0));
  await page.screenshot({ path: path.join(SHOTS, `${name}.png`) });
}

async function noOverflow(page: Page) {
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  expect(overflow, "가로 넘침").toBeLessThanOrEqual(0);
}

/** 내려받은 HWPX(zip)의 첫 섹션 글 — 로컬 파일 머리를 따라가 Contents/section0.xml 만 푼다 */
function sectionTexts(file: string): string[] {
  const buf = fs.readFileSync(file);
  let at = 0;
  while (at + 30 <= buf.length && buf.readUInt32LE(at) === 0x04034b50) {
    const method = buf.readUInt16LE(at + 8);
    const size = buf.readUInt32LE(at + 18);
    const nameLen = buf.readUInt16LE(at + 26);
    const extra = buf.readUInt16LE(at + 28);
    const name = buf.subarray(at + 30, at + 30 + nameLen).toString("utf8");
    const start = at + 30 + nameLen + extra;
    const data = buf.subarray(start, start + size);
    if (name === "Contents/section0.xml") {
      const xml = (method === 8 ? zlib.inflateRawSync(data) : data).toString("utf8");
      return [...xml.matchAll(/<hp:t>([^<]*)<\/hp:t>/g)].map((m) => m[1]!);
    }
    at = start + size;
  }
  throw new Error("section0.xml 을 찾지 못했습니다");
}

async function downloadAndRead(page: Page): Promise<{ name: string; texts: string[] }> {
  const [download]: [Download, void] = await Promise.all([
    page.waitForEvent("download"),
    page.getByRole("button", { name: "한글 파일 내려받기" }).click(),
  ]);
  await expectBoxNeverCovers(page); // 조사서·신고서·명세서 화면마다
  const file = await download.path();
  return { name: download.suggestedFilename(), texts: sectionTexts(file) };
}

async function checkScreen(page: Page) {
  await expect(page.getByTestId("review-banner").first()).toHaveText(BANNER);
  await expectNoRunWord(page);
  await expectNoInternalIds(page);
}

test("메뉴 → 과제 고르기 → 조사서 → 신고서(발명자 빈칸) → 명세서·청구항 → 점검 목록 → 한글 파일, 390px", async ({ page }) => {
  test.setTimeout(240_000);
  await loginStaff(page);
  const runId = await createRun(page);
  const r = await page.request.get(`/v1/runs/${runId}/project`);
  const projectId = ((await r.json()) as { project: { id: string } }).project.id;

  // 메뉴 "특허 문서" → 목록
  await mainNav(page).getByRole("link", { name: "특허 문서" }).click();
  await expect(page).toHaveURL(/\/patents$/);
  await expect(page.getByRole("heading", { level: 1, name: "특허 문서" })).toBeVisible();
  await checkScreen(page);

  // 과제 고르기 — 고르는 것만으로는 AI 요청이 나가지 않는다
  const aiPosts: string[] = [];
  const puts: string[] = [];
  page.on("request", (req) => {
    if (req.method() === "POST" && req.url().includes("/v1/patents/") && req.url().includes("/ai/")) aiPosts.push(req.url());
    if (req.method() === "PUT" && req.url().includes("/v1/docs/")) puts.push(req.url());
  });
  await page.getByLabel("과제", { exact: true }).selectOption(projectId);
  await expect(page.getByLabel("조사할 문서")).toBeVisible();
  expect(aiPosts).toEqual([]);
  await shot(page, "patents-list");
  await page.getByRole("button", { name: "선행기술 조사 시작" }).click();

  // 1. 선행기술 조사서
  await expect(page).toHaveURL(/\/patents\/d-[0-9a-f]{12}$/, { timeout: 60_000 });
  await expect(page.getByRole("navigation", { name: "특허 문서 단계" })).toContainText("1. 선행기술 조사서");
  const table = page.getByRole("list", { name: "선행 특허 표" });
  await expect(table.getByTestId("prior-patent")).toHaveCount(2);
  await expect(table.getByTestId("prior-patent").first()).toContainText("10-2999-");
  await expect(table.getByTestId("prior-patent").first()).toContainText("가상기술 주식회사");
  await expect(page.getByTestId("prior-art-queries")).not.toBeEmpty();
  await expect(page.getByTestId("prior-art-notices")).toContainText("뺐습니다");
  await checkScreen(page);
  const summary = page.getByLabel("요약 (한 줄에 한 문장)");
  await summary.click();
  await summary.press("End");
  await summary.pressSequentially(" 사람이 덧붙인 문장.", { delay: 15 });
  expect(puts, "치는 동안 저장하지 않는다").toEqual([]);
  await page.getByRole("button", { name: "저장", exact: true }).click();
  await expect(page.getByText("저장했습니다", { exact: true })).toBeVisible();
  await expect(summary).toHaveValue(/사람이 덧붙인 문장\./);
  expect(puts).toHaveLength(1);
  await shot(page, "patents-prior-art");
  const prior = await downloadAndRead(page);
  expect(prior.name).toMatch(/\.hwpx$/);
  expect(prior.texts[0]).toBe(BANNER);
  expect(prior.texts).toContain("선행기술 조사서");

  // 2. 직무발명 신고서 초안 — 발명자·기여도는 빈칸, 고칠 칸이 없다
  await page.getByRole("button", { name: "직무발명 신고서 초안 만들기" }).click();
  await expect(page.getByRole("navigation", { name: "특허 문서 단계" })).toContainText("2. 직무발명 신고서", { timeout: 60_000 });
  await expect(page.getByText("2. 직무발명 신고서 초안", { exact: true })).toBeVisible();
  await expect(page.getByTestId("disclosure-blank-inventors")).toContainText("(빈칸)");
  await expect(page.getByTestId("disclosure-blank-contribution")).toContainText("(빈칸)");
  await expect(page.getByRole("textbox", { name: "발명자" })).toHaveCount(0);
  await expect(page.getByTestId("form-note")).toContainText("양식 원본이 없어");
  await expect(page.getByLabel("발명의 명칭")).not.toHaveValue("");
  await checkScreen(page);
  await shot(page, "patents-disclosure");
  const disc = await downloadAndRead(page);
  expect(disc.texts[0]).toBe(BANNER);
  const shown = disc.texts.filter((t) => t);
  expect(shown.slice(-2)).toEqual(["【발명자】", "【기여도】"]); // 이름 뒤에 글이 없다

  // 3. 명세서·청구항 — 자동 점검 목록 → 한 자씩 고침 → [다시 점검] → [저장]
  //    (가짜 AI 의 "임계값(60)"·"판단부(120)" 문장과 부호표 "60 임계값" 줄은 이미 버려져 있다)
  await page.getByRole("button", { name: "특허 명세서·청구항 초안 만들기" }).click();
  await expect(page.getByText("3. 특허 명세서·청구항 초안", { exact: true })).toBeVisible({ timeout: 60_000 });
  const panel = page.getByTestId("term-check");
  await expect(panel.getByTestId("term-issue")).toHaveCount(3);
  await expect(panel).toContainText("부호 130(표시부) — 부호의 설명에만 있고 본문·청구항에 쓰이지 않습니다");
  await expect(panel).toContainText("발명의 설명에 없습니다");
  await expect(panel).toContainText("신고서·과제 글에 없는 구성요소입니다 — 발명자 확인 필요");
  await expect(page.getByLabel("발명을 실시하기 위한 구체적인 내용")).not.toHaveValue(/임계값|판단부/);
  await expect(page.locator("#sign-0")).toHaveValue("100");
  await expect(page.locator('input[id^="sign-"]:not([id^="sign-name"])')).toHaveCount(4); // 60 임계값 줄은 버려졌다
  await expect(page.getByTestId("drawings-note")).toContainText("도면은 직접 그려 주십시오");
  await expect(page.getByTestId("claim")).toHaveCount(2);
  await checkScreen(page);
  await shot(page, "patents-spec", page.getByTestId("term-check"));
  // 표시부(130)를 쓰는 문장을 한 자씩 덧붙인다
  const body = page.getByLabel("발명을 실시하기 위한 구체적인 내용");
  await body.click();
  await body.press("End");
  await body.pressSequentially("\n표시부(130)는 판단 결과를 보인다.", { delay: 5 });
  expect(puts).toHaveLength(1); // 치는 동안 저장하지 않는다
  await page.getByRole("button", { name: "다시 점검" }).click();
  await expect(panel).toContainText("저장하지 않은 글을 점검한 결과입니다.");
  await expect(panel.getByTestId("term-issue")).toHaveCount(2);
  await expect(panel).not.toContainText("쓰이지 않습니다");
  expect(puts).toHaveLength(1); // 점검은 저장하지 않는다
  await page.getByRole("button", { name: "저장", exact: true }).click();
  await expect(page.getByText("저장했습니다", { exact: true })).toBeVisible();
  await expect(panel).toContainText("저장한 글의 점검 결과입니다");
  await expect(panel.getByTestId("term-issue")).toHaveCount(2);
  const spec = await downloadAndRead(page);
  expect(spec.texts[0]).toBe(BANNER);
  expect(spec.texts.some((t) => t.startsWith("【청구항 1】"))).toBe(true);

  // 단계 표시로 앞 문서에 돌아간다, 목록에 셋이 남는다
  await page.getByRole("navigation", { name: "특허 문서 단계" }).getByRole("link", { name: "1. 선행기술 조사서" }).click();
  await expect(page.getByRole("list", { name: "선행 특허 표" })).toBeVisible();
  await mainNav(page).getByRole("link", { name: "특허 문서" }).click();
  await expect(page.getByRole("list", { name: "내 특허 문서 목록" }).getByRole("listitem")).toHaveCount(3);

  // 좁은 화면(390px) — 목록·세 문서 모두 넘치지 않는다
  await page.setViewportSize({ width: 390, height: 844 });
  await noOverflow(page);
  const links = page.getByRole("list", { name: "내 특허 문서 목록" }).getByRole("link");
  const hrefs = await links.evaluateAll((els) => els.map((e) => e.getAttribute("href") ?? ""));
  for (const href of hrefs) {
    await page.goto(href);
    await expect(page.getByTestId("review-banner").first()).toBeVisible();
    await noOverflow(page);
  }
  await shot(page, "patents-narrow");
});
