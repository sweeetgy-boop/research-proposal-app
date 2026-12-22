/** 보고서 한글 파일 올리기 (ADR 0110) — 가짜 모드.
 *  앱이 내려 준 연구완료(중간) 보고서 한글 파일(지어낸 값)을 과제 폴더 "보고서 (중간·완료)" 패널에 올린다:
 *  종류를 고르지 않으면 안내 → 파일 올림 → "읽은 칸 n개 · 못 읽은 칸 n개 · 길어서 비운 칸 n개" → 내용 화면(읽은 글이 칸에 들어 있다)
 *  → 한 자씩 쳐도 [저장] 전에는 저장하지 않는다 → 다시 올리기는 덮어쓰기 확인 뒤. 한글 파일이 아니면 까닭을 보인다.
 *  좁은 화면(390·360px)에서 넘치지 않는다. RRA_REPORTS_SHOTS=<폴더> 이면 화면을 캡처한다(docs/history/screens). */
import { expect, test, type Page } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";
import { expectNoRunWord, loginStaff } from "./helpers";
import { expectNoInternalIds } from "./helpers-text";

const SHOTS = process.env.RRA_REPORTS_SHOTS ?? "";
const GOAL = "선로 배수로 막힘을 영상으로 자동 판독한다.";
const VALUES = {
  project_title: "지어낸 배수로 막힘 판독 연구",
  period: "2027. 1. 1. ~ 2027. 12. 31. (12개월)",
  background: ["배수로가 막히면 노반이 젖는다.", "점검은 사람이 걸어서 한다."],
  goal: [GOAL],
  main_content: ["시험 구간 세 곳의 영상을 모았다."],
  results: ["시험 구간에서 막힘 열두 건을 찾았다."],
  outcome_technical: ["판독 규칙을 얻었다."],
  task_type: ["applied"],
};

/** 패널만 찍는다 — 전체 쪽 캡처는 위쪽 고정 막대가 가운데에 겹쳐 찍힌다 */
async function shot(page: Page, name: string) {
  if (!SHOTS) return;
  fs.mkdirSync(SHOTS, { recursive: true });
  await page.getByRole("region", { name: "보고서 (중간·완료)" }).screenshot({ path: path.join(SHOTS, `${name}.png`) });
}

async function noOverflow(page: Page) {
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  expect(overflow, "가로 넘침").toBeLessThanOrEqual(0);
}

async function csrfHeaders(page: Page) {
  const csrf = await page.evaluate(() => sessionStorage.getItem("rra-csrf") ?? "");
  return { "X-RRA-CSRF": csrf };
}

async function newProject(page: Page, title: string): Promise<string> {
  const made = await page.request.post("/v1/projects", { headers: await csrfHeaders(page), data: { title } });
  expect(made.status()).toBe(201);
  return (await made.json()).project.id as string;
}

/** 앱이 내려 주는 별지 제6호 한글 파일 — 다른 과제에 보고서를 만들고 그 한글 파일을 받는다(양식 원본이 있으면 원본을 채운 파일, 없으면 항목 정리본) */
async function appMadeReportFile(page: Page): Promise<Buffer> {
  const pid = await newProject(page, "지어낸 한글 파일 만들기용 과제");
  const doc = await page.request.post(`/v1/projects/${pid}/docs`, {
    headers: await csrfHeaders(page),
    data: { kind: "report", title: "완료 보고서", form_id: "bylaw_annex06", content: { values: VALUES, report_phase: "final" } },
  });
  expect(doc.status()).toBe(201);
  const file = await page.request.get(`/v1/docs/${(await doc.json()).doc.id}/hwpx`);
  expect(file.status()).toBe(200);
  return file.body();
}

async function openPanel(page: Page, pid: string) {
  await page.goto(`/projects/${pid}`);
  await expect(page.getByRole("heading", { name: "보고서 (중간·완료)" })).toBeVisible();
  return page.getByRole("form", { name: "한글 파일 올리기" });
}

