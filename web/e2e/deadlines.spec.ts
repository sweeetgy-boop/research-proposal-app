/** 기한 관리 (ADR 0096) — 과제 폴더에서 착수일·완료예정일을 한 자씩 쳐 넣으면 규정 기한 표와 근거 조항이 보이고,
 *  6개월 과제의 중간보고회는 "생략 가능". 내 과제 전체 기한 화면과 계산 방법, 좁은 화면(390px).
 *  날짜는 멀리 떨어진 지어낸 날짜(2030년)라 오늘과 무관하게 같은 기한이 나온다(남은 날 수만 날마다 다르다).
 *  RRA_DEADLINE_SHOTS=<폴더> 이면 화면을 캡처한다(docs/history/screens). */
import { expect, test, type Page } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";
import { expectNoRunWord, loginStaff } from "./helpers";
import { expectNoInternalIds } from "./helpers-text";

const SHOTS = process.env.RRA_DEADLINE_SHOTS ?? "";

async function shot(page: Page, name: string) {
  if (!SHOTS) return;
  fs.mkdirSync(SHOTS, { recursive: true });
  await page.screenshot({ path: path.join(SHOTS, `${name}.png`), fullPage: true });
}

async function noOverflow(page: Page) {
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  expect(overflow, "가로 넘침").toBeLessThanOrEqual(0);
}

type DateOrder = "ymd" | "mdy" | "dmy";

/** 이 브라우저의 날짜 칸이 연·월·일을 어떤 순서로 받는지 — 시험용 칸에 실제로 쳐 보고 안다 */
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
  const field = page.getByLabel(label, { exact: true });
  await field.blur(); // 칸 안에 남아 있으면 커서가 마지막 자리(일)에 있다 — 벗어났다 다시 들어와 첫 자리부터 친다
  await field.focus();
  await page.keyboard.type(digits, { delay: 40 });
}

async function newProject(page: Page, title: string) {
  await page.goto("/projects");
  await page.getByRole("button", { name: "새 과제" }).click();
  const form = page.getByRole("form", { name: "새 과제 만들기" });
  await form.getByLabel("과제 제목").pressSequentially(title, { delay: 5 });
  await form.getByRole("button", { name: "과제 만들기" }).click();
  await expect(page.getByRole("heading", { level: 1, name: title })).toBeVisible();
}

function panelTable(page: Page) {
  return page.getByRole("table", { name: "규정 기한과 근거 조항 표" });
}

function rowOf(page: Page, name: string) {
  return panelTable(page).getByRole("row").filter({ has: page.getByRole("rowheader", { name, exact: true }) });
}

test.afterEach(async ({ page }) => {
  await page.unrouteAll({ behavior: "ignoreErrors" });
});

