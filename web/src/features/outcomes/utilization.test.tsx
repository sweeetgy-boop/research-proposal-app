/** 고른 예상 성과(안) → 실용화 계획 체크 제안 화면 (ADR 0123). 자료는 모두 지어낸 것이다. */
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expectNoA11yViolations, mockFetch, problem, renderWithProviders } from "@/test/utils";
import type { ChecksView } from "./api";
import FinalizePanel from "./FinalizePanel";
import { UtilizationChecks } from "./UtilizationChecks";

const CHECKS: ChecksView = {
  target: "proposal",
  version: 3,
  rows: [
    { key: "manual", label: "아. 매뉴얼 작성 및 배포", because: ["매뉴얼·지침 「배수 점검 매뉴얼」"], checked: false },
    { key: "other", label: "자. 기타", because: ["특허 「배수 장치」"], checked: true },
  ],
  left_notice: null,
  blocked: null,
  body_blocked: null,
  to_add: 4,
};
const DOC = "d-000000000001";
const PATH = `/v1/outcomes/${DOC}/checks`;
const RUN = { run_id: "20260101000000-deadbeef" };
type Call = { url: string; init?: RequestInit };
const bodyOf = (c: Call) => JSON.parse(String(c.init?.body)) as unknown;
const posts = (calls: Call[]) => calls.filter((c) => c.init?.method === "POST");

afterEach(() => vi.unstubAllGlobals());

/** GET·POST 가 같은 주소라 저장 응답의 모양 하나로 둘 다 답한다 */
const serve = (view: ChecksView, extra: Record<string, unknown> = {}) =>
  mockFetch({ [PATH]: { checks: view, outcomes: { doc_id: DOC, project_id: null }, added: 1 }, ...extra });

