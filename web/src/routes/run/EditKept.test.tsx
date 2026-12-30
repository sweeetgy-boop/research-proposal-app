/** ④ 직접 수정 — 접속이 만료돼 화면이 내려가도 고치던 글을 잃지 않는다 (ADR 0142) */
import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes } from "react-router";
import { clearSession, setSession } from "@/auth/session";
import { takeEdit } from "@/features/draft/keptEdit";
import { mockFetch, problem, renderWithProviders } from "@/test/utils";
import RunLayout from "./RunLayout";
import Edit from "./Edit";
import draftFx from "@/test/fixtures/draft.json";
import reviewFx from "@/test/fixtures/draft_review.json";
import runFx from "@/test/fixtures/run_drafted.json";
import version1 from "@/test/fixtures/version1.json";

const id = runFx.run_id;
const open = async (version = 2) => {
  mockFetch({
    [`/v1/runs/${id}/draft?version=${version}`]: { ...version1, version },
    [`/v1/runs/${id}/draft/working`]: problem(404, "없음"),
    [`/v1/runs/${id}/draft-review`]: reviewFx,
    [`/v1/runs/${id}/draft`]: { ...draftFx, version },
    [`/v1/runs/${id}/changes`]: { total: 0, items: [] },
    [`/v1/runs/${id}`]: runFx,
  });
  const out = renderWithProviders(
    <Routes>
      <Route path="/runs/:id" element={<RunLayout />}>
        <Route path="edit" element={<Edit />} />
      </Route>
    </Routes>,
    { route: `/runs/${id}/edit`, path: "*" },
  );
  await screen.findAllByRole("radio", { name: "직접 수정" });
  return out;
};
const rewrite = async (text: string) => {
  await userEvent.click(screen.getAllByRole("radio", { name: "직접 수정" })[0]!);
  const box = screen.getByRole("textbox", { name: /문장 1 직접 수정/ });
  await userEvent.clear(box);
  await userEvent.type(box, text);
};

beforeEach(() => setSession("t", "staff", "직원", "aa"));
afterEach(() => {
  takeEdit(id);
  vi.unstubAllGlobals();
});

it("만료된 뒤 다시 로그인하면 이어 쓴다. 새 버전이 생겼으면 이어 붙이지 않고 알린다", async () => {
  let page = await open();
  await rewrite("만료되기 전 글");
  clearSession();
  page.unmount();
  setSession("u", "staff", "직원", "aa");
  page = await open();
  expect(await screen.findByDisplayValue("만료되기 전 글")).toBeInTheDocument();
  clearSession();
  page.unmount();
  setSession("v", "staff", "직원", "aa");
  await open(3);
  expect(await screen.findByText(/이어 붙이지 못했습니다/)).toBeInTheDocument();
  expect(screen.queryByDisplayValue("만료되기 전 글")).toBeNull();
});

it("로그인한 채 다른 화면으로 가면 남기지 않는다 — 서버의 임시 저장이 맡는다", async () => {
  const page = await open();
  await rewrite("옮기기 전 글");
  page.unmount();
  expect(takeEdit(id)).toBeNull();
});
