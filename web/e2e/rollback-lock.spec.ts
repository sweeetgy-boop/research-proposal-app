/** 잠긴 문서 (ADR 0108 — 되돌리기 안전) — 더 새 버전에서 만든 문서는 과제 폴더에 "잠김"으로만 보인다.
 *  가짜 모드 서버는 문서를 메모리에 두어 "더 새 버전이 쓴 문서"를 만들 수 없다 — 서버가 잠긴 문서에 주는
 *  응답 꼴(과제 응답의 `locked` 줄, 409 `code: doc_locked`)을 가로채 넣고 실제 화면을 본다.
 *  서버 쪽 잠금(읽기·고치기·내려받기 409, 지우기만 됨)은 tests/entrypoints/test_rollback_safety.py 가 본다.
 *  - 과제 폴더: 잠긴 줄에 종류 이름·잠김·안내, [열기] 없음, [지우기]는 한 번 더 묻는다
 *  - 내 과제: 과제에 달리지 않은 잠긴 문서도 보인다
 *  - 기능 화면(연구과제 홍보문)을 잠긴 문서 주소로 열면 일반 오류가 아니라 같은 안내
 *  - 좁은 화면(390·360px)에서 넘치지 않는다
 *  RRA_LOCK_SHOTS=<폴더> 이면 화면을 캡처한다(docs/history/screens). 자료는 모두 지어낸 것이다. */
import { expect, test, type Page } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";
import { expectNoRunWord, loginStaff } from "./helpers";
import { expectNoInternalIds } from "./helpers-text";

const SHOTS = process.env.RRA_LOCK_SHOTS ?? "";
const NOTE = "이 문서는 지금 버전에서 열 수 없습니다 — 더 새 버전에서 만든 문서입니다. 관리자에게 알려 주십시오.";
const LOCKED_ID = "d-0f0f0f0f0f0f";
const STRAY_ID = "d-1e1e1e1e1e1e";
const lockedRow = (docId: string, title: string, kind = "promo", kindLabel = "연구과제 홍보문") => ({
  doc_id: docId,
  kind,
  kind_label: kindLabel,
  title,
  status: "draft",
  status_label: "작성 중",
  source: "doc",
  updated_at: new Date().toISOString(),
  locked: true,
  lock_message: NOTE,
});

async function shot(page: Page, name: string) {
  if (!SHOTS) return;
  fs.mkdirSync(SHOTS, { recursive: true });
  await page.screenshot({ path: path.join(SHOTS, `${name}.png`), fullPage: true });
}

async function noOverflow(page: Page) {
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  expect(overflow, "가로 넘침").toBeLessThanOrEqual(0);
}

test.afterEach(async ({ page }) => {
  await page.unrouteAll({ behavior: "ignoreErrors" });
});

