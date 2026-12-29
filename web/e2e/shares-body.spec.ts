/** 공유 문서 화면의 본문 (ADR 0127) — 공유할 수 있는 14종을 실제로 만들어 공유하고, 받은 사람 화면에 본문이 읽히는지 본다.
 *  1280px·390px 에서 가로 넘침·내부 번호가 없고, 특허 문서·홍보문의 필수 안내가 머리에 보인다.
 *  자료는 모두 지어낸 것이다. RRA_SHARES_SHOTS=<폴더> 이면 종류마다 두 폭으로 캡처한다. */
import { expect, test, type APIResponse, type Browser, type Page } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";
import { createRun, expectNoRunWord, loginStaff } from "./helpers";
import { expectNoInternalIds } from "./helpers-text";

const SHOTS = process.env.RRA_SHARES_SHOTS ?? "";
const REFINE_FILE = new URL("./fixtures/refine-proposal.hwpx", import.meta.url);
const ATTORNEY = "변리사 검토용 초안 — 출원 서류로 바로 쓰지 마십시오";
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
const REPORT = { project_title: "지어낸 배수 개선 연구", period: "2027.01 ~ 2027.12" };

type Json = Record<string, unknown>;

async function staffPage(browser: Browser, number: string) {
  const context = await browser.newContext({ baseURL: test.info().project.use.baseURL, locale: "ko-KR", viewport: { width: 1280, height: 900 } });
  const page = await context.newPage();
  await loginStaff(page, number);
  return { context, page };
}

/** 응답 어디에 있든 첫 문서 번호 */
function docId(value: unknown): string {
  if (value && typeof value === "object") {
    const row = value as Json;
    if (typeof row.doc_id === "string") return row.doc_id;
    for (const v of Object.values(row)) {
      const found = docId(v);
      if (found) return found;
    }
  }
  return "";
}

/** 14종을 만드는 도구 — 제안서 하나와 그 과제에서 이어 만든다 */
async function makeAll(page: Page): Promise<Record<string, string>> {
  const runId = await createRun(page);
  const headers = { "X-RRA-CSRF": await page.evaluate(() => sessionStorage.getItem("rra-csrf") ?? "") };
  const ok = async (r: APIResponse) => {
    expect(r.ok(), `${r.url()} ${await r.text()}`).toBeTruthy();
    return (await r.json()) as Json;
  };
  const post = async (url: string, data: object = {}) => ok(await page.request.post(url, { headers, data, timeout: 60_000 }));
  const put = async (url: string, data: object) => ok(await page.request.put(url, { headers, data }));
  const ids: Record<string, string> = {};

  ids.feasibility_review = docId(await post("/v1/feasibility/ai/review", { run_id: runId }));
  ids.self_check = docId(await post("/v1/feasibility/ai/self-check", { run_id: runId }));
  ids.research_plan = docId(await post("/v1/plans/ai/from-proposal", { run_id: runId }));
  ids.plan_self_eval = docId(await post(`/v1/plans/${ids.research_plan}/ai/self-eval`));
  const project = (await ok(await page.request.get(`/v1/runs/${runId}/project`))) as { project: { id: string } };
  const pid = project.project.id;

  const outcomes = (await post("/v1/outcomes/ai/suggest", { run_id: runId, project_id: pid })) as { outcomes: Json };
  ids.expected_outcomes = docId(outcomes);
  const candidates = [...JSON.stringify(outcomes).matchAll(/"id":"([^"]+)"/g)].map((m) => m[1]!);
  await put(`/v1/outcomes/${ids.expected_outcomes}/choices`, { base_version: outcomes.outcomes.version, chosen: candidates.slice(0, 4) });

  ids.budget_estimate = docId(await post("/v1/budget", { run_id: runId }));
  await put(`/v1/budget/${ids.budget_estimate}`, { base_version: 1, budget: BUDGET });

  const file = fs.readFileSync(REFINE_FILE);
  const upload = await page.request.post("/v1/refine/files", { headers: { ...headers, "Content-Type": "application/octet-stream" }, data: file, timeout: 60_000 });
  ids.refined_proposal = docId(await ok(upload));

  ids.trend_report = docId(await post("/v1/trends/ai/report", { topic: "궤도 점검 자동화", keywords: ["궤도", "점검"], project_id: pid }));
  ids.prior_art = docId(await post("/v1/patents/ai/prior-art", { run_id: runId, project_id: pid }));
  ids.invention_disclosure = docId(await post(`/v1/patents/${ids.prior_art}/ai/disclosure`));
  ids.patent_spec = docId(await post(`/v1/patents/${ids.invention_disclosure}/ai/spec`));
  ids.slides = docId(await post("/v1/slides/ai/draft", { project_id: pid, kind: "kickoff" }));
  ids.promo = docId(await post("/v1/promo/ai/draft", { stage: "start", kinds: ["press", "news", "video"], project_id: pid }));
  const report = { kind: "report", title: "지어낸 중간 보고서", form_id: "bylaw_annex06", content: { values: REPORT, report_phase: "interim" } };
  ids.report = ((await post(`/v1/projects/${pid}/docs`, report)) as { doc: { id: string } }).doc.id;

  for (const [kind, id] of Object.entries(ids)) {
    expect(id, kind).toBeTruthy();
    await post("/v1/shares", { doc_id: id, staff_no: "E2E-0001", level: "comment" });
  }
  return ids;
}

