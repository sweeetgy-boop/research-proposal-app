/** 확정하기 전 [원문과 견주기]와 자동으로 만드는 초안 (ADR 0147) — 가짜 AI 는 글에 "거꾸로" 가 있으면 다르다고, "모르는" 이 있으면 답하지 않는다.
 *  호는 기간마다 하나라 다른 정기 보고서 시험이 쓰지 않는 기간(주간 8번째)을 쓴다. RRA_PERIODICAL_SHOTS=<폴더> 이면 화면을 캡처한다. */
import { expect, test, type Page } from "@playwright/test";
import path from "node:path";
import { expectNoRunWord, login as signIn, loginStaff } from "./helpers";
import { api, make, step, stored } from "./helpers-periodicals";
import { expectNoInternalIds } from "./helpers-text";

const SHOTS = process.env.RRA_PERIODICAL_SHOTS ?? "";
const shot = async (page: Page, name: string) => {
  if (SHOTS) await page.screenshot({ path: path.join(SHOTS, `${name}.png`), fullPage: true });
};
async function clean(page: Page) {
  await expectNoRunWord(page);
  await expectNoInternalIds(page);
  expect(await page.locator("main").innerText()).not.toMatch(/\bn\d+\b|lead\.|news\.|different|unknown|converse|undefined|NaN/);
  expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth), "가로 넘침").toBeLessThanOrEqual(0);
}

test("원문과 견주기 — 다른 글과 견주지 못한 글을 하나씩 표시해야 확정할 수 있다", async ({ page }) => {
  test.setTimeout(120_000);
  await signIn(page);
  const id = await make(page, 8, true);
  const now = (await stored(page, id)) as unknown as { version: number; content: { lead: { title: { text: string } }; news: { title: { text: string } }[] } };
  now.content.lead.title.text = "점검 방식이 거꾸로 되었다";
  now.content.news[0]!.title.text = "모르는 지침";
  await api(page, "PUT", `/${id}/content`, { base_version: now.version, content: now.content });
  await page.reload();
  await step(page, /확정하고 발행/);
  const box = page.getByRole("region", { name: "원문과 견주기" });
  const publish = page.getByTestId("step-fix").getByRole("button", { name: "확정하고 발행" });
  await expect(box).toContainText("아직 견주지 않은 글이 2곳 있습니다.");
  await expect(publish).toBeDisabled();
  await box.getByRole("button", { name: "AI로 견주기" }).click();
  await expect(page.getByTestId("job").getByRole("status")).toHaveText("원문과 견주기 — 끝났습니다", { timeout: 60_000 });

  const open = box.getByRole("list", { name: "확인할 글" });
  await expect(open.getByRole("checkbox")).toHaveCount(2);
  await expect(open).toContainText("거꾸로일 수 있습니다");
  await expect(open).toContainText("견주지 못했습니다. 원문을 직접 확인해 주십시오.");
  await expect(open.getByRole("link", { name: /^원문/ }).first()).toHaveAttribute("href", /^https?:/);
  await clean(page);
  await shot(page, "10-원문과-견주기");
  for (const width of [360, 390]) {
    await page.setViewportSize({ width, height: 844 });
    for (const to of [/자료 찾기/, /소식 고르기/, /표지 고르기/, /고치기/, /확정하고 발행/]) {
      await step(page, to);
      await clean(page);
    }
  }
  await shot(page, "11-원문과-견주기-휴대전화");
  await page.setViewportSize({ width: 1280, height: 900 });

  // [고치러 가기]는 그 칸으로
  await open.getByRole("button", { name: "고치러 가기 — 핵심 기사 제목" }).click();
  await expect(page.getByTestId("step-edit")).toBeVisible();
  await expect(page.locator("details[open]", { has: page.locator("summary", { hasText: "핵심 기사 제목" }) })).toBeVisible();
  await step(page, /확정하고 발행/);

  // 표시한 줄만 확인된다
  await expect(box.getByRole("button", { name: "확인함" })).toBeDisabled();
  await open.getByRole("checkbox", { name: /핵심 기사 제목/ }).check();
  await box.getByRole("button", { name: "표시한 1곳 확인함" }).click();
  await expect(open.getByRole("checkbox")).toHaveCount(1);
  await expect(open.getByRole("listitem").first(), "남은 첫 줄에 초점").toBeFocused();
  await expect(publish).toBeDisabled();
  await open.getByRole("checkbox").check();
  await box.getByRole("button", { name: "표시한 1곳 확인함" }).click();
  await expect(box).toContainText("확인한 글 2곳");
  await expect(box.getByRole("heading", { name: "원문과 견주기" })).toBeFocused();
  await expect(publish).toBeEnabled();

  // 확인을 취소하면 다시 막히고, 확인한 글도 고치면 다시 견주어야 한다
  await box.getByText("확인한 글 2곳").click();
  await box.getByRole("button", { name: "확인 취소 — 핵심 기사 제목" }).click();
  await expect(publish).toBeDisabled();
  await open.getByRole("checkbox", { name: /핵심 기사 제목/ }).check();
  await box.getByRole("button", { name: "표시한 1곳 확인함" }).click();
  await expect(publish).toBeEnabled();
  const again = (await stored(page, id)) as unknown as typeof now;
  again.content.lead.title.text = "점검 순서가 거꾸로 되었다";
  await api(page, "PUT", `/${id}/content`, { base_version: again.version, content: again.content });
  await page.reload();
  await step(page, /확정하고 발행/);
  await expect(box).toContainText("아직 견주지 않은 글이 1곳 있습니다.");
  await expect(publish).toBeDisabled();
});

test("자동으로 만드는 초안 — 다음 시각은 관리자에게만 보인다", async ({ page, browser }) => {
  await signIn(page);
  await page.goto("/trends/periodicals");
  const box = page.getByRole("region", { name: "자동으로 만드는 초안" });
  await expect(box).toContainText(/주간\s*다음: \d{4}\. \d+\. \d+\. \(.\) 01:00/);
  await expect(box).toContainText(/월간\s*다음: \d{4}\. \d+\. \d+\. \(.\) 01:00/);
  await clean(page);
  await shot(page, "12-자동으로-만드는-초안");
  const reader = await (await browser.newContext({ locale: "ko-KR" })).newPage();
  await loginStaff(reader);
  await reader.goto("/trends/periodicals");
  await expect(reader.getByRole("heading", { level: 1 })).toBeVisible();
  await reader.waitForLoadState("networkidle");
  await expect(reader.getByText(/자동으로 만드는 초안|초안 알림 받기/)).toHaveCount(0);
  await reader.context().close();
});
