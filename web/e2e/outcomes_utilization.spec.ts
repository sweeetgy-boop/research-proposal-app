/** 고른 예상 성과(안) → 실용화 계획 체크·본문 (ADR 0123) — 가짜 모드.
 *  - 제안서: 과제 폴더에서 받기·고르기·저장 → 체크 제안(미리 체크되지 않음) → 고른 것만 체크 → 본문에 넣기 → 최종 검토 →
 *    ⑥ 에서 AI 제안은 글로만, 내려받은 한글 파일의 체크 칸은 직접 고른 것뿐
 *  - 하나도 체크하지 않으면 ⑥ 에서 한 번 알리고 막지 않는다, 파일의 가~차는 모두 빈칸
 *  - 연구계획서: 체크 제안 → 체크 칸에 보임 → 직접 풀고 "차"를 체크해 저장
 *  - ⑥ 에서 고르는 사이 다른 창에서 저장한 체크는 남고 알린다
 *  - 파일을 만드는 동안 바꾼 체크는 화면에 남고, 다시 내려받으면 들어간다
 *  - 공유받은 사람의 예상 성과 화면에는 고른 것만 보인다
 *  - 390·360px 에서 넘치지 않고 접근성 위반이 없다
 *  RRA_OUTCOMES_SHOTS=<폴더> 이면 화면을 캡처한다. */
import { expect, test, type Page } from "@playwright/test";
import { execFileSync } from "node:child_process";
import { createRequire } from "node:module";
import path from "node:path";
import { createRun, expectNoRunWord, loginStaff, waitFiguresDone } from "./helpers";
import { expectNoInternalIds } from "./helpers-text";

// 첫 시험 사번은 하루 생성 상한(20건)을 다른 spec 이 거의 다 쓴다
const STAFF = "E2E-0002";
const SHOTS = process.env.RRA_OUTCOMES_SHOTS ?? "";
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
async function checkNarrow(page: Page) {
  for (const width of [390, 360]) {
    await page.setViewportSize({ width, height: 800 });
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    expect(overflow, `가로 넘침 ${width}px`).toBeLessThanOrEqual(0);
  }
  await page.setViewportSize({ width: 1280, height: 720 });
}

/** 내려받은 한글 파일의 글 — 문단·줄바꿈마다 한 줄 */
function hwpxLines(file: string): string[] {
  const xml = execFileSync("unzip", ["-p", file, "Contents/section0.xml"], { maxBuffer: 64 * 1024 * 1024 }).toString("utf8");
  return xml
    .replaceAll("<hp:lineBreak/>", "\n")
    .split("</hp:p>")
    .flatMap((p) => [...p.matchAll(/<hp:t>(.*?)<\/hp:t>/gs)].map((m) => m[1]!.replace(/<[^>]+>/g, " ")).join("").split("\n"));
}
const ITEMS: Record<string, string> = {
  가: "주요업무계획 반영",
  나: "제도(규정 및 업무처리 기준 등)",
  다: "경영의사결정 근거자료 활용",
  라: "외부기관 협상 근거자료 활용",
  마: "운영방법 개선",
  바: "기존 시설물의 개량 또는 대체",
  사: "컴퓨터 프로그램의 개발 및 제공",
  아: "매뉴얼 작성 및 배포",
  자: "자. 기타",
  차: "실용화계획 있음",
};
/** 체크된 실용화 계획 항목의 머리 글자. 열 항목이 모두 한 번씩 읽히지 않으면 실패한다(읽지 못한 것을 "체크 없음"으로
 *  보지 않게) */
function checkedItems(file: string): string[] {
  // 정리본은 한 줄에 "□ 가. …   ■ 나. …", 양식 원본은 줄마다 "가. …(  ○  )"
  const rows = hwpxLines(file).flatMap((l) => l.split(/(?=[□■] )/));
  return Object.entries(ITEMS)
    .filter(([k, label]) => {
      const found = rows.filter((l) => l.includes(label));
      expect(found, `${k}. ${label}`).toHaveLength(1);
      return /[■○●☑]/.test(found[0]!);
    })
    .map(([k]) => k);
}

async function projectOf(page: Page, runId: string) {
  const r = await page.request.get(`/v1/runs/${runId}/project`);
  return ((await r.json()) as { project: { id: string } }).project.id;
}

