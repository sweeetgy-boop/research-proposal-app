/** 문서 다듬기 올리기 — 동시에 읽는 파일이 많을 때(503, ADR 0113) 서버 문구가 그대로 보인다. 화면을 고치지 않고
 *  확인만 한다(보고서 패널과 같은 `ProblemBanner`). 자료는 모두 지어낸 것이다. */
import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { setSession } from "@/auth/session";
import { mockFetch, problem, renderWithProviders } from "@/test/utils";
import RefineList from "./RefineList";

const BUSY = "지금 올리는 파일이 많습니다. 잠시 뒤 다시 올려 주십시오.";

describe("문서 다듬기 올리기 — 올리는 파일이 많을 때", () => {
  it("503 이면 서버 문구를 보이고 화면은 그대로, 저절로 다시 보내지 않는다", async () => {
    setSession("c1", "staff", "직원");
    const { calls } = mockFetch({
      "/v1/refine/files": () => problem(503, BUSY),
      "/v1/refine": { docs: [] },
    });
    const { container } = renderWithProviders(<RefineList />, { route: "/refine", path: "/refine" });
    const file = new File([new Uint8Array([0x50, 0x4b, 3, 4])], "proposal.hwpx", { type: "application/octet-stream" });
    await userEvent.upload(await screen.findByLabelText("제안서 파일"), file);
    await userEvent.click(screen.getByRole("button", { name: "파일 올리고 점검하기" }));
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("잠시 사용할 수 없습니다");
    expect(alert).toHaveTextContent(BUSY);
    expect(container.textContent).not.toMatch(/503|busy|서버 오류/);
    expect(screen.getByRole("button", { name: "파일 올리고 점검하기" })).toBeEnabled(); // 다시 올릴 수 있다
    expect(calls.filter((c) => c.url.startsWith("/v1/refine/files")).length).toBe(1);
  });
});
