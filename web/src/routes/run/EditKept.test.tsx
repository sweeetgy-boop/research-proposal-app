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
    [`/v1/runs/${id}/draft?version=2`]: { ...version1, version: 2 },
    [`/v1/runs/${id}/draft?version=3`]: { ...version1, version: 3, sections: version1.sections.map((x) => ({ ...x, sentences: x.sentences.map((y) => ({ ...y, text: `${y.text} 다른 창` })) })) },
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

it("만료된 뒤 다시 로그인하면 이어 쓴다. 새 버전이 생겼어도 글을 잃지 않고 알린다", async () => {
  let page = await open();
  await rewrite("만료되기 전 글");
  clearSession();
  page.unmount();
  const holds = () => !window.dispatchEvent(new Event("beforeunload", { cancelable: true }));
  expect(holds()).toBe(true); // 서버가 맡지 못한 글이 이 창에만 있다 — 창을 닫지 않게 붙잡는다
  setSession("u", "staff", "직원", "aa");
  page = await open();
  expect(await screen.findByDisplayValue("만료되기 전 글")).toBeInTheDocument();
  expect(holds()).toBe(false); // 다시 이 화면과 서버가 맡는다
  clearSession();
  page.unmount();
  setSession("v", "staff", "직원", "aa");
  await open(3);
  expect(await screen.findByTestId("newer-version")).toHaveTextContent("다른 창에서 v3 버전이 저장되었습니다");
  expect(screen.getByDisplayValue("만료되기 전 글")).toBeInTheDocument();
});

it("로그인한 채 다른 화면으로 가면 남기지 않는다 — 서버의 임시 저장이 맡는다", async () => {
  const page = await open();
  await rewrite("옮기기 전 글");
  page.unmount();
  expect(takeEdit(id)).toBeNull();
});