describe("체크 제안", () => {
  it("미리 체크하지 않고 까닭을 보이며, 고른 것만 단추로 보낸다", async () => {
    const { calls } = serve(CHECKS);
    const { container } = renderWithProviders(<UtilizationChecks docId={DOC} target={RUN} body />);
    const manual = await screen.findByRole("checkbox", { name: /아\. 매뉴얼 작성/ });
    expect(manual).not.toBeChecked();
    expect(screen.getAllByTestId("check-row")[0]).toHaveTextContent("제안한 까닭: 매뉴얼·지침 「배수 점검 매뉴얼」");
    const done = screen.getByRole("checkbox", { name: /자\. 기타/ });
    expect(done).toBeChecked();
    expect(done).toBeDisabled(); // 있던 체크는 여기서 풀지 않는다
    const send = screen.getByRole("button", { name: "고른 항목 체크하기" });
    expect(send).toBeDisabled();
    expect(container.textContent).not.toMatch(/실용화계획 있음|manual|d-0000/);
    await expectNoA11yViolations(container);
    await userEvent.click(manual);
    expect(posts(calls)).toEqual([]);
    await userEvent.click(send);
    await waitFor(() => expect(posts(calls)).toHaveLength(1));
    expect(bodyOf(posts(calls)[0]!)).toEqual({ ...RUN, keys: ["manual"] });
    for (const b of screen.getAllByRole("button")) expect(b).toHaveAttribute("type", "button");
  });

  it("제안서 본문에 넣기 — 지금 버전을 보내고, 상한을 넘은 항목을 알린다", async () => {
    const { calls } = serve(CHECKS, {
      [`/v1/outcomes/${DOC}/apply-proposal`]: { version: 4, added: 4, over: [{ title: "기술혁신 측면", chars: 720, limit: 700 }] },
    });
    renderWithProviders(<UtilizationChecks docId={DOC} target={RUN} body />);
    await userEvent.click(await screen.findByRole("button", { name: "제안서 기대효과·활용계획에 넣기" }));
    expect(await screen.findByTestId("body-over")).toHaveTextContent("기술혁신 측면 720자(상한 700자)");
    expect(bodyOf(posts(calls)[0]!)).toEqual({ run_id: RUN.run_id, base_version: 3, again: false });
    await waitFor(() => expect(calls.filter((c) => c.url.includes("/checks"))).toHaveLength(2)); // 넣은 뒤 제안·남은 줄 수를 새로 읽는다
  });

  it("마무리한 제안서는 막고 까닭·남은 체크 안내를 보인다", async () => {
    serve({ ...CHECKS, blocked: "마무리한 제안서입니다.", body_blocked: "마무리한 제안서입니다.", left_notice: "체크는 그대로 두었습니다." });
    renderWithProviders(<UtilizationChecks docId={DOC} target={RUN} body />);
    expect(await screen.findByTestId("checks-blocked")).toHaveTextContent("마무리한 제안서입니다.");
    expect(screen.getByTestId("checks-left")).toHaveTextContent("그대로");
    expect(screen.getByRole("checkbox", { name: /아\. 매뉴얼/ })).toBeDisabled();
    expect(screen.getByRole("button", { name: /넣기/ })).toBeDisabled();
  });

  it("저장하지 않은 고르기가 있으면 두 단추를 모두 막는다", async () => {
    serve(CHECKS);
    renderWithProviders(<UtilizationChecks docId={DOC} target={RUN} body hold="고른 것을 먼저 저장해 주십시오." />);
    expect(await screen.findByTestId("checks-blocked")).toHaveTextContent("먼저 저장");
    expect(screen.getByRole("checkbox", { name: /아\. 매뉴얼/ })).toBeDisabled();
    expect(screen.getByRole("button", { name: /넣기/ })).toBeDisabled();
  });

  it("이미 넣은 것은 다시 넣지 않는다", async () => {
    serve({ ...CHECKS, to_add: 0 });
    renderWithProviders(<UtilizationChecks docId={DOC} target={RUN} body />);
    expect(await screen.findByTestId("body-note")).toHaveTextContent("이미 제안서에 들어 있습니다");
    expect(screen.getByRole("button", { name: /넣기/ })).toBeDisabled();
  });

  it("체크한 뒤 제안을 새로 읽는다 — 체크됨으로 바뀐다", async () => {
    let view = CHECKS;
    const { calls } = mockFetch({ [PATH]: () => ({ checks: view, outcomes: { doc_id: DOC, project_id: null }, added: 1 }) });
    renderWithProviders(<UtilizationChecks docId={DOC} target={RUN} />);
    await userEvent.click(await screen.findByRole("checkbox", { name: /아\. 매뉴얼/ }));
    view = { ...CHECKS, rows: CHECKS.rows.map((r) => ({ ...r, checked: true })) };
    await userEvent.click(screen.getByRole("button", { name: "고른 항목 체크하기" }));
    await waitFor(() => expect(screen.getAllByText("(체크됨)")).toHaveLength(2));
    expect(calls.filter((c) => c.url.includes("/checks") && c.init?.method !== "POST").length).toBeGreaterThan(1);
  });

  it("전에 넣은 줄이 없어졌으면 누르기 전에 알리고, 다시 넣기를 눌러야 다시 넣는다", async () => {
    const HELD = "전에 넣은 성과인데 … 두 번 들어갑니다.";
    const { calls } = serve({ ...CHECKS, to_add: 0, held_notice: HELD }, { [`/v1/outcomes/${DOC}/apply-proposal`]: { version: 4, added: 2, over: [], held_notice: null } });
    const { container } = renderWithProviders(<UtilizationChecks docId={DOC} target={RUN} body />);
    expect(await screen.findByTestId("body-held")).toHaveTextContent("두 번 들어갑니다");
    expect(screen.getByTestId("body-note")).toHaveTextContent("새로 넣을 것이 없습니다.");
    expect(screen.getByRole("button", { name: "제안서 기대효과·활용계획에 넣기" })).toBeDisabled();
    await expectNoA11yViolations(container);
    await userEvent.click(screen.getByRole("button", { name: "그래도 다시 넣기" }));
    await waitFor(() => expect(posts(calls)).toHaveLength(1));
    expect(bodyOf(posts(calls)[0]!)).toEqual({ run_id: RUN.run_id, base_version: 3, again: true });
  });

  it("위 체크 칸과 저장된 것이 다르면 '아직 저장 전'을 보인다", async () => {
    serve(CHECKS);
    const { rerender } = renderWithProviders(<UtilizationChecks docId={DOC} target={RUN} onForm={["manual"]} />);
    const notes = await screen.findAllByTestId("check-unsaved");
    expect(notes.map((n) => n.textContent?.trim())).toEqual(["(위 체크 칸에서 체크했습니다 — 아직 저장 전)", "(위 체크 칸에서 풀었습니다 — 아직 저장 전)"]);
    rerender(<UtilizationChecks docId={DOC} target={RUN} onForm={["other"]} />);
    expect(screen.queryByTestId("check-unsaved")).toBeNull();
  });

  it("연구계획서는 버전을 함께 보내고, 본문 넣기는 두지 않는다", async () => {
    const { calls } = serve({ ...CHECKS, target: "plan" });
    const target = { plan_doc_id: "d-000000000002", base_version: 7 };
    renderWithProviders(<UtilizationChecks docId={DOC} target={target} />);
    await userEvent.click(await screen.findByRole("checkbox", { name: /아\. 매뉴얼/ }));
    expect(screen.getByRole("heading", { name: /연구계획서의 실용화 계획/ })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /넣기/ })).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "고른 항목 체크하기" }));
    await waitFor(() => expect(posts(calls)).toHaveLength(1));
    expect(bodyOf(posts(calls)[0]!)).toEqual({ ...target, keys: ["manual"] });
  });

  it("그 사이 바뀌었으면(409) 알리고 새로 읽는다", async () => {
    const { calls } = serve(CHECKS, { [`/v1/outcomes/${DOC}/apply-proposal`]: () => problem(409, "그 사이 문서가 바뀌었습니다.") });
    renderWithProviders(<UtilizationChecks docId={DOC} target={RUN} body />);
    await userEvent.click(await screen.findByRole("button", { name: /넣기/ }));
    expect(await screen.findByText("그 사이 문서가 바뀌었습니다.")).toBeInTheDocument();
    await waitFor(() => expect(calls.filter((c) => c.url.includes("/checks"))).toHaveLength(2));
  });
});

