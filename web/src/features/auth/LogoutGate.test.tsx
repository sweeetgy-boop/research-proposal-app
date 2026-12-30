/** 서버의 로그인을 끊지 못한 로그아웃을 새 페이지가 끝낸다 (ADR 0142) */
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { setPendingLogout } from "@/auth/session";
import { expectNoA11yViolations } from "@/test/utils";
import { LogoutGate } from "./LogoutGate";

const App = () => <p>로그인 전 화면</p>;
const gate = () => render(<LogoutGate><App /></LogoutGate>);
beforeEach(() => {
  sessionStorage.clear();
  window.name = "";
});
afterEach(() => vi.unstubAllGlobals());

it("남은 로그아웃이 없으면 바로 그리고 요청도 없다", () => {
  const fetch = vi.fn();
  vi.stubGlobal("fetch", fetch);
  gate();
  expect(screen.getByText("로그인 전 화면")).toBeInTheDocument();
  expect(screen.queryByRole("status")).toBeNull();
  expect(fetch).not.toHaveBeenCalled();
});

it("끊지 못하는 동안 로그인 전 화면을 보이지 않고, 다시 시도해 끊기면 보인다. 새로 고쳐도 같다", async () => {
  setPendingLogout("t");
  let up = false;
  vi.stubGlobal("fetch", vi.fn(() => (up ? Promise.resolve(new Response(null, { status: 204 })) : Promise.reject(new TypeError("offline")))));
  const { container, unmount } = gate();
  expect(screen.queryByText("로그인 전 화면")).toBeNull();
  expect(await screen.findByRole("heading", { name: "로그아웃을 끝내지 못했습니다" })).toBeInTheDocument();
  await expectNoA11yViolations(container);
  unmount();
  gate();
  await userEvent.click(await screen.findByRole("button", { name: "다시 시도" }));
  expect(await screen.findByRole("button", { name: "다시 시도" })).toBeInTheDocument();
  expect(screen.queryByText("로그인 전 화면")).toBeNull();
  up = true;
  await userEvent.click(screen.getByRole("button", { name: "다시 시도" }));
  expect(await screen.findByText("로그인 전 화면")).toBeInTheDocument();
  expect(sessionStorage.length).toBe(0);
});

it("갇히지 않는다 — 끊지 않고 계속할 수 있다", async () => {
  setPendingLogout("t");
  vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("offline")));
  gate();
  await userEvent.click(await screen.findByRole("button", { name: "끊지 않고 계속" }));
  expect(screen.getByText("로그인 전 화면")).toBeInTheDocument();
});

it("다른 탭의 일로 비워진 창이면 까닭을 말하고 닫을 수 있다", async () => {
  window.name = `rra-reopen:${Date.now()}`;
  gate();
  expect(screen.getByRole("status")).toHaveTextContent("이 창을 비웠습니다");
  await userEvent.click(screen.getByRole("button", { name: "닫기" }));
  expect(screen.queryByRole("status")).toBeNull();
});
