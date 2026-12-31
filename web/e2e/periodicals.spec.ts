/** 주간·월간 정기 보고서 (ADR 0147) — 가짜 자료·가짜 AI, 스위치를 켠 설정 사본의 서버(`editor-server.mjs`).
 *  - 주간 한 벌: 기간 → 자료(직접 넣기·연결 안 된 자료원) → 고르기 → 글 → 표지 → 고치기 → 확정 → 다시 고치기
 *  - 월간 한 벌: 빠진 주 → 핵심·심층 → 글 → 확정
 *  - 분야마다 한 쪽: 옛 모양 초안을 바꾸고 고치고 의미를 하나씩 확인하고 되돌리기(휴대전화 폭)
 *  - 만들고 고치고 확정하는 것은 모두 관리자 토큰으로 한다. 직원과 공용 계정은 확정본만 읽고 내려받는다(휴대전화)
 *  호는 기간마다 하나라 시험마다 다른 기간을 쓴다. RRA_PERIODICAL_SHOTS=<폴더> 이면 화면을 캡처한다. */
import { expect, test, type Browser, type Locator, type Page } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";
import { expectNoRunWord, login as signIn, loginGuest, loginStaff } from "./helpers";
import { api, stored } from "./helpers-periodicals";
import { expectNoInternalIds } from "./helpers-text";

const SHOTS = process.env.RRA_PERIODICAL_SHOTS ?? "";
const DONE = { timeout: 60_000 };

async function shot(page: Page, name: string, fullPage = true) {
  if (!SHOTS) return;
  fs.mkdirSync(SHOTS, { recursive: true });
  if (fullPage) await page.evaluate(() => window.scrollTo(0, 0));
  await page.screenshot({ path: path.join(SHOTS, `${name}.png`), fullPage });
}
/** 내부 이름·모델 이름이 없고 가로로 넘치지 않는다 */
async function clean(page: Page) {
  await expectNoRunWord(page);
  await expectNoInternalIds(page);
  expect(await page.locator("main").innerText()).not.toMatch(/gemini|carbon|banana|나노 바나나|\bn\d+\b|lead\.|highlights\.|undefined|NaN/i);
  expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth), "가로 넘침").toBeLessThanOrEqual(0);
}
const job = (page: Page) => page.getByTestId("job").getByRole("status");
const finished = (page: Page, name: string) => expect(job(page)).toHaveText(`${name} — 끝났습니다`, DONE);
const step = (page: Page, name: RegExp) => page.getByRole("navigation", { name: "만드는 단계" }).getByRole("button", { name }).click();
/** 글 칸을 연다 — 다시 부르면 닫히지 않게 */
async function openSlot(page: Page, name: string) {
  const box = page.locator("details", { has: page.locator("summary", { hasText: name }) }).first();
  if ((await box.getAttribute("open")) === null) await box.locator("summary").click();
  return box;
}

/** 새 호를 연다. `nth` 는 새것부터 몇 번째 기간인가 */
async function begin(page: Page, kind: string, nth: number): Promise<string> {
  await page.goto("/trends");
  await page.getByRole("navigation", { name: "연구동향보고서의 종류" }).getByRole("link", { name: "주간·월간" }).click();
  await expect(page.getByRole("heading", { name: "새 호 만들기" })).toBeVisible();
  await page.getByLabel("종류", { exact: true }).selectOption({ label: kind });
  const period = page.getByLabel("기간", { exact: true });
  await expect(period.locator("option").first()).toHaveAttribute("value", kind === "주간" ? /^weekly/ : /^monthly/);
  await period.selectOption({ index: nth });
  await page.getByRole("button", { name: /이 기간으로 시작|있는 호 열기/ }).click();
  await expect(page).toHaveURL(/\/trends\/periodicals\/(weekly|monthly)-\d+$/);
  return page.url().split("/").pop()!;
}

/** 고르면 바로 저장하는 칸 — 표시는 저장을 보낸 뒤에 바뀐다 */
async function choose(radio: Locator) {
  await radio.click();
  await expect(radio).toBeChecked();
}

