/** 제안서 파일 올리기 — 동시에 읽는 파일이 많을 때(503, ADR 0113) 서버 문구가 그대로 보인다. 화면을 고치지 않고
 *  확인만 한다(보고서 패널과 같은 `ProblemBanner`). 자료는 모두 지어낸 것이다. */
import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { setSession } from "@/auth/session";
import { mockFetch, problem, renderWithProviders } from "@/test/utils";
import FeasibilityList from "./FeasibilityList";

const BUSY = "지금 올리는 파일이 많습니다. 잠시 뒤 다시 올려 주십시오.";

describe("한글 파일 올리기 — 올리는 파일이 많을 때", () => {
  it("503 이면 서버 문구를 보이고, 다시 누르면 다시 올린다", async () => {
    setSession("c1", "staff", "직원");
    let busy = true;
    const { calls } = mockFetch({
      "/v1/runs": { runs: [] },
      "/v1/feasibility/files": () =>
        busy
          ? problem(503, BUSY)
          : {
              doc: { doc_id: "d-cccccccccccc", kind: "feasibility_review", kind_label: "타당성 검토서", title: "타당성 검토서 — 시험", status: "draft", version: 1, updated_at: "2026-12-24T00:00:00+00:00", project: null, reviewed: false, origin: "upload" },
              found: [{ key: "title", title: "연구과제명", text: "시험 과제" }],
              not_found: [],
              unclear: [],
              truncated: false,
            },
      "/v1/feasibility": { docs: [] },
    });
    const { container } = renderWithProviders(<FeasibilityList />, { route: "/feasibility", path: "/feasibility" });
    const file = new File([new Uint8Array([0x50, 0x4b, 3, 4])], "proposal.hwpx", { type: "application/octet-stream" });
    await userEvent.upload(await screen.findByLabelText("제안서 파일"), file);
    await userEvent.click(screen.getByRole("button", { name: "파일 읽기" }));
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("잠시 사용할 수 없습니다");
    expect(alert).toHaveTextContent(BUSY);
    expect(container.textContent).not.toMatch(/503|busy|서버 오류/);
    const posts = () => calls.filter((c) => c.url.startsWith("/v1/feasibility/files")).length;
    expect(posts()).toBe(1); // 저절로 다시 보내지 않는다

    busy = false;
    await userEvent.click(screen.getByRole("button", { name: "파일 읽기" }));
    expect(await screen.findByText(/시험 과제/)).toBeInTheDocument();
    expect(screen.queryByText(BUSY)).not.toBeInTheDocument();
    expect(posts()).toBe(2);
  });
});