async function finalReview(page: Page, runId: string) {
  await waitFiguresDone(page, runId);
  const csrf = await page.evaluate(() => sessionStorage.getItem("rra-csrf") ?? "");
  const r = await page.request.post(`/v1/runs/${runId}/final-review`, { headers: { "X-RRA-CSRF": csrf }, data: {} });
  expect(r.status(), await r.text()).toBe(202);
  await expect
    .poll(async () => ((await (await page.request.get(`/v1/runs/${runId}`)).json()) as { status: string }).status, { timeout: 60_000 })
    .toBe("final_reviewed");
}

async function download(page: Page, name: string): Promise<string> {
  const wait = page.waitForEvent("download");
  await page.getByRole("button", { name: "HWPX 내려받기" }).click();
  const go = page.getByRole("button", { name: "그대로 진행" }); // 확인 전 그림이 있으면 한 번 더 묻는다
  await go.click({ timeout: 5_000 }).catch(() => undefined);
  const file = test.info().outputPath(name);
  await (await wait).saveAs(file);
  return file;
}

test("제안서 — 고른 성과로 체크하고 본문에 넣어 마무리한 파일까지", async ({ page }) => {
  test.setTimeout(240_000);
  await loginStaff(page, STAFF);
  const runId = await createRun(page);
  await waitFiguresDone(page, runId);
  const projectId = await projectOf(page, runId);
  await page.goto(`/projects/${projectId}`);
  const panel = page.locator('[data-panel="outcomes"]');
  await panel.getByRole("button", { name: "예상 성과(안) 받기" }).click();
  const manual = panel.getByTestId("outcomes-manual").getByTestId("outcome-row").first();
  await expect(manual).toBeVisible({ timeout: 60_000 });
  const checks = panel.getByTestId("checks-proposal");
  await expect(checks.getByTestId("checks-empty")).toBeVisible();
  await manual.getByRole("checkbox").check();
  await expect(checks.getByTestId("checks-blocked")).toContainText("먼저 저장");
  await panel.getByRole("button", { name: "고른 것 저장" }).click();

  const item = checks.getByRole("checkbox", { name: /아\. 매뉴얼 작성/ });
  await expect(item).toBeEnabled();
  await expect(item).not.toBeChecked();
  await expect(checks).toContainText("제안한 까닭: 매뉴얼·지침 「");
  await expect(checks).not.toContainText("실용화계획 있음");
  await item.check();
  await checks.getByRole("button", { name: "고른 항목 체크하기" }).click();
  await expect(checks).toContainText("(체크됨)");
  const put = checks.getByRole("button", { name: "제안서 기대효과·활용계획에 넣기" });
  await put.click();
  await expect(checks.getByTestId("body-note")).toContainText("이미 제안서에 들어 있습니다");
  await expect(put).toBeDisabled();
  await expectNoRunWord(page);
  await expectNoInternalIds(page);
  if (SHOTS) {
    await page.setViewportSize({ width: 1280, height: 4200 });
    await checks.screenshot({ path: path.join(SHOTS, "outcomes-utilization-checks.png") });
  }
  await checkNarrow(page);
  await axe(page, '[data-panel="outcomes"]');

  await finalReview(page, runId);
  await page.goto(`/runs/${runId}/finalize`);
  const form = page.locator("form");
  await expect(form.getByRole("checkbox", { name: /^아\. 매뉴얼/ }).first()).toBeChecked();
  await expect(form.getByRole("checkbox", { name: /^사\. 컴퓨터/ })).not.toBeChecked();
  await expect(form).toContainText("AI 제안: ");
  await expect(page.getByTestId("utilization-none")).toHaveCount(0);
  await checkNarrow(page);
  const file = await download(page, "with-check.hwpx");
  expect(checkedItems(file)).toEqual(["아"]);
  expect(hwpxLines(file).filter((l) => l.includes("예상 성과(안): 매뉴얼·지침 「"))).toHaveLength(2);
});

test("하나도 체크하지 않으면 한 번 알리고 막지 않는다 — 파일은 빈칸", async ({ page }) => {
  test.setTimeout(180_000);
  await loginStaff(page, STAFF);
  const runId = await createRun(page);
  await finalReview(page, runId);
  await page.goto(`/runs/${runId}/finalize`);
  const notice = page.getByTestId("utilization-none");
  await expect(notice).toBeVisible();
  await expect(page.getByText(/체크한 항목이 없/)).toHaveCount(1);
  if (SHOTS) {
    await page.setViewportSize({ width: 1280, height: 2400 });
    await page.locator("form fieldset").first().screenshot({ path: path.join(SHOTS, "outcomes-utilization-finalize.png") });
  }
  await checkNarrow(page);
  await axe(page, "form");
  const file = await download(page, "no-check.hwpx");
  expect(checkedItems(file)).toEqual([]);
});