/** 표지 — 주제를 받아 고르고 그림을 그려 고른다 */
async function cover(page: Page, draw: boolean) {
  await step(page, /표지 고르기/);
  await page.getByRole("button", { name: "AI에게 주제 후보 받기" }).click();
  await finished(page, "표지 주제 찾기");
  const topics = page.getByRole("group", { name: "표지 주제 고르기" }).getByRole("radio");
  await expect(topics).not.toHaveCount(0);
  await choose(topics.first());
  await expect(page.getByTestId("step-cover").getByLabel("제목", { exact: true })).not.toHaveValue("");
  const pictures = page.getByRole("group", { name: "표지 그림 고르기" });
  if (draw) {
    await expect(page.getByTestId("step-cover")).toContainText("한 번에 2장, 약 $0.10");
    await page.getByRole("button", { name: "AI로 그림 그리기" }).click();
    await finished(page, "표지 그림 그리기");
    await expect(page.getByTestId("picture-cost")).toContainText("지금까지 2장 그림 · 최대 6장 · 남은 4장 · 그림 비용 $0.10");
    await expect(pictures.getByRole("radio")).toHaveCount(3);
    await choose(pictures.getByRole("radio").first());
  } else {
    await choose(pictures.getByRole("radio", { name: /기본 표지/ }));
  }
  await expect(page.getByTestId("strip")).toBeVisible();
}

async function confirmAll(page: Page, name: string) {
  const box = await openSlot(page, name);
  await choose(box.getByLabel("읽고 확인했습니다"));
}

