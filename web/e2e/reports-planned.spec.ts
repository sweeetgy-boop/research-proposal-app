/** 보고서 패널의 "계획했던 성과"와 분야 칸 (ADR 0124) — 가짜 모드.
 *  - 예상 성과(안)에서 고르기 전에는 구획이 없다 → 골라 저장하면 새로 고치지 않아도 보고서 패널에 묶음으로 뜬다
 *  - 분야를 확인하면 빈 보고서의 분야 칸에 골라진 것으로 보이고, 저장하면 들어간다. 보고서에서 바꿔도 과제의 분야는 그대로
 *  - 고친 보고서와 한글 파일의 값에 계획 글이 없다, 390·360px 넘침 없음, 접근성 위반 없음
 *  RRA_REPORTS_SHOTS=<폴더> 이면 화면을 캡처한다(docs/history/screens). */
import { expect, test, type Page } from "@playwright/test";
import { createRequire } from "node:module";
import path from "node:path";
import { expectNoRunWord, loginStaff } from "./helpers";
import { expectNoInternalIds } from "./helpers-text";

const SHOTS = process.env.RRA_REPORTS_SHOTS ?? "";

// axe-core 를 페이지에 넣으려면 CSP(script-src 'self') 를 이 시험에서만 비켜 간다 — 앱 코드는 그대로
test.use({ bypassCSP: true });
const AXE = createRequire(import.meta.url).resolve("axe-core/axe.min.js");
async function axe(page: Page, selector: string) {
  await page.addScriptTag({ path: AXE });
  const found = await page.locator(selector).evaluate(async (el) => {
    const w = window as unknown as { axe: { run: (c: Element) => Promise<{ violations: { id: string; nodes: { html: string }[] }[] }> } };
    return (await w.axe.run(el)).violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.html).join(" | ")}`);
  });
  expect(found).toEqual([]);
}
/** 예상 성과(안)이 있는 과제 — 제안서를 만들지 않는다(시험 사번이 함께 쓰는 하루 생성 상한을 쓰지 않으려고) */
async function projectWithOutcomes(page: Page): Promise<{ id: string; outcomes: string }> {
  const headers = { "X-RRA-CSRF": await page.evaluate(() => sessionStorage.getItem("rra-csrf") ?? "") };
  const made = await page.request.post("/v1/projects", { headers, data: { title: "지어낸 궤도 검측 과제" } });
  expect(made.status()).toBe(201);
  const id = ((await made.json()) as { project: { id: string } }).project.id;
  const idea = {
    title_hint: "지어낸 궤도 검측 이력 관리 연구",
    current_state: "궤도 검측 결과가 흩어져 있어 이력을 견주기 어렵다.",
    root_cause: "검측 자료의 양식이 서로 다르다.",
    limitation: "지금은 사람이 손으로 옮겨 적는다.",
    goal: "궤도 검측 이력을 모아 보여 주는 장치와 매뉴얼을 만든다.",
  };
  const doc = await page.request.post("/v1/outcomes/ai/suggest", { headers, data: { idea, project_id: id } });
  expect(doc.status(), await doc.text()).toBe(201);
  return { id, outcomes: ((await doc.json()) as { outcomes: { doc_id: string } }).outcomes.doc_id };
}
async function checkNarrow(page: Page) {
  for (const width of [390, 360]) {
    await page.setViewportSize({ width, height: 800 });
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    expect(overflow, `가로 넘침 ${width}px`).toBeLessThanOrEqual(0);
  }
}

test("고른 예상 성과가 참고로 보이고 확인한 분야가 빈칸에 채워진다", async ({ page }) => {
  test.setTimeout(180_000);
  await loginStaff(page);
  const made = await projectWithOutcomes(page);
  await page.goto(`/projects/${made.id}`);
  const reports = page.locator('[data-panel="reports"]');
  const card = page.getByTestId("outcomes-card");
  await expect(reports.getByRole("heading", { name: "보고서 (중간·완료)" })).toBeVisible();
  await expect(reports.getByTestId("planned-outcomes")).toHaveCount(0); // 아직 고른 것이 없다

  // 예상 성과(안) 문서에서 특허·매뉴얼을 고르고 분야를 확인한다
  await page.getByRole("link", { name: /^예상 성과\(안\) 열기/ }).click();
  await expect(card).toBeVisible();
  const titles: string[] = [];
  for (const kind of ["patent", "manual"]) {
    const row = card.getByTestId(`outcomes-${kind}`).getByTestId("outcome-row").first();
    await row.getByRole("checkbox").check();
    const label = (await row.getByRole("checkbox").getAttribute("aria-label")) ?? (await row.innerText());
    titles.push(/「(.+?)」/.exec(label)![1]!);
  }
  await card.getByRole("button", { name: "고른 것 저장" }).click();
  await expect(page.getByText("고른 예상 성과(안)를 저장했습니다.").first()).toBeVisible();
  await card.getByTestId("outcomes-field").getByRole("button", { name: "기술" }).click();
  await expect(card.getByTestId("outcomes-field")).toContainText("과제의 분야: 기술");
  await page.getByRole("link", { name: "과제 폴더", exact: true }).click(); // 새로 고치지 않고 돌아온다
  const planned = reports.getByRole("region", { name: "계획했던 성과" });
  await expect(planned).toContainText("계획일 뿐 실적이 아닙니다");
  await expect(planned.getByRole("term")).toHaveText(["지식재산권", "기타성과"]);
  for (const title of titles) await expect(planned).toContainText(title);
  await expect(planned.getByRole("button")).toHaveCount(0);

  // 빈 보고서를 붙이면 분야가 골라진 것으로 보인다
  const attach = reports.getByRole("form", { name: "보고서 붙이기" });
  await attach.getByRole("radio", { name: "완료 보고서" }).check();
  await attach.getByRole("button", { name: "보고서 붙이기" }).click();
  const list = reports.getByRole("list", { name: "붙인 보고서" });
  await expect(list.getByTestId("report-field-filled")).toContainText("과제에서 확인한 분야(기술)로 채워 나갑니다");
  await list.getByRole("button", { name: "완료 보고서 내용 넣기·고치기" }).click();
  const editor = list.getByRole("group", { name: "완료 보고서 내용" });
  const field = editor.getByRole("group", { name: "분야", exact: true });
  await expect(field.getByRole("radio", { name: "기술" })).toBeChecked();
  await expect(editor.getByTestId("planned-hint")).toHaveCount(2);
  await expect(editor.getByTestId("report-saves-field")).toHaveText("분야(기술)도 함께 저장됩니다.");
  await expect(editor.getByLabel("6. 기타성과")).toHaveValue("");
  await editor.getByLabel("2. 연구목표").pressSequentially("지어낸 목표를 직접 적는다.");
  await expectNoRunWord(page);
  await expectNoInternalIds(page);
  await axe(page, '[data-panel="reports"]');
  await checkNarrow(page);
  await axe(page, '[data-panel="reports"]');
  if (SHOTS) {
    await page.setViewportSize({ width: 390, height: 9000 });
    // 계획했던 성과 구획부터 분야 칸까지, 그리고 아래의 [저장] 줄은 따로 확인한다
    const from = (await reports.boundingBox())!;
    const to = (await field.boundingBox())!;
    await page.screenshot({ path: path.join(SHOTS, "reports-planned-390.png"), clip: { ...from, height: to.y + to.height + 90 - from.y } });
  }
  await page.setViewportSize({ width: 1280, height: 800 });
  if (SHOTS) {
    await page.setViewportSize({ width: 1280, height: 9000 }); // 위쪽 고정 막대가 조각을 가리지 않게
    const box = (await reports.boundingBox())!;
    await page.screenshot({ path: path.join(SHOTS, "reports-planned.png"), clip: { ...box, height: Math.min(box.height, 900) } });
    await page.setViewportSize({ width: 1280, height: 800 });
  }
  const put = page.waitForResponse((r) => r.request().method() === "PUT" && r.url().includes("/v1/docs/"));
  await editor.getByRole("button", { name: "저장", exact: true }).click();
  const doc = ((await (await put).json()) as { doc: { id: string; content: { values: Record<string, unknown> } } }).doc;
  expect(doc.content.values.field).toEqual(["technology"]);
  for (const title of titles) expect(JSON.stringify(doc.content)).not.toContain(title);
  await expect(editor).toHaveCount(0);
  await expect(list.getByTestId("report-field-filled")).toHaveCount(0); // 이제 저장된 값이 있다

  // 보고서에서 분야를 바꿔도 과제의 분야는 그대로
  await list.getByRole("button", { name: "완료 보고서 내용 넣기·고치기" }).click();
  await field.getByRole("radio", { name: "경영" }).check();
  await editor.getByRole("button", { name: "저장", exact: true }).click();
  await expect(editor).toHaveCount(0);
  await page.goto(`/outcomes/${made.outcomes}`);
  await expect(card.getByTestId("outcomes-field")).toContainText("과제의 분야: 기술");
  await page.goto(`/projects/${made.id}`);
  await expect(planned).toContainText(titles[0]!);
  await list.getByRole("button", { name: "완료 보고서 내용 넣기·고치기" }).click();
  await expect(field.getByRole("radio", { name: "경영" })).toBeChecked();
});

test("예상 성과를 불러오지 못해도 보고서 패널은 뜬다", async ({ page }) => {
  test.setTimeout(120_000);
  await loginStaff(page);
  const made = await projectWithOutcomes(page);
  await page.route("**/v1/reports/projects/*/planned", (route) =>
    route.fulfill({ status: 500, contentType: "application/problem+json", body: JSON.stringify({ title: "오류", status: 500, detail: "잠시 뒤 다시" }) }),
  );
  await page.goto(`/projects/${made.id}`);
  const reports = page.locator('[data-panel="reports"]');
  await expect(reports.getByRole("form", { name: "보고서 붙이기" })).toBeVisible();
  await expect(reports.getByTestId("planned-failed")).toBeVisible({ timeout: 30_000 });
  await page.unrouteAll();
  await reports.getByRole("button", { name: "다시 불러오기" }).click();
  await expect(reports.getByTestId("planned-failed")).toHaveCount(0);
});
