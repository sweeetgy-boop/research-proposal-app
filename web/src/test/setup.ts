import "@testing-library/jest-dom/vitest";
import { afterAll, afterEach } from "vitest";
import { cleanup } from "@testing-library/react";

// 시험이 끝난 뒤에도 남은 타이머(알림 닫기 4~8초, 입력 지연, 자동 저장 등)가 시험 환경을 치운 뒤에 돌면
// React 가 window 를 읽다가 "ReferenceError: window is not defined" 를 던지고, 시험이 모두 통과해도
// Vitest 가 실패로 처리한다(2026-12-11 ProblemCardFlow·2026-12-20 PolicyReentry, CI 간헐 실패).
// 그래서 시험이 만든 타이머를 기억해 두었다가 화면을 치운 뒤 모두 멈춘다.
// 가짜 타이머(vi.useFakeTimers)는 이 위에 덮였다가 되돌아오므로 영향이 없다.
type TimerFn = (handler: unknown, ms?: number, ...args: unknown[]) => unknown;
type ClearFn = (id?: unknown) => void;
const TRACKED = Symbol.for("rra.test.trackedTimers");
interface TimerHost {
  setTimeout: TimerFn;
  clearTimeout: ClearFn;
  setInterval: TimerFn;
  clearInterval: ClearFn;
  [TRACKED]?: boolean;
}
const pending = new Map<unknown, () => void>();

function trackTimers(target: object) {
  const host = target as TimerHost;
  if (host[TRACKED]) return;
  host[TRACKED] = true;
  const { setTimeout: setT, clearTimeout: clearT, setInterval: setI, clearInterval: clearI } = host;
  host.setTimeout = (handler, ms, ...args) => {
    const run = (...a: unknown[]) => {
      pending.delete(id);
      if (typeof handler === "function") (handler as (...x: unknown[]) => void)(...a);
    };
    const id = setT.call(host, run, ms, ...args);
    pending.set(id, () => clearT.call(host, id));
    return id;
  };
  host.clearTimeout = (id) => {
    pending.delete(id);
    clearT.call(host, id);
  };
  host.setInterval = (handler, ms, ...args) => {
    const id = setI.call(host, handler, ms, ...args);
    pending.set(id, () => clearI.call(host, id));
    return id;
  };
  host.clearInterval = (id) => {
    pending.delete(id);
    clearI.call(host, id);
  };
}

function clearPendingTimers() {
  for (const stop of pending.values()) stop();
  pending.clear();
}

trackTimers(globalThis);
if (typeof window !== "undefined" && (window as object) !== globalThis) trackTimers(window);

afterEach(() => {
  cleanup();
  clearPendingTimers();
});
afterAll(() => clearPendingTimers());

// jsdom 에 없는 것들
if (!("matchMedia" in window)) {
  Object.defineProperty(window, "matchMedia", {
    writable: true,
    value: (query: string) => ({
      matches: false,
      media: query,
      onchange: null,
      addEventListener: () => undefined,
      removeEventListener: () => undefined,
      addListener: () => undefined,
      removeListener: () => undefined,
      dispatchEvent: () => false,
    }),
  });
}
if (!HTMLDialogElement.prototype.showModal) {
  HTMLDialogElement.prototype.showModal = function () {
    this.setAttribute("open", "");
  };
  HTMLDialogElement.prototype.close = function () {
    this.removeAttribute("open");
    this.dispatchEvent(new Event("close"));
  };
}
