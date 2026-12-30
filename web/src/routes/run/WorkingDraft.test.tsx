/** ⑤ 최종 검토 — 저장하지 않은 편집(임시 저장)이 있을 때 (2026-12-14).
 *  예전: "임시 저장이 남아 있습니다 … 직접 수정에서 저장하거나 버리십시오" 뿐이라 진행이 막혔다.
 *  이제 안내 안에 [저장하고 검토 요청]·[버리고 검토 요청]. 임시 저장·설계도가 없을 때 서버는 200 + null 을 준다(404 아님). */
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes } from "react-router";
import { mockFetch, renderWithProviders } from "@/test/utils";
import RunLayout from "./RunLayout";
import FinalReview from "./FinalReview";
import runFx from "@/test/fixtures/run_drafted.json";

afterEach(() => vi.unstubAllGlobals());

const id = runFx.run_id;
const withWorking = { ...runFx, flow: { ...runFx.flow, has_working: true } };
const working = {
  run_id: id,
  notice: "",
  mark: "m1",
  working: { sections: [{ section: "method", texts: ["고친 문장 하나.", "고친 문장 둘."] }], note: "", base_version: runFx.draft_version, saved_at: "2026-12-14T05:00:00+00:00" },
};

function mount() {
  return renderWithProviders(
    <Routes>
      <Route path="/runs/:id" element={<RunLayout />}>
        <Route path="final-review" element={<FinalReview />} />
      </Route>
    </Routes>,
    { route: `/runs/${id}/final-review`, path: "*" },
  );
}

describe("⑤ 최종 검토 — 저장하지 않은 편집", () => {
  it("[저장하고 검토 요청] — 임시 편집을 새 버전으로 저장한 뒤 검토를 요청한다", async () => {
    let saved = false;
    const { calls } = mockFetch({
      [`/v1/runs/${id}`]: () => (saved ? { ...runFx, draft_version: runFx.draft_version + 1 } : withWorking),
      [`/v1/runs/${id}/draft/working`]: () => (saved ? { run_id: id, notice: "", working: null } : working),
      [`/v1/runs/${id}/versions`]: () => {
        saved = true;
        return { run_id: id, status: "editing", version: runFx.draft_version + 1, sections: [] };
      },
      [`/v1/runs/${id}/final-review`]: { ...runFx, status: "final_reviewing" },
    });
    mount();
    const notice = await screen.findByTestId("working-notice");
    expect(notice).toHaveTextContent("저장하지 않은 편집이 있습니다");
    expect(screen.getByRole("button", { name: /최종 검토 요청$/ })).toBeDisabled(); // 위 단추는 그대로 막혀 있다
    await userEvent.click(within(notice).getByRole("button", { name: "저장하고 검토 요청" }));
    await waitFor(() => expect(calls.some((c) => c.url.endsWith("/final-review") && c.init?.method === "POST")).toBe(true));
    const post = calls.find((c) => c.url.includes("/versions") && c.init?.method === "POST")!;
    expect(JSON.parse(String(post.init!.body))).toMatchObject({
      sentences: [],
      sections: [{ section: "method", texts: ["고친 문장 하나.", "고친 문장 둘."], text: null }],
      base_version: runFx.draft_version,
    });
    expect(post.url).toContain("seen=m1"); // 이 화면이 본 임시 저장만 지운다
    const order = calls.filter((c) => c.init?.method === "POST").map((c) => c.url.split("?")[0]!.split("/").pop());
    expect(order).toEqual(["versions", "final-review"]); // 저장이 먼저
  });

  it("[버리고 검토 요청] — 임시 편집을 지우고 지금 버전으로 검토를 요청한다", async () => {
    let gone = false;
    const { calls } = mockFetch({
      [`/v1/runs/${id}`]: () => (gone ? runFx : withWorking),
      [`/v1/runs/${id}/draft/working`]: (init?: RequestInit) => {
        if (init?.method === "DELETE") {
          gone = true;
          return new Response(null, { status: 204 });
        }
        return gone ? { run_id: id, notice: "", working: null } : working;
      },
      [`/v1/runs/${id}/final-review`]: { ...runFx, status: "final_reviewing" },
    });
    mount();
    const notice = await screen.findByTestId("working-notice");
    await userEvent.click(within(notice).getByRole("button", { name: "버리고 검토 요청" }));
    await waitFor(() => expect(calls.some((c) => c.url.endsWith("/final-review") && c.init?.method === "POST")).toBe(true));
    expect(calls.some((c) => c.url.includes("/draft/working") && c.init?.method === "DELETE")).toBe(true);
    expect(calls.some((c) => c.url.includes("/versions") && c.init?.method === "POST")).toBe(false);
  });

  it("그 사이 다른 창이 임시 저장을 바꿔 [버리기]가 막히면 까닭을 보이고 다시 읽는다", async () => {
    let reads = 0;
    const { calls } = mockFetch({
      [`/v1/runs/${id}`]: withWorking,
      [`/v1/runs/${id}/draft/working`]: (init?: RequestInit) => {
        if (init?.method === "DELETE")
          return new Response(JSON.stringify({ title: "상태 충돌", status: 409, detail: "다른 창에서 임시 저장한 글이 있습니다.", code: "working_conflict" }), { status: 409, headers: { "content-type": "application/problem+json" } });
        reads += 1;
        return { ...working, mark: `m${reads}` };
      },
    });
    mount();
    const discard = async () => userEvent.click(within(await screen.findByTestId("working-notice")).getByRole("button", { name: "버리고 검토 요청" }));
    await discard();
    expect(await screen.findByText(/다른 창에서 임시 저장한 글이 있습니다/)).toBeInTheDocument();
    await waitFor(() => expect(reads).toBeGreaterThan(1));
    await discard();
    await waitFor(() => expect(calls.filter((c) => c.init?.method === "DELETE").map((c) => c.url.split("seen=")[1])).toEqual(["m1", expect.not.stringMatching(/^m1$/)]));
    expect(calls.some((c) => c.url.includes("/final-review") && c.init?.method === "POST")).toBe(false);
  });

  it("저장이 거부되면 검토를 요청하지 않고 사유를 보인다", async () => {
    const { calls } = mockFetch({
      [`/v1/runs/${id}`]: withWorking,
      [`/v1/runs/${id}/draft/working`]: working,
      [`/v1/runs/${id}/versions`]: () =>
        new Response(JSON.stringify({ type: "about:blank", title: "상태 충돌", status: 409, detail: "기준 버전 v1 과 현재 버전 v2 이 다릅니다 — 다시 불러오십시오." }), {
          status: 409,
          headers: { "content-type": "application/problem+json" },
        }),
    });
    mount();
    const notice = await screen.findByTestId("working-notice");
    await userEvent.click(within(notice).getByRole("button", { name: "저장하고 검토 요청" }));
    expect(await screen.findByText(/기준 버전 v1 과 현재 버전 v2 이 다릅니다/)).toBeInTheDocument();
    expect(calls.some((c) => c.url.endsWith("/final-review") && c.init?.method === "POST")).toBe(false);
  });

  it("임시 편집이 없으면 안내도 없고, 임시 저장을 묻지도 않는다", async () => {
    const { calls } = mockFetch({ [`/v1/runs/${id}`]: runFx });
    mount();
    expect(await screen.findByRole("button", { name: /최종 검토 요청$/ })).toBeEnabled();
    expect(screen.queryByTestId("working-notice")).toBeNull();
    expect(calls.some((c) => c.url.includes("/draft/working"))).toBe(false);
  });
});
