/** 제안서 표의 [전체 보기] — 제안서가 모여 있는 목록 화면으로 간다: 내 과제, 서버가 과제 폴더를 껐으면 내 제안서. */
import { screen, waitFor } from "@testing-library/react";
import type { RunState } from "@/api/types";
import { clearSession, setSession } from "@/auth/session";
import runsFx from "@/test/fixtures/runs.json";
import { mockFetch, renderWithProviders } from "@/test/utils";
import { RunTable } from "./RunTable";

const runs = runsFx.runs as unknown as RunState[];

beforeEach(() => setSession("c1", "staff", "직원"));
afterEach(() => {
  vi.unstubAllGlobals();
  clearSession();
});

describe("[전체 보기]", () => {
  it("과제 폴더가 켜져 있으면(스위치 칸이 없는 옛 서버 포함) 내 과제로", async () => {
    mockFetch({ "/healthz": { status: "ok" } });
    renderWithProviders(<RunTable runs={runs} title="최근 제안서" showAllLink />);
    expect(screen.getByRole("link", { name: "전체 보기" })).toHaveAttribute("href", "/projects");
  });

  it("서버가 과제 폴더를 껐으면 종전 내 제안서 목록으로", async () => {
    mockFetch({ "/healthz": { status: "ok", features: { projects: false } } });
    renderWithProviders(<RunTable runs={runs} title="최근 제안서" showAllLink />);
    await waitFor(() => expect(screen.getByRole("link", { name: "전체 보기" })).toHaveAttribute("href", "/runs"));
  });
});
