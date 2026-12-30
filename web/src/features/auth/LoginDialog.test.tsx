/** [지우고 로그아웃] 은 누르는 즉시 창을 닫고 한 번만 보낸다 (ADR 0142) */
import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import * as api from "@/api/endpoints";
import * as before from "@/auth/beforeLogout";
import { renderWithProviders } from "@/test/utils";
import { LoginDialogProvider } from "./LoginDialog";
import { LoginDialogContext } from "./loginContext";

afterEach(() => vi.restoreAllMocks());

it("답이 늦어도 물음 창은 바로 닫히고, 두 번 눌러도 요청은 한 번이다", async () => {
  vi.spyOn(before, "leftovers").mockResolvedValue({ unsaved: null, idea: "here" });
  const logout = vi.spyOn(api, "logout").mockReturnValue(new Promise(() => undefined)); // 답이 오지 않는다
  renderWithProviders(
    <LoginDialogProvider>
      <LoginDialogContext.Consumer>{(c) => <button onClick={() => void c?.logoutTo("/")}>나가기</button>}</LoginDialogContext.Consumer>
    </LoginDialogProvider>,
    { route: "/", path: "*" },
  );
  await userEvent.click(screen.getByRole("button", { name: "나가기" }));
  const leave = await screen.findByRole("button", { name: "지우고 로그아웃" });
  leave.click();
  leave.click();
  expect(await screen.findByText("로그아웃하는 중입니다…")).toBeInTheDocument();
  expect(screen.queryByRole("dialog", { name: /쓰던 글/ })).toBeNull();
  expect(logout).toHaveBeenCalledTimes(1);
});