test("연구계획서 — 체크 제안과 체크 칸을 직접 고치기", async ({ page }) => {
  test.setTimeout(180_000);
  await loginStaff(page, STAFF);
  const runId = await createRun(page);
  const projectId = await projectOf(page, runId);
  await page.goto(`/projects/${projectId}`);
  const panel = page.locator('[data-panel="outcomes"]');
  await panel.getByRole("button", { name: "예상 성과(안) 받기" }).click();
  await panel.getByTestId("outcomes-manual").getByRole("checkbox").first().check({ timeout: 60_000 });
  await panel.getByRole("button", { name: "고른 것 저장" }).click();
  await expect(panel.getByRole("button", { name: "고른 것 저장" })).toBeDisabled();
  await page.getByRole("link", { name: "연구계획서로 이어 쓰기" }).click();
  await page.getByRole("button", { name: "이어 쓰기 시작" }).click();
  await expect(page).toHaveURL(/\/plans\/d-[a-z0-9]+$/, { timeout: 60_000 });

  const cell = page.getByTestId("check-utilization_methods");
  const manual = cell.getByRole("checkbox", { name: /아\. 매뉴얼/ });
  await expect(manual).not.toBeChecked(); // 제안서에서 체크하지 않았다 — AI 제안이 옮겨지지 않는다
  const checks = page.getByTestId("plan-outcomes").getByTestId("checks-plan");
  await checks.getByRole("checkbox", { name: /아\. 매뉴얼/ }).check();
  await checks.getByRole("button", { name: "고른 항목 체크하기" }).click();
  await expect(manual).toBeChecked();
  await expect(checks).toContainText("(체크됨)");

  await manual.uncheck();
  await cell.getByRole("checkbox", { name: /차\. 실용화계획 있음/ }).check();
  await expect(checks.getByTestId("checks-blocked")).toContainText("계획서를 먼저 저장");
  await page.getByRole("button", { name: "저장", exact: true }).click();
  await expect(page.getByText("저장했습니다", { exact: true })).toBeVisible();
  await page.reload();
  await expect(cell.getByRole("checkbox", { name: /차\. 실용화계획 있음/ })).toBeChecked();
  await expect(manual).not.toBeChecked();
  const wait = page.waitForEvent("download");
  await page.getByRole("button", { name: "한글 파일 내려받기" }).click();
  const file = test.info().outputPath("plan.hwpx");
  await (await wait).saveAs(file);
  expect(checkedItems(file)).toEqual(["차"]);
  await expectNoRunWord(page);
  await expectNoInternalIds(page);
  await checkNarrow(page);
  await axe(page, '[data-testid="check-utilization_methods"]');
});

