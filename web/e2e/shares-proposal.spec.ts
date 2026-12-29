/** 제안서 공유 (ADR 0128) — 가짜 모드, 사번 둘. 서버 스위치(`/healthz features.share_proposals`)에 맞춰 둘 중 하나를 본다.
 *  - 꺼짐(저장소 기본): 과제 폴더 패널·작성 가이드가 종전 그대로이고 제안서 번호로는 공유할 수 없다.
 *  - 켜짐: 주인이 패널에서 제안서를 공유 → 받은 사람(390px)이 본문·굵은 글씨·사진·그림을 읽고 의견 → 새 버전 뒤에도 의견이 남음.
 *    켜서 돌리려면 `proposals.enabled: true` 인 설정 사본을 RRA_CONFIG_DIR 로 준다.
 *  자료는 모두 지어낸 것이다. RRA_SHARES_SHOTS=<폴더> 이면 화면을 캡처한다. */
import { expect, test, type Browser, type Page } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";
import { expectNoRunWord, loginStaff, waitFiguresDone } from "./helpers";
import { expectNoInternalIds } from "./helpers-text";

const SHOTS = process.env.RRA_SHARES_SHOTS ?? "";
const IDEA = {
  current_state: "선로 배수 불량으로 노반 침하가 반복됨",
  root_cause: "배수로 막힘",
  limitation: "점검 주기가 길다",
  goal: "배수 개선",
  title_hint: "지어낸 선로 배수 개선 연구",
  acknowledged: true,
};

async function shot(page: Page, name: string, fullPage = true) {
  if (!SHOTS) return;
  fs.mkdirSync(SHOTS, { recursive: true });
  await page.screenshot({ path: path.join(SHOTS, `${name}.png`), fullPage });
}

async function noOverflow(page: Page) {
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  expect(overflow, "가로 넘침").toBeLessThanOrEqual(0);
}

const headers = async (page: Page) => ({ "X-RRA-CSRF": await page.evaluate(() => sessionStorage.getItem("rra-csrf") ?? "") });

async function staffPage(browser: Browser, number: string, width = 1280) {
  const context = await browser.newContext({ baseURL: test.info().project.use.baseURL, locale: "ko-KR", viewport: { width, height: 900 } });
  const page = await context.newPage();
  await loginStaff(page, number);
  return { context, page };
}

async function switchedOn(page: Page): Promise<boolean> {
  const health = (await (await page.request.get("/healthz")).json()) as { features?: Record<string, boolean> };
  return health.features?.share_proposals === true;
}

/** 초안이 나온 제안서 하나 — 사진 한 묶음, 고른 과제유형, [확인함]을 누른 그림 하나 → [제안서 번호, 과제 번호] */
async function makeProposal(page: Page): Promise<[string, string]> {
  const h = await headers(page);
  const made = await page.request.post("/v1/runs", { headers: h, data: IDEA });
  expect(made.status(), await made.text()).toBe(202);
  const rid = (await made.json()).run_id as string;
  await expect
    .poll(() => page.evaluate(async (id) => (await (await fetch(`/v1/runs/${id}`)).json()).status, rid), { timeout: 60_000 })
    .toBe("drafted");
  await waitFiguresDone(page, rid);
  const figures = (await (await page.request.get(`/v1/runs/${rid}/figures`)).json()).figures as { id: string; kind: string }[];
  const basic = figures.find((f) => f.kind === "as_is_to_be")!; // 추천 그림은 [넣기] 전이라 본문이 아니다
  const ok = await page.request.post(`/v1/runs/${rid}/figures/${basic.id}`, { headers: h, data: { action: "confirm" } });
  expect(ok.status(), await ok.text()).toBe(200);
  const chosen = await page.request.post(`/v1/runs/${rid}/confirm`, { headers: h, data: { task_type: "basic" } });
  expect(chosen.status(), await chosen.text()).toBe(200);
  // 사진 — 화면에서 그린 지어낸 그림
  const png = await page.evaluate(() => {
    const c = document.createElement("canvas");
    c.width = 1200;
    c.height = 900;
    const g = c.getContext("2d")!;
    g.fillStyle = "#9db4c0";
    g.fillRect(0, 0, 1200, 900);
    g.fillStyle = "#5c6b73";
    g.fillRect(0, 600, 1200, 300);
    return c.toDataURL("image/png").split(",")[1]!;
  });
  const up = await page.request.post("/v1/photos", { headers: { ...h, "Content-Type": "image/png" }, data: Buffer.from(png, "base64") });
  expect(up.status(), await up.text()).toBe(201);
  const id = (await up.json()).photo.id as string;
  const version = (await (await page.request.get(`/v1/runs/${rid}/draft`)).json()).version as number;
  const put = await page.request.post(`/v1/runs/${rid}/photos`, {
    headers: h,
    data: { base_version: version, insert_ref: true, group: { kind: "side", caption: "지어낸 배수로 현장", section: "objective", after: 1, photos: [{ id, label: "막힌 배수로" }] } },
  });
  expect(put.status(), await put.text()).toBeLessThan(300);
  const project = (await (await page.request.get(`/v1/runs/${rid}/project`)).json()).project.id as string;
  return [rid, project];
}

