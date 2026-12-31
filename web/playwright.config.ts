import { defineConfig, devices } from "@playwright/test";

// e2e 는 백엔드 가짜 모드(RRA_FAKE_LLM=1)가 web/dist 를 서빙하는 상태로 돈다 (실제 CSP·쿠키·SSE 경로 그대로).
// 먼저 `npm run build`. 백엔드 실행 파일은 RRA_BIN(저장소 루트 기준, 기본 .venv/bin/rra), 포트는 RRA_E2E_PORT(기본 8010).
// 여러 worktree 에서 동시에 돌릴 때는 worktree 마다 다른 포트를 준다 — 같은 포트면 CI 가 아닌 곳에서는 이미 떠 있는
// 남의 서버(다른 코드)를 그대로 쓰게 된다(reuseExistingServer).
const PORT = Number(process.env.RRA_E2E_PORT ?? 8010);
/** 편집 화면 시험 전용 서버의 포트. 한 포트만 쓸 수 있는 곳에서는 RRA_E2E_ONLY=main, editor, new-shape 로 나눠 돌린다 */
const ONLY = process.env.RRA_E2E_ONLY ?? "";
const EDITOR_PORT = Number(process.env.RRA_E2E_EDITOR_PORT ?? (ONLY === "editor" ? PORT : PORT + 1));
/** 정기 보고서의 새 모양(ADR 0152)만 보는 서버 — 새 호의 모양은 서버의 설정이 정한다. PORT + 2 는 편집 화면을 끈 서버(edit-doc-off.spec.ts)의 것 */
const SHAPE_PORT = Number(process.env.RRA_E2E_SHAPE_PORT ?? (ONLY === "new-shape" ? PORT : PORT + 3));
const SHAPE_SPECS = /periodicals-new-shape\.spec\.ts$/;
/** 스위치를 켠 설정 사본이 필요한 시험 — 편집 화면과 연구보고서(ADR 0133·0140) */
const EDITOR_SPECS = /(editor|final-report|periodicals)(-.*)?\.spec\.ts$/;
const RRA_BIN = process.env.RRA_BIN ?? ".venv/bin/rra"; // 저장소 루트 기준 (webServer 가 cd .. 한 뒤 실행)
const TOKEN = process.env.RRA_E2E_TOKEN ?? "e2e-token-1234";
const FIGURE_DELAY = process.env.RRA_FAKE_FIGURE_DELAY ?? "3";

export default defineConfig({
  testDir: "./e2e",
  timeout: 60_000,
  expect: { timeout: 10_000 },
  fullyParallel: false,
  workers: 1,
  retries: 0,
  // CI 는 조각마다 결과를 파일로도 남긴다 — tools/ci_split.py 가 돌린 시험 수를 센다(ADR 0141)
  reporter: [
    ["list"],
    ["html", { open: "never" }],
    ...(process.env.RRA_E2E_JUNIT ? [["junit", { outputFile: process.env.RRA_E2E_JUNIT }] as const] : []),
  ],
  use: {
    baseURL: `http://127.0.0.1:${PORT}`,
    trace: "retain-on-failure",
    video: process.env.RRA_VIDEO ? "on" : "off",
    locale: "ko-KR",
  },
  projects: [
    ...(ONLY && ONLY !== "main" ? [] : [{ name: "chromium", use: { ...devices["Desktop Chrome"] }, testIgnore: EDITOR_SPECS }]),
    // 보면서 고치는 편집 화면(ADR 0133) — 한글 파일까지 보려면 양식이 있어야 해, 시험용 양식을 넣은 설정 사본으로 띄운 서버를 따로 쓴다
    ...(ONLY && ONLY !== "editor" ? [] : [{ name: "editor", use: { ...devices["Desktop Chrome"], baseURL: `http://127.0.0.1:${EDITOR_PORT}` }, testMatch: EDITOR_SPECS, testIgnore: SHAPE_SPECS }]),
    ...(ONLY && ONLY !== "new-shape" ? [] : [{ name: "new-shape", use: { ...devices["Desktop Chrome"], baseURL: `http://127.0.0.1:${SHAPE_PORT}` }, testMatch: SHAPE_SPECS }]),
    // 사파리 엔진은 손으로만 돌린다: RRA_E2E_WEBKIT=1 npx playwright test --project=editor-webkit (CI 는 chromium 만 받는다). 정기 보고서는 기간마다 호가 하나라 editor 와 같은 서버에서 이어 돌리지 않는다
    ...(process.env.RRA_E2E_WEBKIT
      ? [{ name: "editor-webkit", use: { ...devices["Desktop Safari"], baseURL: `http://127.0.0.1:${EDITOR_PORT}` }, testMatch: EDITOR_SPECS, testIgnore: SHAPE_SPECS }]
      : []),
  ],
  webServer: [
    ...(ONLY && ONLY !== "main" ? [] : [{
      // 가짜 그림은 장마다 잠깐 기다린다(ADR 0045) — 초안이 먼저 보이고 "그림 준비 중" 카드가 보이는 흐름을 그대로 시험한다
      command: `cd .. && RRA_FAKE_LLM=1 RRA_FAKE_FIGURE_DELAY=${FIGURE_DELAY} RRA_API_TOKEN=${TOKEN} RRA_STATIC_DIR=web/dist ${RRA_BIN} api --port ${PORT}`,
      url: `http://127.0.0.1:${PORT}/healthz`,
      reuseExistingServer: !process.env.CI,
      timeout: 60_000,
    }]),
    ...[
      { only: "editor", port: EDITOR_PORT, shape: "" },
      { only: "new-shape", port: SHAPE_PORT, shape: " new-shape" },
    ].filter((x) => !ONLY || ONLY === x.only).map(({ port, shape }) => ({
      command: `exec node e2e/editor-server.mjs ${port}${shape}`,
      env: { RRA_FAKE_LLM: "1", RRA_FAKE_FIGURE_DELAY: "0", RRA_API_TOKEN: TOKEN, RRA_STATIC_DIR: "web/dist", RRA_BIN },
      url: `http://127.0.0.1:${port}/healthz`,
      reuseExistingServer: false, // 남의 서버(양식 없음)를 쓰지 않게
      gracefulShutdown: { signal: "SIGTERM" as const, timeout: 5_000 },
      timeout: 60_000,
    })),
  ],
});