test("다른 창에서 저장한 체크를 ⑥ 이 지우지 않고, 공유받은 사람에게는 고른 것만 보인다", async ({ page, browser }) => {
  test.setTimeout(240_000);
  await loginStaff(page, STAFF);
  const runId = await createRun(page);
  const projectId = await projectOf(page, runId);
  await page.goto(`/projects/${projectId}`);
  const panel = page.locator('[data-panel="outcomes"]');
  await panel.getByRole("button", { name: "예상 성과(안) 받기" }).click();
  await panel.getByTestId("outcomes-manual").getByRole("checkbox").first().check({ timeout: 60_000 });
  await panel.getByRole("button", { name: "고른 것 저장" }).click();
  await expect(panel.getByRole("button", { name: "고른 것 저장" })).toBeDisabled();
  await finalReview(page, runId);

  // ⑥ 에서 "사"를 체크해 둔 채로
  await page.goto(`/runs/${runId}/finalize`);
  const field = page.locator("form fieldset").first();
  await field.getByRole("checkbox", { name: /^사\. 컴퓨터/ }).check();
  await field.getByRole("checkbox", { name: /^아\. 매뉴얼/ }).check();
  await expect(page.getByTestId("check-unsaved")).toContainText("아직 저장 전");
  await field.getByRole("checkbox", { name: /^아\. 매뉴얼/ }).uncheck();
  await expect(page.getByTestId("check-unsaved")).toHaveCount(0);
  // 다른 창의 과제 폴더에서 "아"를 체크해 저장한다
  const other = await page.context().newPage();
  // 로그인 확인 값은 탭마다 따로다 — 탭을 복제한 것처럼 옮긴다(다시 로그인하면 먼저 연 탭의 값이 바뀐다)
  const csrfOfTab = await page.evaluate(() => sessionStorage.getItem("rra-csrf") ?? "");
  const tab = await page.evaluate(() => ({ ...sessionStorage })); // 일부만 옮기면 누구의 탭인지 몰라 비운다 (ADR 0142)
  await other.addInitScript((all) => Object.entries(all).forEach(([k, v]) => sessionStorage.setItem(k, v)), tab);
  await other.goto(`/projects/${projectId}`);
  const checks = other.locator('[data-panel="outcomes"]').getByTestId("checks-proposal");
  await checks.getByRole("checkbox", { name: /아\. 매뉴얼/ }).check();
  await checks.getByRole("button", { name: "고른 항목 체크하기" }).click();
  await expect(checks).toContainText("(체크됨)");
  await other.close();
  await expect(field.getByRole("checkbox", { name: /^사\. 컴퓨터/ })).toBeChecked();
  const file = await download(page, "two-windows.hwpx");
  expect(checkedItems(file)).toEqual(["사", "아"]);
  await expect(page.getByTestId("check-unsaved")).toHaveCount(0); // 저장된 것은 아래 패널에서도 "체크됨"

  // 파일을 만드는 동안 바꾼 체크 — 이번 파일에는 없고, 화면에 남아 "아직 저장 전"으로 보인다
  await expect(page.getByRole("button", { name: "HWPX 내려받기" })).toBeEnabled();
  let release!: () => void;
  const gate = new Promise<void>((ok) => (release = ok));
  const arrived = page.waitForRequest((r) => r.url().endsWith("/finalize") && r.method() === "POST");
  await page.route("**/v1/runs/*/finalize", async (route) => {
    await gate;
    await route.continue();
  });
  const making = download(page, "while-making.hwpx");
  await arrived;
  await expect(page.getByRole("button", { name: "양식 만드는 중…" })).toBeDisabled();
  await field.getByRole("checkbox", { name: /^가\. 중장기/ }).check();
  release();
  expect(checkedItems(await making)).toEqual(["사", "아"]);
  await expect(page.getByTestId("utilization-late")).toContainText("아직 저장 전: 가.");
  await expect(field.getByRole("checkbox", { name: /^가\. 중장기/ })).toBeChecked();
  await checkNarrow(page);
  await axe(page, "form");
  await page.unroute("**/v1/runs/*/finalize");
  expect(checkedItems(await download(page, "after-making.hwpx"))).toEqual(["가", "사", "아"]);
  await expect(page.getByTestId("utilization-late")).toHaveCount(0);

  // 마무리하면 아래 제안이 막히고, 같은 화면에서 다시 열면 새로 고치지 않아도 풀린다
  await expect(page.getByTestId("checks-blocked")).toContainText("마무리한 제안서");
  await page.getByRole("button", { name: /^다시 열기/ }).click();
  await expect(page.getByTestId("checks-blocked")).toHaveCount(0);

  // 공유 — 받은 사람이 문서를 바로 열어도 고르지 않은 후보는 없다
  const docs = (await (await page.request.get(`/v1/outcomes?project_id=${projectId}`)).json()) as { docs: { doc_id: string }[] };
  const docId = docs.docs[0]!.doc_id;
  const shared = await page.request.post("/v1/shares", { headers: { "X-RRA-CSRF": csrfOfTab }, data: { doc_id: docId, staff_no: "E2E-0001", level: "view" } });
  expect(shared.status(), await shared.text()).toBe(201);
  const context = await browser.newContext();
  const reader = await context.newPage();
  await loginStaff(reader, "E2E-0001");
  await reader.goto(`/outcomes/${docId}`);
  await expect(reader.getByTestId("outcome-row")).toHaveCount(1);
  await expect(reader.getByTestId("outcomes-manual")).toBeVisible();
  await expect(reader.getByText("문서 주인이 고른 것만 보이고")).toBeVisible();
  await expect(reader.getByText(/찾은 기존 건/)).toHaveCount(0);
  await expectNoInternalIds(reader);
  await checkNarrow(reader);
  await axe(reader, '[data-testid="outcomes-card"]');
  await context.close();
});
