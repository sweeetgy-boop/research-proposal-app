/** 공유받은 사람의 **실제 서버 응답**으로 화면을 그려 본다 (ADR 0125). 고정 자료는 서버 시험
 *  (tests/entrypoints/test_shared_view_api.py)이 만들고 지킨다 — 칸마다 지어낸 표식 글이 들어 있다.
 *  ① 빠진 칸 때문에 화면이 깨지지 않는다 ② 보낸 표식은 모두 화면에 보인다(= 화면에 없는 내용을 보내지 않는다). */
import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes } from "react-router";
import { RegistryProvider } from "@/app/RegistryProvider";
import { buildRegistry } from "@/app/registry";
import { featureRoutes } from "@/app/routes";
import { setSession } from "@/auth/session";
import { feature as budget } from "@/features/budget/feature";
import { feature as feasibility } from "@/features/feasibility/feature";
import { feature as outcomes } from "@/features/outcomes/feature";
import { feature as patents } from "@/features/patents/feature";
import { feature as plans } from "@/features/plans/feature";
import { feature as projects } from "@/features/projects/feature";
import { feature as promo } from "@/features/promo/feature";
import { feature as slides } from "@/features/slides/feature";
import { feature as trends } from "@/features/trends/feature";
import { mockFetch, renderWithProviders } from "@/test/utils";
import responses from "../../../../tests/fixtures/shares/responses.json";
import { feature as shares } from "./feature";

const ID = "d-000000000001";
const ALL = responses as unknown as Record<string, Record<string, object>>;
const bodiesOf = (kind: string) => ALL[kind] ?? {};
const sentIn = (kind: string, path: string) => marksIn(JSON.stringify(bodiesOf(kind)[path] ?? {}));
const REG = buildRegistry([projects, shares, budget, feasibility, outcomes, patents, plans, promo, slides, trends]);
const FEATURES = Object.fromEntries(["projects", "shares", "budget", "feasibility", "outcomes", "patents", "plans", "promo", "slides", "trends"].map((n) => [n, true]));
/** 기능 화면이 읽는 경로 → 화면 주소 */
const SCREEN: Record<string, string> = {
  "/v1/trends/{doc_id}": `/trends/${ID}`,
  "/v1/patents/{doc_id}": `/patents/${ID}`,
  "/v1/slides/{doc_id}": `/slides/${ID}`,
  "/v1/promo/{doc_id}": `/promo/${ID}`,
  "/v1/budget/{doc_id}": `/budget/${ID}`,
  "/v1/outcomes/{doc_id}": `/outcomes/${ID}`,
};

function marksIn(text: string): string[] {
  return [...new Set(text.match(/ZQ\d+K|\b7301\d{5}\b/g) ?? [])];
}

function shown(): string {
  const values = [...document.querySelectorAll<HTMLInputElement | HTMLTextAreaElement>("input, textarea")].map((el) => el.value);
  const links = [...document.querySelectorAll("a[href]")].map((el) => el.getAttribute("href"));
  return [document.body.textContent, ...values, ...links].join("\n");
}

function open(kind: string, route: string) {
  const bodies = Object.fromEntries(Object.entries(bodiesOf(kind)).map(([path, body]) => [path.replace("{doc_id}", ID), body]));
  mockFetch({
    "/healthz": { status: "ok", features: FEATURES },
    [`/v1/shares/docs/${ID}/comments`]: { doc_id: ID, comments: [], open: 0 },
    ...bodies,
  });
  return renderWithProviders(
    <RegistryProvider registry={REG}>
      <Routes>
        {featureRoutes(REG.routes)}
        <Route path="*" element={<p>다른 화면</p>} />
      </Routes>
    </RegistryProvider>,
    { route, path: "*" },
  );
}

beforeEach(() => setSession("c1", "staff", "직원"));

describe("받은 사람의 응답 → 화면", () => {
  const screens = Object.keys(ALL).flatMap((kind) => Object.keys(bodiesOf(kind)).filter((p) => p in SCREEN).map((p) => [kind, p] as const));

  it.each(screens)("%s %s — 보낸 것은 모두 보인다", async (kind, path) => {
    open(kind, SCREEN[path] ?? "");
    const sent = sentIn(kind, path);
    expect(sent.length).toBeGreaterThan(0);
    await waitFor(() => expect(sent.some((mark) => shown().includes(mark))).toBe(true));
    let text = shown();
    for (const tab of screen.queryAllByRole("tab")) {
      await userEvent.click(tab); // 갈래마다 따로 그리는 화면(홍보문)
      text += shown();
    }
    // 산출내역의 비고는 표를 줄글로 푼 공유 문서 화면에만 보인다
    if (kind === "budget_estimate") text += sentIn(kind, "/v1/shares/docs/{doc_id}").join(" ");
    expect(sent.filter((mark) => !text.includes(mark))).toEqual([]);
  });

  it.each(Object.keys(ALL))("%s 공유 문서 화면", async (kind) => {
    open(kind, `/shares/docs/${ID}`);
    const sent = sentIn(kind, "/v1/shares/docs/{doc_id}");
    await waitFor(() => expect(shown()).toContain(sent[0]));
    const text = shown();
    expect(sent.filter((mark) => !text.includes(mark))).toEqual([]);
  });

  it.each(["feasibility_review", "research_plan", "plan_self_eval"])("%s 의 고치는 화면은 공유 문서 화면으로 보낸다", async (kind) => {
    open(kind, kind === "feasibility_review" ? `/feasibility/${ID}` : `/plans/${ID}`);
    const [first] = sentIn(kind, "/v1/shares/docs/{doc_id}");
    await waitFor(() => expect(shown()).toContain(first));
    expect(screen.queryByRole("button", { name: /저장|다시 만들기/ })).toBeNull();
  });

  it("자가 점검은 읽는 화면 그대로 — 다른 과제의 표는 없다", async () => {
    open("self_check", `/feasibility/${ID}`);
    const sent = sentIn("self_check", "/v1/docs/{doc_id}");
    await waitFor(() => expect(shown()).toContain(sent[0]));
    const text = shown();
    expect(sent.filter((mark) => !text.includes(mark))).toEqual([]);
    expect(screen.queryByTestId("feas-overlap")).toBeNull();
  });
});
