/** 떠나기 전에 묻기 — 링크·뒤로 가기·머물기 뒤 다시 쌓기·저장 뒤 빼기 */
import * as React from "react";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { BrowserRouter, Link, Route, Routes } from "react-router";
import { afterEach, beforeEach, expect, test } from "vitest";
import { askedToLeave, useLeaveGuard } from "./useLeaveGuard";

const MARK = "rraLeaveGuard";
const stacked = () => !!(history.state as Record<string, unknown> | null)?.[MARK];

function Writing() {
  const [dirty, setDirty] = React.useState(true);
  const { asking, leave, stay } = useLeaveGuard(dirty);
  return (
    <>
      <h1>쓰는 화면</h1>
      <Link to="/other">다른 화면</Link>
      <button onClick={() => setDirty(false)}>저장</button>
      <button onClick={() => setDirty(true)}>고치기</button>
      {asking && (
        <div role="alertdialog">
          <button onClick={leave}>떠나기</button>
          <button onClick={stay}>머물기</button>
        </div>
      )}
    </>
  );
}
const open = () =>
  render(
    <BrowserRouter>
      <Routes>
        <Route path="/before" element={<Link to="/write">쓰러 가기</Link>} />
        <Route path="/write" element={<Writing />} />
        <Route path="/other" element={<h1>다른 화면입니다</h1>} />
      </Routes>
    </BrowserRouter>,
  );
const press = (name: string) => fireEvent.click(screen.getByRole("button", { name }));
const back = () => act(() => history.back());
const dialog = () => screen.queryByRole("alertdialog");
const settle = () => act(() => new Promise((r) => setTimeout(r, 60)));

beforeEach(() => {
  history.scrollRestoration = "auto";
  history.pushState({}, "", "/before");
  open();
  fireEvent.click(screen.getByRole("link", { name: "쓰러 가기" }));
});
afterEach(async () => {
  cleanup();
  await new Promise((r) => setTimeout(r, 60)); // 늦게 오는 popstate 가 다음 시험에 섞이지 않게
});

test("뒤로 가기는 떠나지 않고 묻는다 — 머물면 다시 쌓아 다음 뒤로 가기도 묻는다", async () => {
  for (let i = 0; i < 2; i++) {
    expect(stacked()).toBe(true);
    back();
    await waitFor(() => expect(dialog()).not.toBeNull());
    expect(location.pathname).toBe("/write");
    press("머물기");
    expect(dialog()).toBeNull();
  }
  expect(stacked()).toBe(true);
});

test("뒤로 가기에서 떠나면 앞 화면으로 가고 스크롤 되돌리기를 돌려준다", async () => {
  back();
  await waitFor(() => expect(dialog()).not.toBeNull());
  press("떠나기");
  await screen.findByRole("link", { name: "쓰러 가기" });
  await settle();
  expect(history.scrollRestoration).toBe("auto");
});

test("링크로 떠나면 쌓아 둔 칸을 바꿔 치운다 — 뒤로 가기 한 번이면 쓰던 화면이고 스크롤 되돌리기도 돌아온다", async () => {
  expect(history.scrollRestoration).toBe("manual");
  const length = history.length;
  fireEvent.click(screen.getByRole("link", { name: "다른 화면" }));
  expect(dialog()).not.toBeNull();
  press("떠나기");
  await screen.findByRole("heading", { name: "다른 화면입니다" });
  await settle();
  expect(history.length).toBe(length);
  expect(stacked()).toBe(false);
  expect(history.scrollRestoration).toBe("auto");
  back();
  await screen.findByRole("heading", { name: "쓰는 화면" });
});

test("저장하면 쌓아 둔 칸을 뺀다 — 뒤로 가기 한 번으로 앞 화면이다", async () => {
  press("저장");
  await waitFor(() => expect(stacked()).toBe(false));
  await waitFor(() => expect(history.scrollRestoration).toBe("auto"));
  expect(dialog()).toBeNull();
  back();
  await screen.findByRole("link", { name: "쓰러 가기" });
});

test("묻는 동안 저장이 끝나면 창을 닫고, 다시 고쳐도 저절로 열리지 않는다", async () => {
  fireEvent.click(screen.getByRole("link", { name: "다른 화면" }));
  expect(dialog()).not.toBeNull();
  press("저장");
  expect(dialog()).toBeNull();
  await settle();
  press("고치기");
  expect(dialog()).toBeNull();
  expect(stacked()).toBe(true);
});

test("떠나기로 한 뒤의 뒤로 가기는 다시 묻지 않는다", async () => {
  back();
  await waitFor(() => expect(dialog()).not.toBeNull());
  let asked = 0;
  const seen = new MutationObserver(() => void (dialog() && asked++));
  press("떠나기");
  seen.observe(document.body, { childList: true, subtree: true });
  await screen.findByRole("link", { name: "쓰러 가기" });
  await settle();
  seen.disconnect();
  expect(asked).toBe(0);
});

test("코드로 옮기는 곳도 먼저 묻는다 — 쓰던 것이 없으면 묻지 않는다", async () => {
  let asked = false;
  act(() => void (asked = askedToLeave("/other")));
  expect(asked).toBe(true);
  expect(dialog()).not.toBeNull();
  press("떠나기");
  await screen.findByRole("heading", { name: "다른 화면입니다" });
  expect(askedToLeave("/before")).toBe(false);
});

test("이 창에서 처음 연 화면이면 뒤로 가서 떠날 때 홈으로 간다", async () => {
  cleanup();
  await new Promise((r) => setTimeout(r, 60));
  history.pushState({}, "", "/write"); // 라우터가 매긴 차례가 없는 칸 — 새 창에서 바로 연 것
  render(
    <BrowserRouter>
      <Routes>
        <Route path="/" element={<h1>홈</h1>} />
        <Route path="/write" element={<Writing />} />
      </Routes>
    </BrowserRouter>,
  );
  back();
  await waitFor(() => expect(dialog()).not.toBeNull());
  press("떠나기");
  await screen.findByRole("heading", { name: "홈" });
});

test("⌘·Ctrl·Shift 클릭은 새 창이므로 묻지 않는다", () => {
  const link = screen.getByRole("link", { name: "다른 화면" });
  link.addEventListener("click", (e) => e.preventDefault());
  for (const key of ["metaKey", "ctrlKey", "shiftKey"]) fireEvent.click(link, { [key]: true });
  expect(dialog()).toBeNull();
});
