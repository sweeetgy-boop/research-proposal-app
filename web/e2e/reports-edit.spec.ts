/** 읽어 들인 보고서의 선택 칸·표를 화면에서 고친다 (ADR 0114) — 가짜 모드.
 *  앱이 내려 준 연구완료(중간) 보고서 한글 파일(지어낸 값: 선택 칸·표 포함)을 올린다 → [내용 넣기·고치기]에 선택 칸·표가 읽힌 값으로 뜬다
 *  → 선택을 바꾸고 표 한 칸을 한 자씩 쳐서 고친다(치는 동안 저장하지 않는다) → [저장] 한 번 → 새로 열어도 그대로 → 한글 파일 내려받기 200.
 *  좁은 화면(390px)에서 표는 줄마다 카드이고 가로로 넘치지 않는다. RRA_REPORTS_SHOTS=<폴더> 이면 화면을 캡처한다(docs/history/screens). */
import { expect, test, type Locator, type Page } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";
import { expectNoRunWord, loginStaff } from "./helpers";
import { expectNoInternalIds } from "./helpers-text";

const SHOTS = process.env.RRA_REPORTS_SHOTS ?? "";
const PAPER = "지어낸 배수로 판독 논문";
const VALUES = {
  field: ["technology"],
  category: ["regular"],
  project_title: "지어낸 배수로 막힘 판독 연구",
  period: "2027. 1. 1. ~ 2027. 12. 31. (12개월)",
  conduct_method: ["self", "advisory"],
  background: ["배수로가 막히면 노반이 젖는다."],
  goal: ["선로 배수로 막힘을 영상으로 자동 판독한다."],
  main_content: ["시험 구간 세 곳의 영상을 모았다."],
  results: ["시험 구간에서 막힘 열두 건을 찾았다."],
  task_type: ["applied"],
  utilization_methods: ["facility_method", "manual"],
  intellectual_property: [{ kind: "출원", type: "특허", title: "지어낸 판독 장치" }],
  papers: [
    { kind: "국내", title: PAPER, journal: "지어낸 학술지" },
    { kind: "국외", title: "지어낸 둘째 논문" },
  ],
};