/** 종류 → 받은 사람 화면에서 글이 있어야 하는 항목(key 의 앞머리) */
const BODY: Record<string, string[]> = {
  feasibility_review: ["project_title"],
  self_check: ["criterion_", "required_"],
  research_plan: ["project_title"],
  plan_self_eval: ["evaluation"],
  expected_outcomes: ["basis_source"],
  budget_estimate: ["detail_direct_equipment"],
  refined_proposal: ["title"],
  trend_report: ["topic", "summary", "sources"],
  prior_art: ["project", "summary", "patent_"],
  invention_disclosure: ["project", "invention_title", "problem", "solution"],
  patent_spec: ["project", "reference_signs", "claim_1"],
  slides: ["cover", "method"],
  promo: ["press_title", "press_body", "news_body", "video_scene_1"],
  report: ["project_title", "period"],
};
const NOTICE: Record<string, string[]> = {
  prior_art: [ATTORNEY],
  invention_disclosure: [ATTORNEY, "작성자가 직접 적는 칸입니다"],
  patent_spec: [ATTORNEY, "도면은 작성자가 직접 그립니다"],
  expected_outcomes: ["문서 주인이 고른 것만"],
  // 같은 과제에 특허 문서가 있고 출원 완료 표시가 없다 → 출원 전 주의
  promo: ["홍보 단계: 시작", "공개 확인 전입니다", "출원 전"],
  slides: ["초안 — 내용을 확인한 뒤 쓰십시오"],
};

test("공유할 수 있는 14종 — 받은 사람 화면에 본문과 필수 안내가 보인다", async ({ browser }) => {
  test.setTimeout(420_000);
  const owner = await staffPage(browser, "E2E-0002");
  const other = await staffPage(browser, "E2E-0001");
  const ids = await makeAll(owner.page);
  expect(Object.keys(ids).sort()).toEqual(Object.keys(BODY).sort());

  const b = other.page;
  for (const [kind, id] of Object.entries(ids)) {
    await test.step(kind, async () => {
      await b.setViewportSize({ width: 1280, height: 900 });
      await b.goto(`/shares/docs/${id}`);
      await expect(b.getByTestId("read-only-note")).toBeVisible();
      const filled = b.locator('[data-testid^="share-item-"]:not([data-testid="share-item-whole"])');
      expect(await filled.count(), `${kind} 본문 항목`).toBeGreaterThan(0);
      for (const key of BODY[kind] ?? []) {
        const item = b.locator(`[data-testid^="share-item-${key}"]`).first();
        await expect(item, `${kind} ${key}`).toBeVisible();
      }
      for (const text of NOTICE[kind] ?? []) await expect(b.getByTestId("share-notices")).toContainText(text);
      await expectNoRunWord(b);
      await expectNoInternalIds(b);
      for (const width of [1280, 390]) {
        await b.setViewportSize({ width, height: 900 });
        const overflow = await b.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
        expect(overflow, `${kind} 가로 넘침 ${width}px`).toBeLessThanOrEqual(0);
        if (SHOTS) {
          fs.mkdirSync(SHOTS, { recursive: true });
          await b.screenshot({ path: path.join(SHOTS, `share-body-${kind}-${width}.png`), fullPage: true });
        }
      }
    });
  }

  // 주인이 여는 공유 화면도 받은 사람이 보는 그대로
  const read = async (page: Page) => {
    const view = (await (await page.request.get(`/v1/shares/docs/${ids.promo}`)).json()) as Json;
    return [view.items, view.notices];
  };
  expect(await read(owner.page)).toEqual(await read(b));
  await owner.context.close();
  await other.context.close();
});