test("착수일·완료예정일을 한 자씩 치면 규정 기한 표와 근거 조항이 보인다 — 6개월 과제의 중간보고회는 생략 가능", async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  await loginStaff(page);
  const title = "지어낸 기한 시험 과제 가";
  await newProject(page, title);

  // 날짜가 없으면 표 대신 안내
  await expect(page.getByTestId("deadline-hint")).toHaveText("착수일·완료예정일을 넣으면 기한을 계산합니다.");
  await expect(panelTable(page)).toHaveCount(0);

  const order = await dateOrder(page);
  await typeDate(page, "착수일", "2030-03-01", order);
  await page.getByLabel("착수일", { exact: true }).blur(); // 칸을 벗어날 때 저장한다
  // 착수일만 — 착수보고회만 셈하고 완료예정일을 넣으라고 안내
  await expect(rowOf(page, "착수보고회")).toContainText("2030. 3. 31.");
  await expect(page.getByTestId("deadline-hint")).toContainText("완료예정일을 넣으면");

  // 꼭 6개월(2030-03-01 ~ 2030-08-31) 과제
  await typeDate(page, "완료예정일", "2030-08-31", order);
  await page.keyboard.press("Enter");
  await expect(rowOf(page, "최종보고회")).toContainText("2030. 8. 16.");
  await expect(page.getByTestId("deadline-hint")).toHaveCount(0);
  const expected: [string, string, string][] = [
    ["착수보고회", "2030. 3. 31.", "세칙 제27조①"],
    ["분기 진도보고 (2030년 1분기)", "2030. 4. 5.", "수행기준 제20조①"],
    ["중간보고회", "2030. 6. 30.", "세칙 제29조①"],
    ["분기 진도보고 (2030년 2분기)", "2030. 7. 5.", "수행기준 제20조①"],
    ["최종보고회", "2030. 8. 16.", "세칙 제30조①"],
    ["연구완료보고서 제출", "2030. 8. 26.", "세칙 제31조①"],
  ];
  await expect(panelTable(page).getByRole("row")).toHaveCount(expected.length + 1); // 머리 줄
  for (const [name, day, basis] of expected) {
    const row = rowOf(page, name);
    await expect(row).toContainText(day);
    await expect(row).toContainText(basis);
    await expect(row).toContainText(/D-\d+/); // 남은 날(서버 값)
  }
  await expect(rowOf(page, "중간보고회")).toContainText("생략 가능");
  await expect(rowOf(page, "중간보고회")).toContainText("앱의 해석");
  await expect(rowOf(page, "중간보고회")).toContainText("50% 경과 시점 2030. 5. 31."); // 다른 날짜와 같은 꼴
  await expect(rowOf(page, "착수보고회")).not.toContainText("생략 가능");
  await expect(page.getByRole("list", { name: "기한 계산 안내" })).toContainText("주말·공휴일 보정 없음");
  // 과제 폴더 위쪽의 기한 목록에도 합쳐진다(다음 기한 = 착수보고회)
  const folderList = page.getByRole("list", { name: "기한 목록" });
  await expect(folderList.locator("[data-next]")).toContainText("착수보고회");
  await expect(folderList).toContainText("중간보고회 (생략 가능)");
  await expect(folderList).toContainText("완료예정일");
  await expectNoRunWord(page);
  await expectNoInternalIds(page);
  await shot(page, "deadlines-panel");

  // 6개월 + 1일이면 생략 가능이 아니다
  await typeDate(page, "완료예정일", "2030-09-01", order);
  await page.getByLabel("완료예정일", { exact: true }).blur();
  await expect(rowOf(page, "최종보고회")).toContainText("2030. 8. 17.");
  await expect(rowOf(page, "중간보고회")).not.toContainText("생략 가능");

  // 내 과제 전체 기한 → 계산 방법
  await page.getByRole("link", { name: "내 과제 전체 기한 보기" }).click();
  await expect(page).toHaveURL(/\/deadlines$/);
  await expect(page.getByRole("heading", { level: 1, name: "내 과제 기한" })).toBeVisible();
  const board = page.getByRole("table", { name: "다가오는 기한 표" });
  const mine = board.getByRole("row").filter({ has: page.getByRole("link", { name: title }) });
  await expect(mine.first()).toBeVisible();
  await expect(mine.filter({ hasText: "착수보고회" })).toContainText("세칙 제27조①");
  const rules = page.getByRole("table", { name: "기한 계산 방법 표" });
  await expect(rules).toContainText("착수일 + 30일");
  await expect(rules).toContainText("완료예정일 − 5일");
  await expect(rules).toContainText("세칙 제30조②"); // 종료 후 통보는 기한으로 넣지 않는다
  await expectNoRunWord(page);
  await expectNoInternalIds(page);
  await shot(page, "deadlines-board");
  await mine.first().getByRole("link", { name: title }).click();
  await expect(page.getByRole("heading", { level: 1, name: title })).toBeVisible();
});

test("좁은 화면(390px) — 기한 표가 넘치지 않고 칸 이름이 보인다", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await loginStaff(page);
  await newProject(page, "지어낸 기한 시험 과제 나");
  const order = await dateOrder(page);
  await typeDate(page, "착수일", "2030-01-01", order);
  await page.getByLabel("착수일", { exact: true }).blur();
  await typeDate(page, "완료예정일", "2030-06-30", order);
  await page.getByLabel("완료예정일", { exact: true }).blur();
  const mid = rowOf(page, "중간보고회");
  await expect(mid).toContainText("생략 가능"); // 1/1 ~ 6/30 = 꼭 6개월
  await expect(mid).toContainText("근거 조항");
  await expect(mid).toContainText("세칙 제29조①");
  await mid.scrollIntoViewIfNeeded();
  const box = (await mid.boundingBox())!;
  expect(box.x).toBeGreaterThanOrEqual(0);
  expect(box.x + box.width).toBeLessThanOrEqual(390);
  await noOverflow(page);
  await shot(page, "deadlines-panel-390");
  await page.goto("/deadlines#rules");
  await expect(page.getByRole("table", { name: "기한 계산 방법 표" })).toBeVisible();
  await noOverflow(page);
  await expectNoRunWord(page);
  await expectNoInternalIds(page);
});