async function publish(page: Page) {
  await step(page, /확정하고 발행/);
  await page.getByRole("button", { name: "AI로 견주기" }).click();
  await finished(page, "원문과 견주기");
  await expect(page.getByText("모두 견주었습니다. 더 확인할 글이 없습니다.")).toBeVisible();
  await page.getByRole("button", { name: "넘친 칸까지 점검하기" }).click();
  await expect(page.getByText("점검했습니다. 막는 것이 없습니다.")).toBeVisible(DONE);
  await page.getByTestId("step-fix").getByRole("button", { name: "확정하고 발행" }).click();
  await page.getByRole("alertdialog").getByRole("button", { name: "확정하고 발행" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toContainText(/제\d+호/, DONE);
}

/** 화면을 거치지 않고 확정한 주간호 하나 */
async function published(browser: Browser, nth: number): Promise<string> {
  const page = await (await browser.newContext({ locale: "ko-KR" })).newPage();
  await signIn(page);
  const id = await begin(page, "주간", nth);
  await page.getByTestId("step-find").getByRole("button", { name: "자료 찾기", exact: true }).click();
  await finished(page, "자료 찾기");
  await step(page, /소식 고르기/);
  await page.getByRole("button", { name: "글과 도해 초안 쓰기" }).click();
  await finished(page, "글과 도해 초안 쓰기");
  await cover(page, false);
  await step(page, /고치기/);
  await confirmAll(page, "우리 연구원에 주는 의미");
  await publish(page);
  await page.context().close();
  return id;
}

test("주간 한 벌 — 자료 찾기부터 확정과 다시 고치기까지", async ({ page }) => {
  test.setTimeout(180_000);
  await signIn(page);
  await begin(page, "주간", 1);

  // 자료 — 연결하지 못한 자료원은 "없음"과 다르게 말한다
  await page.getByTestId("step-find").getByRole("button", { name: "자료 찾기", exact: true }).click();
  await finished(page, "자료 찾기");
  await expect(page.getByText("연결하지 못한 자료원이 있습니다. 자료가 없는 것이 아닙니다.")).toBeVisible();
  const entry = page.getByRole("form", { name: "자료 직접 넣기" });
  await entry.getByLabel("제목").fill("지어낸 신문 기사 하나");
  await entry.getByLabel("링크").fill("https://example.org/paper/1");
  await entry.getByLabel("매체").fill("가상 신문");
  await entry.getByLabel("발행일").fill("2020-01-01");
  await entry.getByLabel("참고할 본문").fill("지어낸 노선이 역 3곳을 고쳤다. 다른 말은 없었다.");
  // 넣다 만 채 떠나면 묻는다
  await page.getByRole("link", { name: "주간·월간 목록" }).click();
  await page.getByRole("button", { name: "머물기" }).click();
  await entry.getByRole("button", { name: "자료 넣기" }).click();
  await expect(entry.getByText("자료를 넣었습니다.")).toBeVisible(DONE);
  await expect(entry.getByText("조사 기간 밖의 자료입니다. 마지막 쪽에 밝힙니다.")).toBeVisible();
  // 자료는 닫힌 칸 하나에 — 제목·매체·날짜·원문·요약과 [빼기]만
  const used = page.locator("details", { has: page.locator("summary", { hasText: /^만드는 데 쓴 자료 \d+건$/ }) });
  const entered = used.getByRole("listitem").filter({ hasText: "지어낸 신문 기사" });
  await expect(used).not.toHaveAttribute("open");
  await used.locator("summary").click();
  await expect(entered).toContainText("지어낸 신문 기사 하나");
  // 같은 주소를 다시 넣으면 바꿀지 묻는다
  await entry.getByLabel("제목").fill("지어낸 신문 기사 고침");
  await entry.getByLabel("링크").fill("https://example.org/paper/1");
  await entry.getByLabel("매체").fill("가상 신문");
  await entry.getByLabel("발행일").fill("2020-01-01");
  await entry.getByLabel("참고할 본문").fill("지어낸 노선이 역 3곳을 고쳤다. 다른 말은 없었다.");
  await entry.getByRole("button", { name: "자료 넣기" }).click();
  await entry.getByRole("alertdialog", { name: "같은 기사 확인" }).getByRole("button", { name: "새로 넣은 것으로 바꾸기" }).click();
  await expect(entry.getByText("새로 넣은 것으로 바꿨습니다.")).toBeVisible(DONE);
  await expect(entered).toHaveCount(1);
  await expect(entered).toContainText("지어낸 신문 기사 고침");
  await clean(page);
  await shot(page, "02-자료-찾기");

  // 고르기 — 까닭이 단추 옆에 있고, 쓰기가 고른 것을 먼저 저장한다
  await step(page, /소식 고르기/);
  await page.getByRole("checkbox", { name: "싣기 — 지어낸 신문 기사 고침" }).check();
  await page.getByRole("listitem").filter({ hasText: "가상 노선의 야간 점검 방식 개편" }).getByLabel("핵심 기사로").check();
  await expect(page.getByText(/건 고름 · 저장 전/)).toBeVisible();
  await clean(page);
  await shot(page, "03-소식-고르기");
  await page.getByRole("button", { name: "글과 도해 초안 쓰기" }).click();
  await finished(page, "글과 도해 초안 쓰기");

  await cover(page, true);
  const strip = page.getByLabel("위아래");
  await strip.focus();
  await strip.press("ArrowUp");
  await expect(page.getByLabel("그림 1")).toBeEnabled();
  await clean(page);
  await shot(page, "04-표지");

  // 고치기 — 출처에 없는 수는 거절되고 쓰던 글은 남는다
  await step(page, /고치기/);
  const body = await openSlot(page, "핵심 기사 글");
  const text = body.getByLabel("글", { exact: true });
  const first = await text.inputValue();
  await text.fill(`${first} 길이는 777km다.`);
  await page.getByRole("button", { name: "저장", exact: true }).click();
  await expect(page.getByRole("list", { name: "저장하지 못한 까닭" })).toContainText("777");
  await expect(text).toHaveValue(`${first} 길이는 777km다.`);
  await text.fill(`${first} 담당자가 고친 문장이다.`);
  await page.getByRole("button", { name: "저장", exact: true }).click();
  await expect(page.getByText("모두 저장됨")).toBeVisible();
  const pages = page.frameLocator('iframe[title$="쪽 보기"]');
  await expect(pages.locator("body")).toContainText("담당자가 고친 문장이다.");
  await expect(page.locator("iframe")).toHaveAttribute("sandbox", "allow-popups allow-popups-to-escape-sandbox");
  await clean(page);
  await shot(page, "05-고치기", false);

  // 출처의 제목 — 말을 빼는 것만 된다. 바로 저장하고 쪽에 찍힌다
  await page.locator("summary", { hasText: "출처의 제목" }).click();
  const source = page.getByRole("list", { name: "출처의 제목" }).getByRole("listitem").first();
  const wasTitle = await source.getByRole("textbox").inputValue();
  await source.getByRole("textbox").fill(`${wasTitle} 고침`);
  await source.getByRole("button", { name: /^제목 고치기/ }).click();
  await expect(source).toContainText("원래 제목에서 말을 빼는 것만 할 수 있습니다.");
  const shorter = wasTitle.replace(/ \S+$/, ""); // 끝 낱말을 뺀다 — 어느 소식이 먼저 오든
  expect(shorter).not.toBe(wasTitle);
  await source.getByRole("textbox").fill(shorter);
  await source.getByRole("button", { name: /^제목 고치기/ }).click();
  await expect(source).toContainText(`빼기 전: ${wasTitle}`);
  await expect(pages.locator("body")).toContainText(shorter);

  // 확인하지 않은 AI 제안이 확정을 막고, [고치러 가기]가 그 칸을 연다
  await step(page, /확정하고 발행/);
  await expect(page.getByTestId("step-fix").getByRole("button", { name: "확정하고 발행" })).toBeDisabled();
  await page.getByRole("button", { name: "고치러 가기 — 우리 연구원에 주는 의미" }).click();
  await expect(page.getByLabel("읽고 확인했습니다")).toBeVisible();
  await confirmAll(page, "우리 연구원에 주는 의미");
  await publish(page);
  await clean(page);
  const [pdf] = await Promise.all([page.waitForEvent("download"), page.getByRole("button", { name: "PDF 내려받기" }).click()]);
  expect(pdf.suggestedFilename()).toMatch(/\.pdf$/);

  // 다시 고치는 동안 확정본은 그대로 있다. 사람이 고친 글은 한 번 더 묻고 지운다
  await page.getByRole("button", { name: "다시 고치기" }).click();
  await page.getByRole("alertdialog").getByRole("button", { name: "다시 고치기" }).click();
  await expect(page.getByText("다른 사람에게는 1판이 보입니다.")).toBeVisible();
  await step(page, /소식 고르기/);
  await page.getByRole("button", { name: "글과 도해 다시 쓰기" }).click();
  const ask = page.getByRole("alertdialog", { name: "다시 쓰기 확인" });
  await expect(ask).toContainText("고친 줄은 남습니다.");
  await ask.getByRole("button", { name: "그대로 두기" }).click();
  await page.getByRole("link", { name: "발행한 판 보기" }).click();
  await expect(page.getByRole("button", { name: "한글 파일 내려받기" })).toBeVisible();
});

test("월간 한 벌 — 빠진 주를 정하고 핵심과 심층 주제를 골라 확정한다", async ({ page }) => {
  test.setTimeout(180_000);
  await signIn(page);
  await begin(page, "월간", 1);
  const collect = page.getByTestId("step-find").getByRole("button", { name: "주간호 모으기" });
  await expect(collect).toBeDisabled();
  await expect(page.getByText("빠진 주를 먼저 정해 주십시오.")).toBeVisible();
  const weeks = page.getByRole("list", { name: "이 달의 주" }).getByRole("listitem");
  const n = await weeks.count();
  expect(n).toBeGreaterThanOrEqual(4);
  for (let i = 0; i < n; i++) {
    const radio = weeks.nth(i).getByRole("radio", { name: i === 0 ? "빼고 진행" : "자료를 새로 찾기" });
    if (!(await radio.count())) continue; // 다른 시험이 확정한 주
    await choose(radio);
    await page.waitForLoadState("networkidle");
  }
  await collect.click();
  await finished(page, "자료 찾기");
  await clean(page);
  await shot(page, "07-월간-모으기");

  await step(page, /핵심과 심층 주제 고르기/);
  await page.getByRole("button", { name: "AI에게 후보 받기" }).click();
  await finished(page, "핵심과 심층 주제 고르기");
  const picks = page.getByRole("group", { name: /이달의 핵심/ }).getByRole("checkbox");
  await expect(picks).not.toHaveCount(0); // 일이 끝난 뒤 호를 새로 읽는다
  // 앱이 크기 순으로 다섯을 미리 고른다. 하나를 빼야 다른 것을 고를 수 있다
  const on = await Promise.all((await picks.all()).map((x) => x.isChecked()));
  expect(on.filter(Boolean)).toHaveLength(5);
  const first = picks.nth(on.indexOf(true));
  const spare = picks.nth(on.indexOf(false));
  await expect(spare).toBeDisabled();
  await first.uncheck();
  await spare.check();
  await expect(first).toBeDisabled();
  await page.getByRole("group", { name: "심층 주제 하나" }).getByRole("radio").first().check();
  await clean(page);
  await shot(page, "08-월간-핵심-고르기");
  await page.getByRole("button", { name: "글과 도해 초안 쓰기" }).click();
  await finished(page, "글과 도해 초안 쓰기");

  await cover(page, false);
  await step(page, /고치기/);
  await confirmAll(page, "과제 제안 1");
  await confirmAll(page, "시사점");
  await clean(page);
  await shot(page, "09-월간-고치기", false);
  await publish(page);
  await page.getByRole("link", { name: "주간·월간 목록" }).click();
  await expect(page.getByRole("list", { name: "지난 호 목록" })).toContainText("월간");
  await clean(page);
  await shot(page, "01-목록");
});

test("분야마다 한 쪽 — 초안을 바꾸고, 고치고, 의미를 하나씩 확인하고, 되돌린다", async ({ page }) => {
  test.setTimeout(180_000);
  await page.setViewportSize({ width: 390, height: 844 });
  await signIn(page);
  await begin(page, "주간", 10);
  await page.getByTestId("step-find").getByRole("button", { name: "자료 찾기", exact: true }).click();
  await finished(page, "자료 찾기");
  const card = page.getByRole("region", { name: "쪽의 모양" });
  await expect(card.getByRole("button", { name: "분야별 쪽으로 바꾸기" })).toBeDisabled();
  await step(page, /소식 고르기/);
  await page.getByRole("button", { name: "글과 도해 초안 쓰기" }).click();
  await finished(page, "글과 도해 초안 쓰기");

  // 저절로 바뀌지 않는다. 묻고 바꾼다
  await step(page, /고치기/);
  await expect(page.getByRole("region", { name: "분야별 소식" })).toBeVisible();
  await card.getByRole("button", { name: "분야별 쪽으로 바꾸기" }).click();
  await card.getByRole("alertdialog").getByRole("button", { name: "분야별 쪽으로 바꾸기" }).click();
  const fields = page.getByRole("region", { name: "분야별 쪽" });
  await expect(fields.locator("details[data-testid^=field-]")).toHaveCount(6);
  await expect(page.getByRole("region", { name: "분야별 소식" })).toHaveCount(0);

  // 소식이 있는 분야 하나를 고친다
  const field = fields.locator("details[data-testid^=field-]").filter({ hasNotText: "실린 소식 없음" }).first();
  await field.locator("> summary").click();
  const inside = async (name: string) => {
    const box = field.locator("details", { has: page.locator("summary", { hasText: name }) });
    await box.locator("summary").click();
    return box;
  };
  await clean(page);
  await shot(page, "10-분야-쪽");
  const summary = await inside("한 문장 요약");
  await summary.getByLabel("요약", { exact: true }).fill("이 분야의 소식을 담당자가 한 문장으로 적었다.");
  await summary.getByLabel("요약 출처 더하기").selectOption({ index: 1 });
  const meaning = await inside("우리 연구원에 주는 의미");
  await meaning.getByRole("button", { name: "의미 적기" }).click();
  await meaning.getByLabel("글", { exact: true }).fill("우리 시험선에서 견주어 볼 만하다.");
  await meaning.getByLabel("글 출처 더하기").selectOption({ index: 1 });
  await page.getByRole("button", { name: "저장", exact: true }).click();
  await expect(page.getByText("모두 저장됨")).toBeVisible();

  // 핵심 기사의 의미와 분야의 의미를 차례로
  await step(page, /확정하고 발행/);
  const check = page.getByRole("region", { name: "의미와 제안 확인" });
  await expect(check).toContainText("2개 가운데 0개를 확인했습니다.");
  await choose(check.getByLabel("읽고 확인했습니다"));
  await expect(check).toContainText("2개 가운데 1개를 확인했습니다.");
  await check.getByRole("button", { name: "다음" }).click();
  await expect(check).toContainText("우리 시험선에서 견주어 볼 만하다.");
  await clean(page);
  await shot(page, "11-의미-차례로-확인");
  await choose(check.getByLabel("읽고 확인했습니다"));
  await expect(check).toContainText("2개 가운데 2개를 확인했습니다.");

  // 되돌리면 옛 글이, 다시 바꾸면 고친 글이 나온다
  await card.getByRole("button", { name: "예전 모양으로 되돌리기" }).click();
  await card.getByRole("alertdialog").getByRole("button", { name: "예전 모양으로 되돌리기" }).click();
  await step(page, /고치기/);
  await expect(page.getByRole("region", { name: "분야별 소식" })).toBeVisible();
  await card.getByRole("button", { name: "분야별 쪽으로 바꾸기" }).click();
  await card.getByRole("alertdialog").getByRole("button", { name: "분야별 쪽으로 바꾸기" }).click();
  await field.locator("> summary").click();
  await expect((await inside("한 문장 요약")).getByLabel("요약", { exact: true })).toHaveValue("이 분야의 소식을 담당자가 한 문장으로 적었다.");
  await clean(page);
});

test("휴대전화 — 직원과 공용 계정은 확정본만 읽고 내려받는다. 초안도 만드는 단추도 없다", async ({ browser, page }) => {
  test.setTimeout(240_000);
  const id = await published(browser, 9);
  const maker = await (await browser.newContext({ locale: "ko-KR" })).newPage();
  await signIn(maker);
  const draft = await begin(maker, "주간", 11);
  const url = `/trends/periodicals/${id}`;
  for (const [who, login] of [["직원", loginStaff], ["공용", loginGuest]] as const) {
    const reader = who === "직원" ? page : await (await browser.newContext({ locale: "ko-KR" })).newPage();
    await reader.setViewportSize({ width: 390, height: 844 });
    await login(reader);
    await reader.goto("/trends/periodicals");
    await expect(reader.locator(`a[href="${url}"]`)).toBeVisible();
    await expect(reader.locator(`a[href="/trends/periodicals/${draft}"]`)).toHaveCount(0);
    await expect(reader.getByRole("heading", { name: "새 호 만들기" })).toHaveCount(0);
    await expect(reader.getByRole("region", { name: "자동으로 만드는 초안" })).toHaveCount(0);
    await clean(reader);
    await shot(reader, `06-휴대전화-목록-${who}`);
    await reader.locator(`a[href="${url}"]`).click();
    await expect(reader.frameLocator("iframe").locator("body")).toContainText("가상 노선");
    await expect(reader.locator("main").getByRole("button", { name: /고치기|빼기|넣기|쓰기|확정/ })).toHaveCount(0);
    await expect(reader.locator("main")).not.toContainText(/만드는 데 쓴 자료|쓸 수 있는 수/);
    await clean(reader);
    await shot(reader, `06-휴대전화-읽기-${who}`, false);
    for (const [button, ending] of [["PDF 내려받기", /\.pdf$/], ["한글 파일 내려받기", /\.hwpx$/]] as const) {
      const [file] = await Promise.all([reader.waitForEvent("download"), reader.getByRole("button", { name: button }).click()]);
      expect(file.suggestedFilename()).toMatch(ending);
    }
    // 주소를 직접 넣어도 초안은 없다
    await reader.goto(`/trends/periodicals/${draft}`);
    await expect(reader.locator("main").getByRole("alert")).toBeVisible();
    await expect(reader.locator("iframe")).toHaveCount(0);
  }

  // 관리자가 다시 고치는 동안에도 직원에게는 전의 확정본이 그대로 보인다
  const before = await stored(page, id);
  const { version } = await stored(maker, id);
  await api(maker, "POST", `/${id}/reopen`, { base_version: version });
  expect(await stored(page, id)).toEqual(before);
  await page.goto(url);
  await expect(page.frameLocator("iframe").locator("body")).toContainText("가상 노선");
  await maker.context().close();
});
