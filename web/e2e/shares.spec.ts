/** 공유와 의견 (ADR 0103) — 가짜 모드, 사번 둘(E2E-0001 = 문서 주인, E2E-0002 = 받는 사람 — 가짜 모드 고정 계정).
 *  - 주인: 과제 폴더 "문서 공유와 의견" → 공유 문서 화면 → 사번을 한 자씩 쳐 '의견 쓰기'로 공유(사번은 화면에 남지 않는다)
 *  - 받은 사람(390px): 알림 종 → 공유 문서(읽기 전용 — 본문 고치기 단추 없음, 공용 경로의 본문 PUT 404) → 위쪽 막대 [공유받은 문서]
 *    → 의견을 한 자씩 쳐도 [의견 보내기] 전에는 보내지 않는다
 *  - 주인: "직원 1 (메모)" 의견에 [해결 표시] → 받은 사람에게 해결 알림
 *  - 공용 계정: 진입점이 없고 서버도 403
 *  자료는 모두 지어낸 것이다. RRA_SHARES_SHOTS=<폴더> 이면 화면을 캡처한다(docs/history/screens). */
import { expect, test, type Browser, type Page } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";
import { expectNoRunWord, loginGuest, loginStaff } from "./helpers";
import { expectNoInternalIds } from "./helpers-text";

const OWNER_NO = "E2E-0001";
const OTHER_NO = "E2E-0002";
const SHOTS = process.env.RRA_SHARES_SHOTS ?? "";

async function shot(page: Page, name: string, fullPage = true) {
  if (!SHOTS) return;
  fs.mkdirSync(SHOTS, { recursive: true });
  await page.screenshot({ path: path.join(SHOTS, `${name}.png`), fullPage });
}

async function noOverflow(page: Page) {
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  expect(overflow, "가로 넘침").toBeLessThanOrEqual(0);
}

const csrf = (page: Page) => page.evaluate(() => sessionStorage.getItem("rra-csrf") ?? "");

async function staffPage(browser: Browser, number: string, width = 1280) {
  const context = await browser.newContext({ baseURL: test.info().project.use.baseURL, locale: "ko-KR", viewport: { width, height: 900 } });
  const page = await context.newPage();
  await loginStaff(page, number);
  return { context, page };
}

/** 과제 하나와 서식 문서(별지 제6호 — 공용 경로로 만들 수 있는 종류) 하나 → [과제 id, 문서 id] */
async function makeDoc(page: Page, title: string): Promise<[string, string]> {
  const headers = { "X-RRA-CSRF": await csrf(page) };
  const made = await page.request.post("/v1/projects", { headers, data: { title: "지어낸 공유 시험 과제" } });
  expect(made.status()).toBe(201);
  const project = (await made.json()).project.id as string;
  const doc = await page.request.post(`/v1/projects/${project}/docs`, {
    headers,
    data: { kind: "report", title, form_id: "bylaw_annex06", content: { values: { project_title: "지어낸 배수 개선 연구", period: "2027.01 ~ 2027.12" } } },
  });
  expect(doc.status(), await doc.text()).toBe(201);
  return [project, (await doc.json()).doc.id as string];
}

