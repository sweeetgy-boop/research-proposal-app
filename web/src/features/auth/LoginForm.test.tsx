/** 로그인하기 전에 다른 탭에 남은 글을 알린다 (ADR 0142) */
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { mockFetch } from "@/test/utils";
import { askOthers } from "@/auth/beforeLogout";
import { LoginForm } from "./LoginForm";

vi.mock("@/auth/beforeLogout", async (real) => ({ ...(await real<object>()), askOthers: vi.fn() }));
afterEach(() => vi.unstubAllGlobals());

it.each([
  [{ ok: false, idea: false }, "다른 탭에 저장하지 못한 글이 있습니다."],
  [{ ok: true, idea: true }, "다른 탭에 새 제안서에 쓰던 글이 있습니다."],
  [{ ok: false, idea: true }, "다른 탭에 저장하지 못한 글과 새 제안서에 쓰던 글이 있습니다."],
  [{ ok: true, idea: false }, null],
])("다른 탭의 답 %o → %s", async (others, warning) => {
  vi.mocked(askOthers).mockResolvedValue(others);
  const { calls } = mockFetch({ "/v1/session": { csrf: "c", expires_in: 1, kind: "staff", label: "직원", account: "aa" } });
  const done = vi.fn();
  sessionStorage.clear();
  render(<LoginForm onSuccess={done} />);
  await userEvent.type(screen.getByLabelText("사번"), "X-1");
  const go = screen.getByRole("button", { name: "로그인" });
  await userEvent.click(go);
  if (warning) {
    expect(await screen.findByText(new RegExp(warning))).toBeInTheDocument();
    expect(calls).toHaveLength(0);
    await userEvent.click(go);
  }
  await vi.waitFor(() => expect(done).toHaveBeenCalled());
  expect(calls).toHaveLength(1);
});
