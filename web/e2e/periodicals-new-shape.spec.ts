/** 저장소의 지금 설정이 정하는 새 호의 모양(ADR 0150·0152) — 분야 쪽을 AI 가 쓰고, 연구 칸과 시사점의 후보를 담당자가 고른다.
 *  가짜 자료·가짜 AI, 모양 스위치에 손대지 않은 서버(`editor-server.mjs … new-shape`). 처음부터 확정까지 화면으로 만든다. */
import { expect, test, type Page } from "@playwright/test";
import { expectNoRunWord, login as signIn } from "./helpers";
import { api, stored } from "./helpers-periodicals";
import { expectNoInternalIds } from "./helpers-text";

async function clean(page: Page) {
  await expectNoRunWord(page);
  await expectNoInternalIds(page);
  expect(await page.locator("main").innerText()).not.toMatch(/\bn\d+\b|lead\.|field_pages|implied\.|research\d|undefined|NaN/);
  expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth), "가로 넘침").toBeLessThanOrEqual(0);
}
const finished = (page: Page, name: string) => expect(page.getByTestId("job").getByRole("status")).toHaveText(`${name} — 끝났습니다`, { timeout: 60_000 });
const step = (page: Page, name: RegExp) => page.getByRole("navigation", { name: "만드는 단계" }).getByRole("button", { name }).click();
const press = (page: Page, name: string) => page.getByRole("button", { name, exact: true }).click();

async function begin(page: Page, kind: "weekly" | "monthly"): Promise<string> {
  await signIn(page);
  const { periods } = await api<{ periods: { start: string }[] }>(page, "GET", `/periods?kind=${kind}`);
  const { id } = await api(page, "POST", "", { kind, day: periods[1]!.start });
  await page.goto(`/trends/periodicals/${id}`);
  return id;
}

async function cover(page: Page) {
  await step(page, /표지 고르기/);
  await press(page, "AI에게 주제 후보 받기");
  await finished(page, "표지 주제 찾기");
  for (const radio of [page.getByRole("group", { name: "표지 주제 고르기" }).getByRole("radio").first(), page.getByRole("radio", { name: /기본 표지/ })]) {
    await radio.click();
    await expect(radio).toBeChecked();
  }
}

/** 쪽마다 실을 수 있는 후보 둘을 고르고 글을 쓴다 */
async function studies(page: Page) {
  await step(page, /고치기/);
  await press(page, "연구 후보 찾기");
  await finished(page, "연구 후보 찾기");
  const seats = page.locator("details[data-testid^=seat-]");
  const n = await seats.count();
  expect(n).toBeGreaterThan(0);
  let picked = 0;
  for (let i = 0; i < n; i++) {
    const seat = seats.nth(i);
    if ((await seat.getAttribute("open")) === null) await seat.locator("> summary").click();
    const boxes = await seat.getByRole("checkbox").all();
    const usable = [];
    for (const box of boxes) if (await box.isEnabled()) usable.push(box);
    if (usable.length < 2) continue;
    if (!picked) await expect(seat).toContainText("같은 기술인 까닭");
    for (const box of usable.slice(0, 2)) await box.check();
    await seat.getByRole("button", { name: "고르기 저장" }).click();
    await expect(seat.locator("> summary")).toContainText("2건 고름");
    picked++;
  }
  expect(picked, "연구를 고른 쪽").toBeGreaterThan(0);
  await clean(page);
  await press(page, "고른 연구의 글 쓰기");
  await finished(page, "고른 연구의 글 쓰기");
}

async function publish(page: Page) {
  await step(page, /확정하고 발행/);
  await press(page, "AI로 견주기");
  await finished(page, "원문과 견주기");
  await press(page, "넘친 칸까지 점검하기");
  await expect(page.getByText("점검했습니다. 막는 것이 없습니다.")).toBeVisible({ timeout: 60_000 });
  await clean(page);
  await page.getByTestId("step-fix").getByRole("button", { name: "확정하고 발행" }).click();
  await page.getByRole("alertdialog").getByRole("button", { name: "확정하고 발행" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toContainText(/제\d+호/, { timeout: 60_000 });
  await clean(page);
}

test("새 모양의 주간 한 벌 — 분야 쪽을 AI 가 쓰고 연구를 골라 확정한다", async ({ page }) => {
  test.setTimeout(180_000);
  const id = await begin(page, "weekly");
  await page.getByTestId("step-find").getByRole("button", { name: "자료 찾기", exact: true }).click();
  await finished(page, "자료 찾기");
  await step(page, /소식 고르기/);
  await press(page, "글과 도해 초안 쓰기");
  await finished(page, "글과 도해 초안 쓰기");
  await cover(page);
  await studies(page);
  await expect(page.getByRole("region", { name: "분야별 쪽" }).locator("details[data-testid^=field-]")).toHaveCount(6);
  await publish(page);
  expect((await stored(page, id)).status).toBe("fixed");
  const [pdf] = await Promise.all([page.waitForEvent("download"), press(page, "PDF 내려받기")]);
  expect(pdf.suggestedFilename()).toMatch(/\.pdf$/);
});

test("새 모양의 월간 한 벌 — 시사점은 고른 뒤 하나씩 확인해야 확정된다", async ({ page }) => {
  test.setTimeout(240_000);
  const id = await begin(page, "monthly");
  const weeks = page.getByRole("list", { name: "이 달의 주" }).getByRole("listitem");
  await expect(weeks).not.toHaveCount(0);
  for (let i = 0; i < (await weeks.count()); i++) {
    const radio = weeks.nth(i).getByRole("radio", { name: "자료를 새로 찾기" });
    if (!(await radio.count())) continue; // 앞 시험이 확정한 주
    await radio.click();
    await expect(radio).toBeChecked();
    await page.waitForLoadState("networkidle");
  }
  await page.getByTestId("step-find").getByRole("button", { name: "주간호 모으기" }).click();
  await finished(page, "자료 찾기");
  await step(page, /핵심과 심층 주제 고르기/);
  await press(page, "AI에게 후보 받기");
  await finished(page, "핵심과 심층 주제 고르기");
  await page.getByRole("group", { name: "심층 주제 하나" }).getByRole("radio").first().check();
  await press(page, "글과 도해 초안 쓰기");
  await finished(page, "글과 도해 초안 쓰기");
  await cover(page);
  await studies(page);

  await press(page, "시사점 후보 찾기");
  await finished(page, "시사점 후보 찾기");
  const found = page.getByRole("list", { name: "시사점 후보" }).getByRole("checkbox");
  await expect(found).not.toHaveCount(0);
  const n = Math.min(3, await found.count());
  for (let i = 0; i < n; i++) await found.nth(i).check();
  await press(page, "고른 시사점 넣기");

  // 확인하지 않은 시사점이 확정을 막는다
  await step(page, /확정하고 발행/);
  await expect(page.getByTestId("step-fix").getByRole("button", { name: "확정하고 발행" })).toBeDisabled();
  const check = page.getByRole("region", { name: "의미와 제안 확인" });
  for (let i = 0; i < n; i++) {
    await expect(check).toContainText(`${n}개 가운데 ${i}개를 확인했습니다.`);
    if (i) await check.getByRole("button", { name: "다음" }).click();
    await check.getByLabel("읽고 확인했습니다").click();
  }
  await expect(check).toContainText(`${n}개 가운데 ${n}개를 확인했습니다.`);
  await publish(page);
  expect((await stored(page, id)).status).toBe("fixed");
});