test("사번 둘 — 공유 → 받은 사람이 알림·받은 목록에서 열기(읽기 전용) → 의견 → 주인이 해결 표시", async ({ browser }) => {
  test.setTimeout(120_000);
  const title = `지어낸 공유 보고서 ${Date.now().toString(36)}`;
  const owner = await staffPage(browser, OWNER_NO);
  const other = await staffPage(browser, OTHER_NO, 390);
  const [projectId, docId] = await makeDoc(owner.page, title);

  // 주인 — 과제 폴더의 패널에서 공유 문서 화면으로
  const a = owner.page;
  await a.goto(`/projects/${projectId}`);
  const panel = a.getByTestId("shares-panel");
  await expect(panel.getByRole("heading", { name: "문서 공유와 의견" })).toBeVisible();
  await expect(panel).toContainText("공유하지 않음");
  await panel.getByRole("link", { name: `${title} 공유·의견` }).click();
  await expect(a).toHaveURL(new RegExp(`/shares/docs/${docId}$`));
  await expect(a.getByRole("heading", { level: 1, name: title })).toBeVisible();
  await expect(a.getByTestId("owner-note")).toContainText("내가 만든 문서입니다");
  await expect(a.getByTestId("read-only-note")).toHaveCount(0);

  // 사번을 한 자씩 친다 — 보내기 전에는 공유 요청이 없다
  const posts: string[] = [];
  a.on("request", (r) => {
    if (r.method() === "POST" && r.url().endsWith("/v1/shares")) posts.push(r.url());
  });
  const manager = a.getByTestId("share-manager");
  await manager.getByLabel("받는 사람 사번").pressSequentially(OTHER_NO, { delay: 20 });
  await manager.getByLabel("메모 이름 (선택)").pressSequentially("검토 담당", { delay: 20 });
  await manager.getByLabel("권한").selectOption("comment");
  expect(posts).toHaveLength(0);
  await manager.getByRole("button", { name: "공유하기" }).click();
  await expect(manager.getByRole("status")).toHaveText("직원 1에게 공유했습니다.");
  expect(posts).toHaveLength(1);
  await expect(manager.getByLabel("받는 사람 사번")).toHaveValue("");
  await expect(manager.getByRole("list", { name: "공유한 사람" })).toContainText("직원 1 (검토 담당)");
  expect(await a.locator("body").innerText()).not.toContain(OTHER_NO);
  await expectNoRunWord(a);
  await expectNoInternalIds(a);
  await shot(a, "shares-owner-manage");

  // 받은 사람(390px) — 알림 종에서 연다
  const b = other.page;
  await b.goto("/");
  await b.getByRole("banner").getByRole("button", { name: /^알림/ }).click();
  const notice = b.getByRole("dialog", { name: "알림" }).getByRole("button", { name: new RegExp(`문서를 공유받았습니다 — ${title}`) });
  await notice.click();
  await expect(b).toHaveURL(new RegExp(`/shares/docs/${docId}$`));
  await expect(b.getByRole("heading", { level: 1, name: title })).toBeVisible();
  await expect(b.getByTestId("read-only-note")).toContainText("본문은 고칠 수 없습니다.");
  await expect(b.getByTestId("share-item-project_title")).toContainText("지어낸 배수 개선 연구");
  // 받은 사람 화면에는 본문을 고치는 단추가 없다
  await expect(b.getByRole("button", { name: /^(고치기|저장|편집|수정)$/ })).toHaveCount(0);
  await expect(b.getByRole("link", { name: /문서 화면에서 고치기/ })).toHaveCount(0);
  await expect(b.getByTestId("share-manager")).toHaveCount(0);
  await expect(b.getByRole("button", { name: "해결 표시" })).toHaveCount(0);
  // 공용 경로로도 본문을 고치거나 지울 수 없다(지금 버전 읽기만)
  const put = await b.request.put(`/v1/docs/${docId}`, { headers: { "X-RRA-CSRF": await csrf(b) }, data: { title: "받은 사람이 고침", base_version: 1 } });
  expect(put.status()).toBe(404);
  expect((await b.request.get(`/v1/docs/${docId}/versions`)).status()).toBe(404);
  await noOverflow(b);
  await expectNoRunWord(b);
  await expectNoInternalIds(b);

  // 위쪽 막대 [공유받은 문서] → 목록에 있다
  await b.getByRole("banner").getByRole("link", { name: "공유받은 문서" }).click();
  await expect(b).toHaveURL(/\/shares\/received$/);
  const row = b.getByTestId("received-list").getByRole("link", { name: new RegExp(title) });
  await expect(row).toContainText("직원이 공유");
  await expect(row).toContainText("의견 쓰기");
  await noOverflow(b);
  await shot(b, "shares-received-390");
  await row.click();

  // 의견 — 한 자씩 쳐도 [의견 보내기] 전에는 보내지 않는다
  const sent: string[] = [];
  b.on("request", (r) => {
    if (r.method() === "POST" && r.url().includes("/comments")) sent.push(r.url());
  });
  const period = b.getByTestId("share-item-period");
  await period.getByRole("button", { name: "연구기간에 의견 남기기" }).click();
  await period.getByRole("textbox", { name: "연구기간 의견" }).pressSequentially("기간이 짧아 보입니다.", { delay: 15 });
  expect(sent).toHaveLength(0);
  await period.getByRole("button", { name: "의견 보내기" }).click();
  const mine = period.getByTestId("share-comment");
  await expect(mine).toContainText("나");
  await expect(mine).toContainText("기간이 짧아 보입니다.");
  expect(sent).toHaveLength(1);
  await noOverflow(b);
  await shot(b, "shares-recipient-390");

  // 주인 — 새 의견 알림, "직원 1 (검토 담당)" 의견에 해결 표시
  await a.reload();
  const ownerComment = a.getByTestId("share-item-period").getByTestId("share-comment");
  await expect(ownerComment).toContainText("직원 1 (검토 담당)");
  await expect(ownerComment.getByRole("button", { name: "의견 고치기" })).toHaveCount(0);
  await ownerComment.getByRole("button", { name: "해결 표시" }).click();
  await expect(ownerComment).toContainText("해결됨");
  await expect(a.getByTestId("comment-count")).toHaveText("의견 1건 · 열린 의견 0건");
  await ownerComment.scrollIntoViewIfNeeded();
  await shot(a, "shares-owner-resolved", false);
  await a.getByRole("banner").getByRole("button", { name: /^알림/ }).click();
  await expect(a.getByRole("dialog", { name: "알림" })).toContainText(`공유한 문서에 새 의견이 있습니다 — ${title}`);
  await a.keyboard.press("Escape");

  // 받은 사람 — 해결 알림, 해결된 의견은 고칠 수 없다
  await b.reload();
  await expect(b.getByTestId("share-item-period").getByTestId("share-comment")).toContainText("해결됨");
  await expect(b.getByRole("button", { name: "의견 고치기" })).toHaveCount(0);
  await b.getByRole("banner").getByRole("button", { name: /^알림/ }).click();
  await expect(b.getByRole("dialog", { name: "알림" })).toContainText(`남긴 의견이 해결 표시되었습니다 — ${title}`);

  // 주인은 받은 사람의 의견을 확인 창을 거쳐 지울 수 있다(고치기는 없다)
  await a.reload();
  const toDelete = a.getByTestId("share-item-period").getByTestId("share-comment");
  await toDelete.getByRole("button", { name: "의견 지우기" }).click();
  const confirm = a.getByRole("dialog", { name: "의견을 지울까요?" });
  await expect(confirm).toContainText("직원 1 (검토 담당)의 의견을 지웁니다");
  await confirm.getByRole("button", { name: "지우기" }).click();
  await expect(a.getByTestId("comment-count")).toHaveText("의견 0건 · 열린 의견 0건");

  // 과제 폴더 패널의 건수
  await a.goto(`/projects/${projectId}`);
  await expect(a.getByTestId("shares-panel")).toContainText("공유 1명");
  await owner.context.close();
  await other.context.close();
});

test("공용 계정 — 공유받은 문서 진입점이 없고 서버도 403", async ({ page }) => {
  await loginGuest(page);
  await page.goto("/");
  await expect(page.getByRole("banner").getByRole("link", { name: "공유받은 문서" })).toHaveCount(0);
  expect((await page.request.get("/v1/shares/received")).status()).toBe(403);
});