/** 내용 화면만 찍는다 — 화면을 잠깐 길게 늘려 한 번에 찍는다(굴리며 찍으면 위쪽 고정 막대가 가운데에 겹쳐 찍힌다) */
async function shot(page: Page, target: Locator, name: string) {
  if (!SHOTS) return;
  fs.mkdirSync(SHOTS, { recursive: true });
  const size = page.viewportSize()!;
  const box = await target.boundingBox();
  await page.setViewportSize({ width: size.width, height: Math.ceil((box?.height ?? 0) + 2000) });
  await target.screenshot({ path: path.join(SHOTS, `${name}.png`) });
  await page.setViewportSize(size);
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

/** 앱이 내려 주는 별지 제6호 한글 파일(선택 칸·표가 채워진 것) — 다른 과제에 보고서를 만들고 그 한글 파일을 받는다 */
async function appMadeReportFile(page: Page, values: Record<string, unknown> = VALUES): Promise<Buffer> {
  const pid = await newProject(page, "지어낸 한글 파일 만들기용 과제");
  const doc = await page.request.post(`/v1/projects/${pid}/docs`, {
    headers: await csrfHeaders(page),
    data: { kind: "report", title: "완료 보고서", form_id: "bylaw_annex06", content: { values, report_phase: "final" } },
  });
  expect(doc.status()).toBe(201);
  const file = await page.request.get(`/v1/docs/${(await doc.json()).doc.id}/hwpx`);
  expect(file.status()).toBe(200);
  return file.body();
}

async function uploadTo(page: Page, pid: string, hwpx: Buffer) {
  await page.goto(`/projects/${pid}`);
  await expect(page.getByRole("heading", { name: "보고서 (중간·완료)" })).toBeVisible();
  const form = page.getByRole("form", { name: "한글 파일 올리기" });
  await form.getByRole("radio", { name: "완료 보고서" }).check();
  await form.getByLabel("보고서 한글 파일 (HWPX)").setInputFiles({ name: "지어낸_완료보고서.hwpx", mimeType: "application/octet-stream", buffer: hwpx });
  await form.getByRole("button", { name: "한글 파일 올리기" }).click();
  const list = page.getByRole("list", { name: "붙인 보고서" });
  await expect(list.getByTestId("report-upload-result")).toContainText(/읽은 칸 \d+개 · 못 읽은 칸 0개/, { timeout: 30_000 });
  return list;
}

const editorOf = (list: Locator) => list.getByRole("group", { name: /내용$/ });
const paperRow = (editor: Locator, n: number) => editor.getByRole("group", { name: `3. 참여연구원 연구논문 실적 ${n}번째 줄` });

test("올린 보고서의 선택 칸·표가 읽힌 값으로 뜨고, 고쳐 저장하면 남고, 한글 파일로 내려받는다", async ({ page }) => {
  test.setTimeout(120_000);
  await loginStaff(page);
  const hwpx = await appMadeReportFile(page);
  const pid = await newProject(page, "지어낸 보고서 고치기 시험 과제");
  const list = await uploadTo(page, pid, hwpx);
  const editor = editorOf(list);

  // 선택 칸·표가 읽힌 값으로 — 서식 순서대로 글 칸 사이에
  const field = editor.getByRole("group", { name: "분야", exact: true });
  await expect(field.getByRole("radio", { name: "기술" })).toBeChecked();
  await expect(editor.getByRole("group", { name: "과제구분" }).getByRole("radio", { name: "기본" })).toBeChecked();
  const conduct = editor.getByRole("group", { name: /^연구수행방법/ });
  await expect(conduct.getByRole("checkbox", { name: "자체수행" })).toBeChecked();
  await expect(conduct.getByRole("checkbox", { name: "일부 자문" })).toBeChecked();
  await expect(conduct.getByRole("checkbox", { name: "일부 용역" })).not.toBeChecked();
  await expect(editor.getByRole("group", { name: "과제유형" }).getByRole("radio", { name: "응용연구" })).toBeChecked();
  await expect(paperRow(editor, 1).getByLabel("논문명")).toHaveValue(PAPER);
  await expect(paperRow(editor, 2).getByLabel("논문명")).toHaveValue("지어낸 둘째 논문");
  await expect(editor.getByRole("group", { name: "1. 지식재산권 1번째 줄" }).getByLabel("명칭")).toHaveValue("지어낸 판독 장치");
  await expect(editor.getByLabel("연구과제명")).toHaveValue(VALUES.project_title);
  await expect(editor.getByRole("heading", { name: "Ⅲ. 연구개발 성과창출 노력" })).toBeVisible();
  // 서식 순서 그대로 — 같은 묶음 이름이 떨어져 두 번 나오면 머리글도 두 번(8번 항목은 7번 묶음 뒤에 있다)
  await expect(editor.getByRole("heading", { name: "Ⅱ. 연구개발 주요내용" })).toHaveCount(2);
  const order = await editor.getByRole("heading").allTextContents();
  expect(order).toEqual(["Ⅰ. 과제 일반정보", "Ⅱ. 연구개발 주요내용", "6. 연구개발 성과", "7. 활용계획", "Ⅱ. 연구개발 주요내용", "Ⅲ. 연구개발 성과창출 노력"]);
  await expectNoRunWord(page);
  await expectNoInternalIds(page);
  await noOverflow(page);

  // 선택을 바꾸고 표 한 칸을 한 자씩 쳐서 고친다 — [저장] 전에는 저장하지 않는다
  let puts = 0;
  page.on("request", (r) => {
    if (r.method() === "PUT" && r.url().includes("/v1/docs/")) puts += 1;
  });
  await field.getByRole("radio", { name: "경영" }).check();
  await editor.getByRole("group", { name: "과제구분" }).getByRole("radio", { name: "고르지 않음" }).check();
  await conduct.getByRole("checkbox", { name: "일부 자문" }).uncheck();
  await conduct.getByRole("checkbox", { name: "일부 용역" }).check();
  const journal = paperRow(editor, 2).getByLabel("학술지명");
  await journal.pressSequentially("지어낸 국외 학술지", { delay: 15 });
  await paperRow(editor, 1).getByRole("button", { name: /1번째 줄 지우기/ }).click();
  await expect(paperRow(editor, 1).getByLabel("논문명")).toHaveValue("지어낸 둘째 논문");
  // 지운 뒤 포커스는 지운 자리에 올라온 줄의 첫 칸에 — 연달아 눌러도 다음 줄이 지워지지 않는다
  await expect(paperRow(editor, 1).getByLabel("종류")).toBeFocused();
  await editor.getByRole("button", { name: "4. 연구성과 홍보 실적 줄 더하기" }).click();
  await editor.getByRole("group", { name: "4. 연구성과 홍보 실적 1번째 줄" }).getByLabel("홍보매체명").pressSequentially("지어낸 소식지", { delay: 15 });
  expect(puts).toBe(0);
  await shot(page, editor, "reports-edit");
  await editor.getByRole("button", { name: "저장" }).click();
  await expect(editor).toHaveCount(0);
  expect(puts).toBe(1);

  // 새로 열어도 그대로
  await page.reload();
  const again = page.getByRole("list", { name: "붙인 보고서" });
  await again.getByRole("button", { name: /내용 넣기·고치기/ }).click();
  const reopened = editorOf(again);
  await expect(reopened.getByRole("group", { name: "분야", exact: true }).getByRole("radio", { name: "경영" })).toBeChecked();
  await expect(reopened.getByRole("group", { name: "과제구분" }).getByRole("radio", { name: "고르지 않음" })).toBeChecked();
  const conduct2 = reopened.getByRole("group", { name: /^연구수행방법/ });
  await expect(conduct2.getByRole("checkbox", { name: "일부 자문" })).not.toBeChecked();
  await expect(conduct2.getByRole("checkbox", { name: "일부 용역" })).toBeChecked();
  await expect(paperRow(reopened, 1).getByLabel("논문명")).toHaveValue("지어낸 둘째 논문");
  await expect(paperRow(reopened, 1).getByLabel("학술지명")).toHaveValue("지어낸 국외 학술지");
  await expect(paperRow(reopened, 2)).toHaveCount(0);
  await expect(reopened.getByRole("group", { name: "4. 연구성과 홍보 실적 1번째 줄" }).getByLabel("홍보매체명")).toHaveValue("지어낸 소식지");
  await expect(reopened.getByLabel("연구과제명")).toHaveValue(VALUES.project_title); // 글 칸은 그대로

  // 고친 값으로 한글 파일 내려받기
  const project = await (await page.request.get(`/v1/projects/${pid}`)).json();
  const docId = (project.project.documents as { doc_id: string; kind: string }[]).find((d) => d.kind === "report")!.doc_id;
  const saved = (await (await page.request.get(`/v1/docs/${docId}`)).json()).doc;
  expect(saved.version).toBe(2);
  expect(saved.content.values.field).toEqual(["management"]);
  expect(saved.content.values.category).toEqual([]);
  expect(saved.content.values.conduct_method).toEqual(["self", "outsourcing"]);
  expect(saved.content.values.papers).toEqual([{ kind: "국외", title: "지어낸 둘째 논문", journal: "지어낸 국외 학술지" }]);
  expect(saved.content.values.promotion).toEqual([{ media: "지어낸 소식지" }]);
  const file = await page.request.get(`/v1/docs/${docId}/hwpx`);
  expect(file.status()).toBe(200);
  expect((await file.body()).length).toBeGreaterThan(1000);
  await expectNoRunWord(page);
  await expectNoInternalIds(page);
});

test("좁은 화면(390px) — 표는 줄마다 카드이고 넘치지 않는다, 한 자씩 쳐서 고친다", async ({ page }) => {
  test.setTimeout(120_000);
  await page.setViewportSize({ width: 390, height: 800 });
  await loginStaff(page);
  const hwpx = await appMadeReportFile(page);
  const pid = await newProject(page, "지어낸 좁은 화면 고치기 시험 과제");
  const list = await uploadTo(page, pid, hwpx);
  const editor = editorOf(list);
  await expect(paperRow(editor, 1).getByLabel("논문명")).toHaveValue(PAPER);
  await noOverflow(page);
  // 카드: 한 줄의 칸들이 세로로 쌓인다(칸 이름이 칸 위에 있다)
  const row = paperRow(editor, 1);
  const first = await row.getByLabel("종류").boundingBox();
  const second = await row.getByLabel("논문명").boundingBox();
  expect(first && second && second.y > first.y + first.height - 1).toBeTruthy();
  expect(first && first.width > 250).toBeTruthy(); // 칸이 카드 폭을 다 쓴다
  expect(await editor.locator("table").count()).toBe(0);
  await row.getByLabel("주저자명").pressSequentially("지어낸 저자", { delay: 15 });
  await editor.getByRole("group", { name: "분야", exact: true }).getByRole("radio", { name: "경영" }).check();
  await noOverflow(page);
  await shot(page, editor, "reports-edit-390");
  await editor.getByRole("button", { name: "저장" }).click();
  await expect(editor).toHaveCount(0);
  await list.getByRole("button", { name: /내용 넣기·고치기/ }).click();
  await expect(paperRow(editorOf(list), 1).getByLabel("주저자명")).toHaveValue("지어낸 저자");
  await noOverflow(page);
  await expectNoRunWord(page);
  await expectNoInternalIds(page);
});

test("다른 창에서 먼저 저장했으면 최신 내용에 내 고침만 얹어 다시 저장한다", async ({ page }) => {
  test.setTimeout(120_000);
  await loginStaff(page);
  const hwpx = await appMadeReportFile(page);
  const pid = await newProject(page, "지어낸 저장 충돌 시험 과제");
  const list = await uploadTo(page, pid, hwpx);
  const editor = editorOf(list);
  await editor.getByRole("group", { name: "분야", exact: true }).getByRole("radio", { name: "경영" }).check();
  await paperRow(editor, 2).getByLabel("학술지명").pressSequentially("지어낸 국외 학술지", { delay: 15 });

  // 다른 창이 먼저 저장한다(연구목표를 바꿈) — 내 화면은 옛 버전을 보고 있다
  const project = await (await page.request.get(`/v1/projects/${pid}`)).json();
  const docId = (project.project.documents as { doc_id: string; kind: string }[]).find((d) => d.kind === "report")!.doc_id;
  const before = (await (await page.request.get(`/v1/docs/${docId}`)).json()).doc;
  const other = await page.request.put(`/v1/docs/${docId}`, {
    headers: await csrfHeaders(page),
    data: { base_version: before.version, content: { ...before.content, values: { ...before.content.values, goal: ["다른 창에서 고친 목표."] } } },
  });
  expect(other.status()).toBe(200);

  await editor.getByRole("button", { name: "저장" }).click();
  const conflict = editor.getByRole("group", { name: "저장 충돌" });
  await expect(conflict).toContainText("내가 고친 칸 2개만 최신 내용 위에 얹어 다시 저장할 수 있습니다.");
  await expect(conflict).toContainText("다른 창에서 같은 칸을 고쳤다면 내 값으로 바뀝니다(표는 표 전체가 한 칸입니다).");
  await expect(conflict).toContainText("내가 고친 칸: '분야' · '3. 참여연구원 연구논문 실적'");
  await expect(paperRow(editor, 2).getByLabel("학술지명")).toHaveValue("지어낸 국외 학술지"); // 고친 것이 남아 있다
  await expectNoRunWord(page);
  await expectNoInternalIds(page);
  await conflict.getByRole("button", { name: "최신 내용에 내 고침을 얹어 다시 저장" }).click();
  await expect(editor).toHaveCount(0);
  const saved = (await (await page.request.get(`/v1/docs/${docId}`)).json()).doc;
  expect(saved.version).toBe(before.version + 2);
  expect(saved.content.values.goal).toEqual(["다른 창에서 고친 목표."]); // 다른 창의 고침은 그대로
  expect(saved.content.values.field).toEqual(["management"]); // 내 고침이 얹혔다
  expect(saved.content.values.papers[1].journal).toBe("지어낸 국외 학술지");
});

test("좁은 화면(390px) — 줄이 많은 표에서 줄을 지워도 화면이 표 끝으로 튀지 않는다", async ({ page }) => {
  test.setTimeout(120_000);
  await page.setViewportSize({ width: 390, height: 800 });
  await loginStaff(page);
  const papers = Array.from({ length: 6 }, (_, n) => ({ kind: "국내", title: `지어낸 논문 ${n + 1}`, journal: "지어낸 학술지" }));
  const hwpx = await appMadeReportFile(page, { ...VALUES, papers });
  const pid = await newProject(page, "지어낸 줄 지우기 시험 과제");
  const list = await uploadTo(page, pid, hwpx);
  const editor = editorOf(list);
  await expect(paperRow(editor, 6).getByLabel("논문명")).toHaveValue("지어낸 논문 6");
  const remove = paperRow(editor, 2).getByRole("button", { name: /2번째 줄 지우기/ });
  await remove.scrollIntoViewIfNeeded();
  const rowHeight = (await paperRow(editor, 2).boundingBox())!.height;
  const before = await page.evaluate(() => window.scrollY);
  await remove.click();
  await expect(paperRow(editor, 6)).toHaveCount(0);
  await expect(paperRow(editor, 2).getByLabel("논문명")).toHaveValue("지어낸 논문 3"); // 지운 자리에 다음 줄이 올라왔다
  await expect(paperRow(editor, 2).getByLabel("종류")).toBeFocused();
  const moved = Math.abs((await page.evaluate(() => window.scrollY)) - before);
  expect(moved, "줄을 지운 뒤 화면이 움직인 거리").toBeLessThanOrEqual(rowHeight + 40); // 한 줄 높이 안팎 — 표 끝(2,000px 아래)으로 가지 않는다
  // 이어서 같은 자리의 줄을 또 지워도 같다
  const again = paperRow(editor, 2).getByRole("button", { name: /2번째 줄 지우기/ });
  await again.scrollIntoViewIfNeeded();
  const before2 = await page.evaluate(() => window.scrollY);
  await again.click();
  await expect(paperRow(editor, 2).getByLabel("논문명")).toHaveValue("지어낸 논문 4");
  expect(Math.abs((await page.evaluate(() => window.scrollY)) - before2)).toBeLessThanOrEqual(rowHeight + 40);
  await noOverflow(page);
});
