/** 산출내역 별첨(ADR 0117) — 가짜 모드.
 *  - ⑥ 최종 마무리의 "예상 연구비(안)" 패널 → [쓰기] → 저장 → 돌아와 두 금액·[별첨으로 붙이기] → 켬으로 내려받은 한글 파일에는
 *    별첨 표가 있고, 끔으로 다시 내려받은 파일에는 없다
 *  - 연구계획서로 이어 쓰면 연구개발비 칸에 값이 그대로 들어와 있다
 *  RRA_BUDGET_SHOTS=<폴더> 이면 화면을 캡처한다. 숫자는 지어낸 것이다. */
import { expect, test, type Page } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";
import zlib from "node:zlib";
import { createRun, expectNoRunWord, loginStaff, subnav, waitFiguresDone } from "./helpers";
import { expectNoInternalIds } from "./helpers-text";

const SHOTS = process.env.RRA_BUDGET_SHOTS ?? "";

async function shot(page: Page, name: string) {
  if (!SHOTS) return;
  fs.mkdirSync(SHOTS, { recursive: true });
  await page.screenshot({ path: path.join(SHOTS, `${name}.png`), fullPage: true });
}

async function noOverflow(page: Page) {
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  expect(overflow, "가로 넘침").toBeLessThanOrEqual(0);
}

async function slowType(page: Page, label: string, text: string) {
  const box = page.getByLabel(label, { exact: true });
  await box.click();
  await box.pressSequentially(text, { delay: 15 });
}

/** 내려받은 HWPX(zip)의 첫 섹션 글 */
function sectionTexts(file: string): string[] {
  const buf = fs.readFileSync(file);
  let at = 0;
  while (at + 30 <= buf.length && buf.readUInt32LE(at) === 0x04034b50) {
    const size = buf.readUInt32LE(at + 18);
    const nameLen = buf.readUInt16LE(at + 26);
    const name = buf.subarray(at + 30, at + 30 + nameLen).toString("utf8");
    const start = at + 30 + nameLen + buf.readUInt16LE(at + 28);
    const data = buf.subarray(start, start + size);
    if (name === "Contents/section0.xml") {
      const xml = (buf.readUInt16LE(at + 8) === 8 ? zlib.inflateRawSync(data) : data).toString("utf8");
      return [...xml.matchAll(/<hp:t>([^<]*)<\/hp:t>/g)].map((m) => m[1]!);
    }
    at = start + size;
  }
  throw new Error("section0.xml 을 찾지 못했습니다");
}

async function downloadHwpx(page: Page): Promise<string[]> {
  const pending = page.waitForEvent("download");
  await page.getByRole("button", { name: "HWPX 내려받기" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "그대로 진행" }).click({ timeout: 3_000 }).catch(() => undefined);
  return sectionTexts(await (await pending).path());
}

const MARK = "별첨  연구개발비 산출내역(안)";