test("잠긴 문서 — 과제 폴더의 잠김 줄·지우기, 내 과제의 잠긴 문서, 기능 화면의 안내 (390·360px)", async ({ page }) => {
  await loginStaff(page);
  // 과제 하나를 화면에서 만든다 (제목은 한 자씩 친다)
  await page.goto("/projects");
  await page.getByRole("button", { name: "새 과제" }).click();
  await page.getByLabel("과제 제목").pressSequentially("지어낸 잠금 시험 과제", { delay: 10 });
  await page.getByRole("button", { name: "과제 만들기" }).click();
  await expect(page).toHaveURL(/\/projects\/p-[0-9a-f]{12}$/);
  const projectId = page.url().split("/").pop()!;

  // 서버가 잠긴 문서에 주는 응답 꼴을 끼워 넣는다
  let deleted = false;
  let deleteCalls = 0;
  await page.route(`**/v1/projects/${projectId}`, async (route) => {
    if (route.request().method() !== "GET") return route.continue();
    const res = await route.fetch();
    const body = (await res.json()) as { project: { documents: unknown[]; doc_count: number } };
    const extra = deleted
      ? [lockedRow("d-2d2d2d2d2d2d", "나중 버전의 문서", "hologram_brief", "알 수 없는 문서")]
      : [lockedRow(LOCKED_ID, "연구과제 홍보문(시작) — 지어낸 잠금 시험 과제"), lockedRow("d-2d2d2d2d2d2d", "나중 버전의 문서", "hologram_brief", "알 수 없는 문서")];
    body.project.documents = [...body.project.documents, ...extra];
    body.project.doc_count = body.project.documents.length;
    await route.fulfill({ response: res, json: body });
  });
  await page.route("**/v1/projects", async (route) => {
    if (route.request().method() !== "GET") return route.continue();
    const res = await route.fetch();
    const body = (await res.json()) as Record<string, unknown>;
    await route.fulfill({ response: res, json: { ...body, locked_docs: [lockedRow(STRAY_ID, "과제에 달리지 않은 잠긴 홍보문")] } });
  });
  await page.route(`**/v1/docs/${LOCKED_ID}`, async (route) => {
    if (route.request().method() !== "DELETE") return route.continue();
    deleteCalls += 1;
    deleted = true;
    await route.fulfill({ status: 204, body: "" });
  });
  const problem = {
    status: 409,
    contentType: "application/problem+json",
    body: JSON.stringify({ type: "about:blank", title: "상태 충돌", status: 409, detail: NOTE, code: "doc_locked", doc: { id: LOCKED_ID, locked: true } }),
  };
  await page.route(`**/v1/promo/${LOCKED_ID}`, (route) => route.fulfill(problem));

  // ── 과제 폴더 ──
  await page.reload();
  const docs = page.getByRole("list", { name: "문서 목록" });
  const locked = docs.locator('li[data-locked="true"]');
  await expect(locked).toHaveCount(2);
  const promo = locked.nth(0);
  await expect(promo.getByText("연구과제 홍보문", { exact: true })).toBeVisible();
  await expect(promo.getByText("잠김", { exact: true })).toBeVisible();
  await expect(promo.getByText(NOTE)).toBeVisible();
  await expect(promo.getByRole("link")).toHaveCount(0); // [열기] 없음
  await expect(locked.nth(1).getByText("알 수 없는 문서", { exact: true })).toBeVisible();
  await expect(locked.nth(1).getByRole("link")).toHaveCount(0);
  // 다른 기능의 패널은 잠긴 문서를 고를 수 없게 뺀다 — 공유 패널에 [공유·의견] 줄이 없다
  const sharesPanel = page.locator('[data-panel="shares"]');
  await expect(sharesPanel).toBeVisible();
  await expect(sharesPanel).not.toContainText("나중 버전의 문서");
  await expect(sharesPanel).not.toContainText("연구과제 홍보문(시작)");
  await expectNoRunWord(page);
  await expectNoInternalIds(page);
  await shot(page, "2026-12-22-locked-doc-folder");
  for (const width of [390, 360]) {
    await page.setViewportSize({ width, height: 844 });
    await expect(promo.getByText("잠김", { exact: true })).toBeVisible();
    await noOverflow(page);
    if (width === 390) await shot(page, "2026-12-22-locked-doc-folder-390");
  }
  // 지우기 — 한 번 더 묻는다
  await promo.getByRole("button", { name: /잠긴 문서 지우기/ }).click();
  expect(deleteCalls).toBe(0);
  const confirm = promo.getByRole("group", { name: "잠긴 문서 지우기 확인" });
  await expect(confirm).toBeVisible();
  await noOverflow(page);
  await confirm.getByRole("button", { name: "지우기" }).click();
  await expect(locked).toHaveCount(1);
  expect(deleteCalls).toBe(1);
  await page.setViewportSize({ width: 1280, height: 900 });

  // ── 내 과제: 과제에 달리지 않은 잠긴 문서 ──
  await page.goto("/projects");
  const stray = page.getByRole("list", { name: "잠긴 문서 목록" }).getByRole("listitem");
  await expect(stray).toHaveCount(1);
  await expect(stray.getByText("과제에 달리지 않은 잠긴 홍보문")).toBeVisible();
  await expect(stray.getByText("잠김", { exact: true })).toBeVisible();
  await expect(stray.getByRole("link")).toHaveCount(0);
  await expectNoInternalIds(page);
  for (const width of [390, 360]) {
    await page.setViewportSize({ width, height: 844 });
    await expect(stray.getByText("잠김", { exact: true })).toBeVisible();
    await noOverflow(page);
  }
  await page.setViewportSize({ width: 1280, height: 900 });

  // ── 기능 화면을 잠긴 문서 주소로 열면 같은 안내 ──
  await page.goto(`/promo/${LOCKED_ID}`);
  const notice = page.locator('[role="alert"][data-locked="true"]');
  await expect(notice).toBeVisible();
  await expect(notice.getByText("잠긴 문서입니다")).toBeVisible();
  await expect(notice.getByText(NOTE)).toBeVisible();
  await expect(page.getByRole("button", { name: "다시 시도" })).toHaveCount(0);
  await expect(page.getByText("지금은 진행할 수 없습니다")).toHaveCount(0); // 일반 오류 머리말이 아니다
  await expectNoRunWord(page);
  await shot(page, "2026-12-22-locked-doc-feature-screen");
  for (const width of [390, 360]) {
    await page.setViewportSize({ width, height: 844 });
    await expect(notice).toBeVisible();
    await noOverflow(page);
  }
});
