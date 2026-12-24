/** 산출내역 공유 (ADR 0115 덧붙임) — 가짜 모드, 사번 둘. 주인이 채운 산출내역을 '의견 쓰기'로 공유하면 받은 사람(390·360px)이
 *  금액·품목·산출근거를 비목마다 읽고, 비목에 단 의견은 주인이 새 버전을 저장한 뒤에도 그 비목에 남는다.
 *  유사과제 참고(다른 과제의 제목·연구비)는 나가지 않는다. RRA_BUDGET_SHOTS=<폴더> 이면 캡처한다. 자료는 지어낸 것이다.
 *  공유하면 두 계정의 알림함에 알림이 남는다 — "새 알림이 없습니다"를 보는 notifications.spec 뒤에 돌도록 이름이 shares- 로 시작한다. */
import { expect, test, type Browser, type Page } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";
import { createRun, expectNoRunWord, loginStaff } from "./helpers";
import { expectNoInternalIds } from "./helpers-text";

const SHOTS = process.env.RRA_BUDGET_SHOTS ?? "";
const BUDGET = {
  months: "12",
  internal: [{ kind: "책임연구원", base: "5000", rate: "30" }],
  external: [{ kind: "공동연구원", base: "3000", rate: "50" }],
  equipment: [
    { kind: "재료", item: "진동 센서", spec: "3축 방수형", unit: "개", quantity: "3", price: "1250" },
    { kind: "장비", item: "현장 기록 장치", quantity: "2", note: "단가 확인 중" },
  ],
  activity: { domestic_travel: { basis: "현장 조사 4회 × 2명", amount: "1500" } },
  none: ["commissioned"],
};

async function capture(page: Page, name: string) {
  if (!SHOTS) return;
  fs.mkdirSync(SHOTS, { recursive: true });
  await page.screenshot({ path: path.join(SHOTS, `${name}.png`), fullPage: true });
}

async function staffPage(browser: Browser, number: string, width: number) {
  const context = await browser.newContext({ baseURL: test.info().project.use.baseURL, locale: "ko-KR", viewport: { width, height: 844 } });
  const page = await context.newPage();
  await loginStaff(page, number);
  return { context, page };
}

const headers = async (page: Page) => ({ "X-RRA-CSRF": await page.evaluate(() => sessionStorage.getItem("rra-csrf") ?? "") });

test("산출내역을 공유받은 사람이 금액·품목·산출근거를 읽고 비목에 의견을 단다", async ({ browser }) => {
  test.setTimeout(150_000);
  const owner = await staffPage(browser, "E2E-0001", 1280);
  const other = await staffPage(browser, "E2E-0002", 390);
  const a = owner.page;
  const runId = await createRun(a);
  const h = await headers(a);
  const made = await a.request.post("/v1/budget", { headers: h, data: { run_id: runId } });
  expect(made.ok(), await made.text()).toBeTruthy();
  const docId = (await made.json()).budget.doc_id as string;
  const save = async (budget: object) => {
    const now = (await (await a.request.get(`/v1/budget/${docId}`)).json()).budget.version as number;
    const r = await a.request.put(`/v1/budget/${docId}`, { headers: h, data: { base_version: now, budget, body_basis: "none" } });
    expect(r.ok(), await r.text()).toBeTruthy();
  };
  await save(BUDGET);
  expect((await a.request.post(`/v1/budget/${docId}/ai/reference`, { headers: h })).ok()).toBeTruthy();
  const share = await a.request.post("/v1/shares", { headers: h, data: { doc_id: docId, staff_no: "E2E-0002", level: "comment" } });
  expect(share.status(), await share.text()).toBe(201);

  const b = other.page;
  await b.goto(`/shares/docs/${docId}`);
  await expect(b.getByTestId("share-item-months")).toContainText("12개월");
  const total = b.getByTestId("share-item-total_table");
  await expect(total).toContainText("내부인건비 (미지급): 18,000천원");
  await expect(total).toContainText("위탁연구비: 해당 없음");
  await expect(total).toContainText("연구시설·장비·재료비: —"); // 단가를 모르는 줄이 있다 — 0 이 아니다
  await expect(b.getByTestId("share-item-net_total")).toContainText("—");
  const equipment = b.getByTestId("share-item-detail_direct_equipment");
  await expect(equipment).toContainText("진동 센서 · 3축 방수형 · 수량 3개 × 단가 1,250천원 · 금액 3,750천원");
  await expect(b.getByTestId("share-item-detail_direct_activity")).toContainText("산출근거: 현장 조사 4회 × 2명 · 금액 1,500천원");
  await expect(b.getByTestId("empty-items")).toContainText("비어 있는 항목 1개"); // 과학문화활동비
  await expect(b.locator("body")).not.toContainText("선로 점검 로봇"); // 유사과제 참고
  await expectNoRunWord(b);
  await expectNoInternalIds(b);
  for (const width of [390, 360]) {
    await b.setViewportSize({ width, height: 844 });
    expect(await b.evaluate(() => document.documentElement.scrollWidth - window.innerWidth), "가로 넘침").toBeLessThanOrEqual(0);
    await capture(b, `budget-share-${width}`);
  }

  await equipment.getByRole("button", { name: "연구시설·장비·재료비에 의견 남기기" }).click();
  await equipment.getByRole("textbox", { name: "연구시설·장비·재료비 의견" }).pressSequentially("기록 장치 단가가 빠졌습니다.", { delay: 15 });
  await equipment.getByRole("button", { name: "의견 보내기" }).click();
  await expect(equipment.getByTestId("share-comment")).toContainText("기록 장치 단가가 빠졌습니다.");

  // 새 버전 — 단가를 채우면 합계가 나오고 의견은 그 비목에 남는다
  await save({ ...BUDGET, equipment: [BUDGET.equipment[0], { ...BUDGET.equipment[1], price: "4000", note: "" }], none: ["commissioned", "indirect"] });
  await b.reload();
  await expect(equipment).toContainText("합계 11,750천원");
  await expect(equipment.getByTestId("share-comment")).toContainText("기록 장치 단가가 빠졌습니다.");
  await expect(b.getByTestId("share-item-net_total")).toContainText("31,250천원"); // 18,000 + 11,750 + 1,500
  await expect(b.getByTestId("share-item-gross_total")).toContainText("49,250천원");
  await owner.context.close();
  await other.context.close();
});