test("꺼져 있으면 — 패널·가이드가 종전 그대로이고 제안서 번호로는 공유할 수 없다", async ({ page }) => {
  await loginStaff(page, "E2E-0002");
  test.skip(await switchedOn(page), "제안서 공유가 켜진 서버");
  const [rid, project] = await makeProposal(page);
  await page.goto(`/projects/${project}`);
  const panel = page.getByTestId("shares-panel");
  await expect(panel).toContainText("공유할 작업 문서가 아직 없습니다.");
  await expect(panel).toContainText("제안서는 아직 공유할 수 없습니다.");
  await expect(panel.getByRole("link")).toHaveCount(0);
  await page.goto("/guide");
  await expect(page.getByText(/제안서는 아직 공유할 수 없습니다/)).toBeVisible();
  const h = await headers(page);
  const r = await page.request.post("/v1/shares", { headers: h, data: { doc_id: rid, staff_no: "E2E-0001", level: "view" } });
  expect(r.status()).toBe(404);
  await page.goto(`/shares/docs/${rid}`);
  await expect(page.getByText(/찾을 수 없습니다/).first()).toBeVisible();
});

test("켜져 있으면 — 제안서를 공유하고, 받은 사람은 읽기와 의견만", async ({ browser }) => {
  test.setTimeout(180_000);
  const owner = await staffPage(browser, "E2E-0002");
  test.skip(!(await switchedOn(owner.page)), "제안서 공유가 꺼진 서버");
  const a = owner.page;
  const [rid, project] = await makeProposal(a);

  // 주인 — 패널의 제안서 → 공유 문서 화면에서 공유
  await a.goto(`/projects/${project}`);
  const panel = a.getByTestId("shares-panel");
  await expect(panel).toContainText("제안서 · 공유하지 않음");
  await panel.scrollIntoViewIfNeeded();
  await shot(a, "shares-proposal-panel", false);
  await panel.getByRole("link", { name: /공유·의견/ }).click();
  await expect(a.getByTestId("owner-note")).toContainText("내가 만든 제안서입니다");
  await expect(a.getByRole("link", { name: "제안서 화면에서 고치기" })).toHaveAttribute("href", `/runs/${rid}`);
  await a.getByLabel("받는 사람 사번").fill("E2E-0001");
  await a.getByTestId("share-manager").getByLabel("권한").selectOption("comment");
  await a.getByRole("button", { name: "공유하기" }).click();
  await expect(a.getByTestId("share-manager")).toContainText("직원 1");
  await expect(a.locator("figure img").first()).toBeVisible();
  await noOverflow(a);
  await expectNoInternalIds(a);
  await shot(a, "shares-proposal-owner");

  // 받은 사람(390px) — 읽기 전용, 진행 단계·점수·버전·한글 파일이 없다
  const other = await staffPage(browser, "E2E-0001", 390);
  const b = other.page;
  const failed: string[] = [];
  b.on("response", (r) => r.status() >= 400 && failed.push(`${r.status()} ${new URL(r.url()).pathname}`));
  await b.goto(`/shares/docs/${rid}`);
  await expect(b.getByTestId("read-only-note")).toBeVisible();
  const item = b.getByTestId("share-item-objective");
  await expect(item).toContainText("사진 1. 지어낸 배수로 현장");
  for (const img of await b.locator("main img").all()) {
    await img.scrollIntoViewIfNeeded();
    await expect.poll(() => img.evaluate((e: HTMLImageElement) => e.naturalWidth)).toBeGreaterThan(0);
  }
  await expect(b.locator("main img")).toHaveCount(2); // 사진 하나, 확인한 그림 하나
  await expect(item).toContainText(/그림 \d+\. /);
  await expect(b.locator("main strong").first()).toBeVisible();
  // 과제유형 — 확정한 이름만. AI 가 다른 유형을 권한 설명은 한글 파일에 없으므로 보이지 않는다
  await expect(b.getByTestId("share-item-task_type")).toContainText("기초연구");
  await expect(b.getByTestId("share-item-task_type")).not.toContainText("응용연구");
  const main = b.locator("main");
  await expect(main).not.toContainText(/점수|버전|1차 검토|최종 검토/);
  for (const name of [/고치기/, /한글 파일/, /공유하기/]) {
    await expect(main.getByRole("button", { name })).toHaveCount(0);
    await expect(main.getByRole("link", { name })).toHaveCount(0);
  }
  await noOverflow(b);
  await expectNoRunWord(b);
  await expectNoInternalIds(b);
  await item.getByRole("button", { name: /의견 남기기/ }).click();
  await item.getByRole("textbox").fill("목적을 한 문장으로 줄여 주십시오.");
  await item.getByRole("button", { name: "의견 보내기" }).click();
  await expect(item.getByTestId("share-comment")).toContainText("목적을 한 문장으로");
  await b.evaluate(() => window.scrollTo(0, 0));
  await shot(b, "shares-proposal-recipient-390");
  expect(failed).toEqual([]);
  expect((await b.request.get(`/v1/runs/${rid}`)).status()).toBe(404);
  expect((await b.request.get(`/v1/runs/${rid}/draft`)).status()).toBe(404);

  // 새 버전 뒤에도 의견은 그 항목에 — 주인이 해결 표시
  const h = await headers(a);
  const figures = (await (await a.request.get(`/v1/runs/${rid}/figures`)).json()).figures as { id: string; kind: string }[];
  const cut = await a.request.post(`/v1/runs/${rid}/figures/${figures.find((f) => f.kind === "as_is_to_be")!.id}`, { headers: h, data: { action: "exclude" } });
  expect(cut.status(), await cut.text()).toBe(200);
  await a.reload();
  await expect(a.locator("main figcaption", { hasText: /^그림 / })).toHaveCount(0);
  const row = a.getByTestId("share-item-objective").getByTestId("share-comment");
  await expect(row).toContainText("직원 1");
  await row.getByRole("button", { name: "해결 표시" }).click();
  await expect(row).toContainText("해결됨");

  // 거두면 바로 닫힌다
  await a.getByRole("button", { name: /거두기/ }).first().click();
  await expect.poll(async () => (await b.request.get(`/v1/shares/docs/${rid}`)).status()).toBe(404);
  await owner.context.close();
  await other.context.close();
});