test("⑥ 마무리 화면에서 산출내역을 쓰고 별첨을 켜고 끈다 → 연구계획서로 값이 넘어간다", async ({ page }) => {
  test.setTimeout(240_000);
  await loginStaff(page);
  const runId = await createRun(page);
  await waitFiguresDone(page, runId);
  await subnav(page, "최종 검토").click();
  await page.getByRole("button", { name: "최종 검토 요청" }).click();
  await expect(page.getByRole("heading", { name: /AI 최종 검토/ })).toBeVisible({ timeout: 30_000 });
  await subnav(page, "최종 마무리").click();

  const panel = page.getByRole("group", { name: "예상 연구비(안)" });
  await expect(panel).toContainText("별첨 없이 나갑니다");
  await panel.getByRole("button", { name: "예상 연구비(안) 쓰기" }).click();
  await expect(page).toHaveURL(/\/budget\/d-[a-z0-9]+$/);

  // 손 계산: 내부 5,000×12×30% = 18,000 / 장비 3×1,250 = 3,750 → 실제 소요예산 3,750 · 총계 21,750
  await slowType(page, "연구기간(개월)", "12");
  await page.getByRole("button", { name: "내부인건비 줄 더하기" }).click();
  await slowType(page, "내부인건비 1 구분", "책임연구원");
  await slowType(page, "내부인건비 1 대표호봉(월, 천원)", "5000");
  await slowType(page, "내부인건비 1 참여율(%)", "30");
  await page.getByRole("button", { name: "연구시설·장비·재료비 줄 더하기" }).click();
  await slowType(page, "연구시설·장비·재료비 1 품명", "진동 센서");
  await slowType(page, "연구시설·장비·재료비 1 수량", "3");
  await slowType(page, "연구시설·장비·재료비 1 단가(천원)", "1250");
  for (const name of ["외부인건비", "연구활동비", "위탁연구비", "과학문화활동비"]) {
    await page.getByLabel(`${name} 해당 없음`).check();
  }
  await page.getByRole("button", { name: "저장", exact: true }).click();
  await expect(page.getByTestId("budget-saved")).toBeVisible();
  await expect(page.getByTestId("budget-body-state")).toContainText("3,750천원이 들어가 있습니다");

  // ⑥ 로 돌아와 — 두 금액, 본문 금액, 붙는다는 안내
  await page.goto(`/runs/${runId}/finalize`);
  await expect(page.getByTestId("finalize-net")).toHaveText("3,750천원");
  await expect(page.getByTestId("finalize-gross")).toHaveText("21,750천원");
  await expect(page.getByTestId("finalize-body")).toContainText("3,750천원이 들어가 있습니다");
  await expect(page.getByTestId("finalize-appendix")).toContainText("마무리하면 한글 파일 뒤에 별첨");
  await expect(page.locator("[data-appendix-planned]")).toContainText("연구개발비 산출내역(안)");
  await expectNoRunWord(page);
  await expectNoInternalIds(page);
  await shot(page, "budget-finalize-panel");
  for (const width of [390, 360]) {
    await page.setViewportSize({ width, height: 844 });
    await expect(page.getByTestId("finalize-net")).toBeVisible();
    await noOverflow(page);
    if (width === 390) await shot(page, "budget-finalize-panel-390");
  }
  await page.setViewportSize({ width: 1280, height: 900 });

  const texts = await downloadHwpx(page);
  const at = texts.indexOf(MARK);
  expect(at).toBeGreaterThan(0);
  const appendix = texts.slice(at);
  expect(appendix).toEqual(expect.arrayContaining(["가. 총괄표", "나. 소요명세서", "미지급", "진동 센서", "3,750", "21,750", "실제 소요예산(내부인건비 제외)"]));
  expect(texts.slice(0, at).join("\n")).toContain("3,750");
  await expect(page.getByText(/별첨 1건 포함/)).toBeVisible();

  // 끄면 바로 저장되고, 다시 내려받은 파일에는 없다
  const attach = page.getByLabel(/별첨으로 붙이기/);
  await attach.press("Enter"); // 마무리 양식을 내지 않는다
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await attach.click();
  await expect(attach).not.toBeChecked();
  await expect(page.getByTestId("finalize-appendix")).toContainText("별첨으로 붙이지 않습니다");
  await expect(page.locator("[data-appendix-planned]")).toHaveCount(0);
  expect(await downloadHwpx(page)).not.toContain(MARK);
  await page.reload();
  await expect(page.getByLabel(/별첨으로 붙이기/)).not.toBeChecked();

  // 연구계획서로 이어 쓰기 — 넣은 값과 합계가 그대로
  const r = await page.request.get(`/v1/runs/${runId}/project`);
  const projectId = ((await r.json()) as { project: { id: string } }).project.id;
  await page.goto(`/projects/${projectId}`);
  await page.getByRole("link", { name: "연구계획서로 이어 쓰기" }).click();
  await page.getByRole("button", { name: "이어 쓰기 시작" }).click();
  await expect(page).toHaveURL(/\/plans\/d-[a-z0-9]+$/, { timeout: 60_000 });
  await expect(page.getByTestId("plan-notices")).toContainText("제안서 산출내역의 값을 그대로 옮겼습니다");
  await expect(page.getByLabel("당해연도 연구기간(개월)")).toHaveValue("12");
  await expect(page.getByLabel("내부인건비 1 대표호봉(월)")).toHaveValue("5000");
  const total = page.getByTestId("budget-total");
  await expect(total.getByRole("row", { name: /내부인건비/ })).toContainText("18,000천원");
  await expect(total.getByRole("row", { name: /총계/ })).toContainText("21,750천원");
  await page.setViewportSize({ width: 390, height: 844 });
  await noOverflow(page);
});