describe("⑥ 최종 마무리 패널", () => {
  const props = { runId: RUN.run_id, version: 3, status: "final_reviewed" };
  const rowOf = (doc_id: string, chosen: number, updated_at: string) => ({ doc_id, title: "", version: 1, project_id: "p-1", origin: "run", source_title: "", updated_at, candidates: 3, chosen });

  it("고른 것이 있는 가장 최근 문서로 제안하고, 본문 넣기는 두지 않는다", async () => {
    serve(CHECKS, {
      [`/v1/runs/${RUN.run_id}/project`]: { project: { id: "p-1" } },
      "/v1/outcomes": { docs: [rowOf("d-000000000009", 0, "9"), rowOf(DOC, 2, "1")] },
    });
    renderWithProviders(<FinalizePanel {...props} utilization={["manual", "other"]} />);
    const box = await screen.findByTestId("checks-proposal");
    expect(await within(box).findByRole("checkbox", { name: /아\. 매뉴얼/ })).not.toBeChecked();
    expect(within(box).getByTestId("check-unsaved")).toHaveTextContent("위 체크 칸에서 체크했습니다"); // 화면에서만 체크한 항목
    expect(screen.queryByRole("button", { name: /넣기/ })).toBeNull();
    expect(screen.getByRole("link", { name: /과제 폴더/ })).toHaveAttribute("href", "/projects/p-1");
  });

  it("위 체크 칸이 저장되면 제안도 새로 읽어 '저장 전'이 남지 않는다", async () => {
    let checked = false;
    const { calls } = serve(CHECKS, {
      [PATH]: () => ({ checks: { ...CHECKS, rows: CHECKS.rows.map((r) => (r.key === "manual" ? { ...r, checked } : r)) } }),
      [`/v1/runs/${RUN.run_id}/project`]: { project: { id: "p-1" } },
      "/v1/outcomes": { docs: [rowOf(DOC, 2, "1")] },
    });
    const both = ["manual", "other"];
    const { rerender } = renderWithProviders(<FinalizePanel {...props} utilization={both} utilizationSaved={["other"]} />);
    await screen.findByTestId("check-unsaved");
    checked = true; // 내려받으면서 저장됐다
    rerender(<FinalizePanel {...props} utilization={both} utilizationSaved={both} />);
    await waitFor(() => expect(screen.queryByTestId("check-unsaved")).toBeNull());
    expect(screen.getAllByText("(체크됨)")).toHaveLength(2);
    expect(calls.filter((c) => c.url.includes("/checks"))).toHaveLength(2);
  });

  it("저장된 체크가 그대로여도 마무리·다시 열기에 맞춰 막힘을 새로 읽는다", async () => {
    let blocked: string | null = null;
    const { calls } = serve(CHECKS, {
      [PATH]: () => ({ checks: { ...CHECKS, blocked } }),
      [`/v1/runs/${RUN.run_id}/project`]: { project: { id: "p-1" } },
      "/v1/outcomes": { docs: [rowOf(DOC, 2, "1")] },
    });
    const at = (status: string) => <FinalizePanel {...props} status={status} utilization={["other"]} utilizationSaved={["other"]} />;
    const { rerender } = renderWithProviders(at("final_reviewed"));
    const manual = await screen.findByRole("checkbox", { name: /아\. 매뉴얼/ });
    expect(manual).toBeEnabled();
    blocked = "마무리한 제안서입니다.";
    rerender(at("finalized"));
    expect(await screen.findByTestId("checks-blocked")).toHaveTextContent("마무리한 제안서입니다.");
    expect(screen.getByRole("checkbox", { name: /아\. 매뉴얼/ })).toBeDisabled();
    blocked = null;
    rerender(at("editing"));
    await waitFor(() => expect(screen.queryByTestId("checks-blocked")).toBeNull());
    expect(screen.getByRole("checkbox", { name: /아\. 매뉴얼/ })).toBeEnabled();
    expect(calls.filter((c) => c.url.includes("/checks"))).toHaveLength(3);
  });

  it("고른 것이 없으면 한 줄만", async () => {
    mockFetch({ [`/v1/runs/${RUN.run_id}/project`]: { project: { id: "p-1" } }, "/v1/outcomes": { docs: [] } });
    renderWithProviders(<FinalizePanel {...props} />);
    expect(await screen.findByText(/고른 예상 성과\(안\)가 없습니다/)).toBeInTheDocument();
    expect(screen.queryByTestId("checks-proposal")).toBeNull();
  });
});