test("한글 파일 올리기 → 읽은 칸 표시 → 내용 화면 → 저장, 다시 올리기는 확인 뒤", async ({ page }) => {
  test.setTimeout(120_000);
  await loginStaff(page);
  const hwpx = await appMadeReportFile(page);
  const pid = await newProject(page, "지어낸 보고서 올리기 시험 과제");
  const form = await openPanel(page, pid);

  // 종류를 고르지 않으면 보내지 않는다
  await form.getByLabel("보고서 한글 파일 (HWPX)").setInputFiles({ name: "지어낸_완료보고서.hwpx", mimeType: "application/octet-stream", buffer: hwpx });
  await form.getByRole("button", { name: "한글 파일 올리기" }).click();
  await expect(form.getByRole("alert")).toHaveText("중간 보고서인지 완료 보고서인지 고르십시오.");

  // 한글 파일이 아니면 까닭을 보인다
  await form.getByRole("radio", { name: "중간 보고서" }).check();
  await form.getByLabel("보고서 한글 파일 (HWPX)").setInputFiles({ name: "메모.hwpx", mimeType: "application/octet-stream", buffer: Buffer.from("그냥 글") });
  await form.getByRole("button", { name: "한글 파일 올리기" }).click();
  await expect(form.getByRole("alert").filter({ hasText: "한글(HWPX) 파일만 올릴 수 있습니다" })).toBeVisible();

  // 올림 → 새 보고서 줄에 읽은 결과와 내용 화면
  await form.getByLabel("보고서 한글 파일 (HWPX)").setInputFiles({ name: "지어낸_완료보고서.hwpx", mimeType: "application/octet-stream", buffer: hwpx });
  await form.getByRole("button", { name: "한글 파일 올리기" }).click();
  const list = page.getByRole("list", { name: "붙인 보고서" });
  const result = list.getByTestId("report-upload-result");
  await expect(result).toContainText(/읽은 칸 8개 · 못 읽은 칸 0개 · 길어서 비운 칸 0개/, { timeout: 30_000 });
  await expect(result).toContainText("2. 연구목표");
  await expect(list.getByRole("radio", { name: "중간 보고서" })).toBeChecked(); // 고른 종류 그대로
  const editor = list.getByRole("group", { name: /내용$/ });
  await expect(editor.getByLabel("2. 연구목표")).toHaveValue(GOAL);
  await expect(editor.getByLabel("연구과제명")).toHaveValue(VALUES.project_title);
  await expect(editor.getByLabel("1. 연구배경")).toHaveValue(VALUES.background.join("\n"));
  await expect(list.getByTestId("report-empty")).toHaveCount(0); // 내용 있음 — 홍보문 자료로 쓰인다
  await expectNoRunWord(page);
  await expectNoInternalIds(page);
  await noOverflow(page);
  await shot(page, "reports-upload-result");

  // 한 자씩 쳐도 [저장] 전에는 저장하지 않는다
  let puts = 0;
  page.on("request", (r) => {
    if (r.method() === "PUT" && r.url().includes("/v1/docs/")) puts += 1;
  });
  const changes = editor.getByLabel("4. 계획 대비 변경사항");
  await changes.pressSequentially("시험 구간을 한 곳 더했다.", { delay: 15 });
  expect(puts).toBe(0);
  await editor.getByRole("button", { name: "저장" }).click();
  await expect(editor).toHaveCount(0);
  expect(puts).toBe(1);

  // 다시 올리기 — 적힌 내용이 있으니 확인을 받는다
  await list.getByRole("button", { name: /한글 파일 다시 올리기/ }).click();
  const again = list.getByRole("form", { name: /한글 파일 다시 올리기/ });
  await again.getByLabel("보고서 한글 파일 (HWPX)").setInputFiles({ name: "지어낸_완료보고서.hwpx", mimeType: "application/octet-stream", buffer: hwpx });
  await again.getByRole("button", { name: "올리기" }).click();
  const ask = again.getByRole("alertdialog", { name: "덮어쓰기 확인" });
  await expect(ask).toContainText("모두 바뀝니다");
  await ask.getByRole("button", { name: "파일 내용으로 바꾸기" }).click();
  await expect(again).toHaveCount(0, { timeout: 30_000 });
  await list.getByRole("button", { name: /내용 넣기·고치기/ }).click();
  await expect(list.getByRole("group", { name: /내용$/ }).getByLabel("4. 계획 대비 변경사항")).toHaveValue(""); // 파일의 값으로 바뀌었다
  await expectNoRunWord(page);
  await expectNoInternalIds(page);
});

for (const width of [390, 360]) {
  test(`좁은 화면(${width}px) — 올리기와 결과가 넘치지 않는다`, async ({ page }) => {
    test.setTimeout(120_000);
    await page.setViewportSize({ width, height: 800 });
    await loginStaff(page);
    const hwpx = await appMadeReportFile(page);
    const pid = await newProject(page, `지어낸 좁은 화면 ${width} 시험 과제`);
    const form = await openPanel(page, pid);
    await noOverflow(page);
    await form.getByRole("radio", { name: "완료 보고서" }).check();
    await form.getByLabel("보고서 한글 파일 (HWPX)").setInputFiles({ name: "지어낸_완료보고서.hwpx", mimeType: "application/octet-stream", buffer: hwpx });
    await form.getByRole("button", { name: "한글 파일 올리기" }).click();
    const list = page.getByRole("list", { name: "붙인 보고서" });
    await expect(list.getByTestId("report-upload-result")).toContainText("읽은 칸 8개", { timeout: 30_000 });
    await expect(list.getByRole("group", { name: /내용$/ })).toBeVisible();
    await noOverflow(page);
    await expectNoRunWord(page);
    await expectNoInternalIds(page);
    if (width === 390) await shot(page, "reports-upload-390");
  });
}
