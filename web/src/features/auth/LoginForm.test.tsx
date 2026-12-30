/** 로그인하기 전에 다른 탭의 저장하지 못한 글을 묻는다 (ADR 0142) */
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { mockFetch } from "@/test/utils";
import { othersSettled } from "@/auth/beforeLogout";
import { LoginForm } from "./LoginForm";

vi.mock("@/auth/beforeLogout", async (real) => ({ ...(await real<object>()), othersSettled: vi.fn() }));
afterEach(() => vi.unstubAllGlobals());

it.each([[false], [true]])("다른 탭이 모두 저장했는가: %s", async (saved) => {
  vi.mocked(othersSettled).mockResolvedValue(saved);
  const { calls } = mockFetch({ "/v1/session": { csrf: "c", expires_in: 1, kind: "staff", label: "직원", account: "aa" } });
  const done = vi.fn();
  sessionStorage.clear();
  render(<LoginForm onSuccess={done} />);
  await userEvent.type(screen.getByLabelText("사번"), "X-1");
  const go = screen.getByRole("button", { name: "로그인" });
  await userEvent.click(go);
  if (!saved) {
    expect(await screen.findByText(/다른 탭에 저장하지 못한 글이 있습니다/)).toBeInTheDocument();
    expect(calls).toHaveLength(0);
    await userEvent.click(go);
  }
  await vi.waitFor(() => expect(done).toHaveBeenCalled());
  expect(calls).toHaveLength(1);
});
