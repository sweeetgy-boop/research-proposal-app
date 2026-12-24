/** 산출내역의 AI 품목·산출근거 제안과 도움말 (ADR 0119) — 가짜 모드.
 *  [AI 제안 받기] → 걸러진 건수 → [넣기] → 수량·단가·금액은 빈칸 → 저장 → 합계도 빈칸. 도움말의 시행일·문구는 서버 설정과
 *  같은지 본다(이 시험에는 문구를 적지 않는다). RRA_BUDGET_SHOTS=<폴더> 이면 캡처한다. */
import { expect, test, type Page } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";
import { createRun, expectNoRunWord, loginStaff } from "./helpers";
import { expectNoInternalIds } from "./helpers-text";

const SHOTS = process.env.RRA_BUDGET_SHOTS ?? "";
interface Help {
  sources: { title: string; notice_no: string; effective_label: string; checked_label: string }[];
  note: string;
  tips: { key: string; lines: { text: string }[] }[];
}

async function shot(page: Page, testId: string, name: string) {
  if (!SHOTS) return;
  fs.mkdirSync(SHOTS, { recursive: true });
  const size = page.viewportSize();
  await page.setViewportSize({ width: 1280, height: 2400 }); // 붙어 있는 위쪽 막대가 조각을 가리지 않게
  await page.getByTestId(testId).screenshot({ path: path.join(SHOTS, `${name}.png`) });
  if (size) await page.setViewportSize(size);
}

async function noOverflow(page: Page) {
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  expect(overflow, "가로 넘침").toBeLessThanOrEqual(0);
}

test("AI 제안 받기 → 넣기 → 금액은 빈칸 → 저장해도 합계는 모르는 값, 도움말의 시행일", async ({ page }) => {
  test.setTimeout(150_000);
  await loginStaff(page);
  const runId = await createRun(page);
  const headers = { "X-RRA-CSRF": await page.evaluate(() => sessionStorage.getItem("rra-csrf") ?? "") };
  const made = await page.request.post("/v1/budget", { headers, data: { run_id: runId } });
  expect(made.ok()).toBeTruthy();
  const { budget } = (await made.json()) as { budget: { doc_id: string } };
  await page.goto(`/budget/${budget.doc_id}`);
  const puts: string[] = [];
  page.on("request", (r) => r.method() === "PUT" && puts.push(r.url()));

  await page.getByLabel("외부전문가자문 산출근거").pressSequentially("내가 적은 자문 내용", { delay: 15 });
  await page.getByRole("button", { name: "AI 제안 받기" }).click();
  const result = page.getByTestId("suggest-result");
  await expect(result).toBeVisible();
  await expect(page.getByTestId("suggest-dropped")).toContainText("숫자가 들어 있어 뺀 제안 4건");
  // 제안 글에 숫자가 하나도 없다
  for (const row of await result.getByRole("listitem").filter({ hasText: "근거:" }).all()) expect(await row.innerText()).not.toMatch(/\d/);
  // 사람이 적은 산출근거는 덮지 않는다
  const advisory = page.getByTestId("suggest-advisory-1");
  await expect(advisory).toContainText("문구만 참고하십시오");
  await expect(advisory.getByRole("button")).toHaveCount(0);

  const sensor = page.getByTestId("suggest-direct_equipment-1");
  await expect(sensor).toContainText("근거: 연구 방법 및 주요내용 항목");
  await sensor.getByRole("button", { name: /넣기/ }).click();
  await expect(sensor).toContainText("금액·수량은 직접 넣어 주십시오");
  await page.getByTestId("suggest-domestic_travel-1").getByRole("button", { name: /넣기/ }).click();
  await page.getByTestId("suggest-commissioned-1").getByRole("button", { name: /넣기/ }).click();
  await page.getByTestId("suggest-indirect-1").getByRole("button", { name: /넣기/ }).click();
  const blanks = [
    "연구시설·장비·재료비 1 수량",
    "연구시설·장비·재료비 1 단가(천원)",
    "연구시설·장비·재료비 1 금액(천원) 직접 넣기",
    "국내여비 금액(천원)",
    "위탁연구비 1 총액(천원)",
    "위탁연구비 1 개월수",
    "과학문화활동비 1 금액(천원)",
  ];
  const expectBlank = async () => {
    await expect(page.getByLabel("연구시설·장비·재료비 1 품명")).toHaveValue("계측용 센서");
    await expect(page.getByLabel("연구시설·장비·재료비 1 비고")).toHaveValue("현장 상태를 재는 데 필요");
    await expect(page.getByLabel("위탁연구비 1 비고")).not.toHaveValue("");
    await expect(page.getByLabel("과학문화활동비 1 산출근거")).not.toHaveValue("");
    await expect(page.getByLabel("국내여비 산출근거")).not.toHaveValue("");
    await expect(page.getByLabel("외부전문가자문 산출근거")).toHaveValue("내가 적은 자문 내용");
    for (const label of blanks) await expect(page.getByLabel(label, { exact: true })).toHaveValue("");
    await expect(page.getByTestId("budget-computing")).toHaveText("");
    await expect(page.getByTestId("budget-net")).toContainText("—");
    await expect(page.getByTestId("budget-gross")).toContainText("—");
  };
  await expectBlank();
  expect(puts).toHaveLength(0); // [넣기]는 저장이 아니다
  await expectNoRunWord(page);
  await expectNoInternalIds(page);
  await shot(page, "budget-suggest", "2026-12-24-budget-suggest");

  await page.getByRole("button", { name: "저장", exact: true }).click();
  await expect(page.getByTestId("budget-saved")).toBeVisible();
  expect(puts).toHaveLength(1);
  await page.reload();
  await expectBlank();
  await expect(page.getByTestId("suggest-result")).toHaveCount(0); // 제안은 저장되지 않는다

  // 도움말 — 서버 설정의 문구 그대로
  const { config } = (await (await page.request.get("/v1/budget/config")).json()) as { config: { help: Help } };
  await page.getByText("산출근거 작성 도움말", { exact: true }).click();
  const help = page.getByTestId("budget-help");
  const source = config.help.sources[0]!;
  expect(source.effective_label).toMatch(/^시행/);
  for (const text of [source.title, source.notice_no, source.effective_label, source.checked_label, config.help.note]) await expect(help).toContainText(text);
  for (const tip of config.help.tips) for (const line of tip.lines) await expect(page.getByTestId(`help-${tip.key}`)).toContainText(line.text);
  await shot(page, "budget-help", "2026-12-24-budget-help");

  await page.getByRole("button", { name: "AI 제안 받기" }).click();
  await expect(page.getByTestId("suggest-result")).toBeVisible();
  for (const width of [390, 360]) {
    await page.setViewportSize({ width, height: 844 });
    await noOverflow(page);
  }
});
