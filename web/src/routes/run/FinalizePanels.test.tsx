/** ⑥ 최종 마무리 화면의 패널 자리(slot "finalize")와 별첨 알림 (ADR 0116).
 *  - 자리에 패널을 건 기능이 없으면 화면이 전과 같다(구조로 단언 — 양식의 자식 순서, 패널·별첨 줄 없음)
 *  - 가짜 패널을 걸면 [HWPX 내려받기] 단추 위에 보이고 자리의 값을 받는다
 *  - 패널 안의 Enter·제출 단추가 마무리 양식을 내지 않는다
 *  - 마무리 응답·점검 응답의 "별첨 n건"·"붙이지 못함"이 기존 점검 알림 자리에 보인다
 *  시험의 패널·별첨 제목은 지어낸 것이다. */
import { fireEvent, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes } from "react-router";
import { keys } from "@/api/hooks";
import { mockFetch, problem, renderWithProviders } from "@/test/utils";
import type { FeatureManifest, PanelSlotProps } from "@/app/feature";
import { RegistryProvider } from "@/app/RegistryProvider";
import { buildRegistry } from "@/app/registry";
import { dropRatings, takeRating } from "@/features/ratings/ask";
import Finalize from "./Finalize";
import RunLayout from "./RunLayout";
import draftFx from "@/test/fixtures/draft.json";
import runFx from "@/test/fixtures/run_final_reviewed.json";
import checkFx from "@/test/fixtures/render_check.json";

const id = runFx.run_id;
const clicked = vi.fn();
const FakePanel = ({ runId, version, status }: PanelSlotProps["finalize"]) => (
  <div>
    <p>가짜 마무리 패널 {runId} v{String(version)} {status}</p>
    <label>
      가짜 칸
      <input aria-label="가짜 칸" defaultValue="" />
    </label>
    <textarea aria-label="가짜 여러 줄" defaultValue="" />
    <input type="checkbox" aria-label="가짜 넣기" />
    <input type="radio" name="fake-pick" value="a" aria-label="가짜 고름 가" />
    <input type="radio" name="fake-pick" value="b" aria-label="가짜 고름 나" />
    <select aria-label="가짜 고르기" defaultValue="1">
      <option value="1">하나</option>
      <option value="2">둘</option>
    </select>
    {/* type 을 적지 않은 단추 — 양식 안에서는 제출 단추다 */}
    <button onClick={clicked}>가짜 단추</button>
  </div>
);
const PlanOnly = () => <p>연구계획서 자리 패널</p>;

const NONE: FeatureManifest[] = [{ id: "alpha", panels: [{ slot: "plan", id: "p", element: PlanOnly }] }];
const WITH: FeatureManifest[] = [
  ...NONE,
  { id: "beta", panels: [{ slot: "finalize", id: "fake", element: FakePanel, order: 20 }] },
  { id: "gamma", panels: [{ slot: "finalize", id: "first", element: () => <p>먼저 오는 패널</p>, order: 10 }] },
];

/** 서버는 점검 결과를 ASCII 로만 싣는다(한글은 \\uXXXX) — 응답 머리에는 그 꼴만 들어간다 */
const ascii = (value: object) => JSON.stringify(value).replace(/[\u0080-\uffff]/g, (ch) => "\\u" + ch.charCodeAt(0).toString(16).padStart(4, "0"));

function finalizeResponse(check: object) {
  return () =>
    new Response(new Blob(["hwpx"]), {
      status: 200,
      headers: {
        "content-disposition": `attachment; filename="proposal-${id}-v3.hwpx"`,
        "x-rra-version": "3",
        "x-rra-status": "finalized",
        "x-rra-check": ascii(check),
      },
    });
}

// 확인 전 그림이 있으면 마무리 전에 한 번 더 묻는다 — 이 시험은 그 단계를 보지 않는다
const DRAFT = { ...draftFx, figures: [] };

function show(manifests: FeatureManifest[], extra: Record<string, unknown> = {}) {
  const fetched = mockFetch({
    [`/v1/runs/${id}`]: runFx,
    [`/v1/runs/${id}/draft`]: DRAFT,
    [`/v1/runs/${id}/render-check`]: checkFx,
    ...extra,
  });
  const view = renderWithProviders(
    <RegistryProvider registry={buildRegistry(manifests, { strict: true })}>
      <Routes>
        <Route path="/runs/:id" element={<RunLayout />}>
          <Route path="finalize" element={<Finalize />} />
        </Route>
      </Routes>
    </RegistryProvider>,
    { route: `/runs/${id}/finalize`, path: "*" },
  );
  return { ...fetched, ...view };
}

/** 패널이 없을 때 마무리 양식의 자식 — 머리, 선택형 확정, 제안자 정보, 단추 줄 */
const BASE = ["DIV", "FIELDSET", "FIELDSET", "DIV"];
const posts = (calls: { url: string; init?: RequestInit }[]) => calls.filter((c) => c.init?.method === "POST").map((c) => c.url);

beforeEach(() => {
  clicked.mockClear();
  vi.stubGlobal("URL", Object.assign(URL, { createObjectURL: vi.fn(() => "blob:fake"), revokeObjectURL: vi.fn() }));
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => undefined);
});
afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("⑥ 최종 마무리 — 패널 자리", () => {
  it("자리에 건 패널이 없으면 화면 구조가 전과 같다", async () => {
    const { container } = show(NONE);
    const button = await screen.findByRole("button", { name: "HWPX 내려받기" });
    await screen.findByText(/알림 2건/);
    const form = button.closest("form")!;
    // 양식의 자식: 머리 · 선택형 확정 · 제안자 정보 · 단추 줄 — 그 사이에 아무것도 끼지 않는다
    expect([...form.children].map((el) => el.tagName)).toEqual(BASE);
    expect(form.lastElementChild).toContainElement(button);
    expect(form.lastElementChild!.children).toHaveLength(1); // 단추뿐 (마무리 전 — 상태 글 없음)
    expect(container.querySelector("[data-panel]")).toBeNull();
    expect(container.querySelector("[data-panel-slot]")).toBeNull();
    expect(container.querySelector("[data-appendix-planned]")).toBeNull();
    expect(screen.queryByText("연구계획서 자리 패널")).toBeNull(); // 다른 자리의 패널은 여기 오지 않는다
    expect(container.textContent).not.toContain("별첨");
    const aside = container.querySelector("aside section")!;
    expect([...aside.children].map((el) => el.tagName)).toEqual(["H2", "DIV"]); // 점검 제목 + 알림 목록뿐
  });

  it("가짜 패널을 걸면 [HWPX 내려받기] 단추 위에 순서대로 보이고 자리의 값을 받는다", async () => {
    const { container } = show(WITH);
    const panel = await screen.findByText(`가짜 마무리 패널 ${id} v${runFx.draft_version} final_reviewed`);
    const button = screen.getByRole("button", { name: "HWPX 내려받기" });
    const form = button.closest("form")!;
    // 전과 같은 자식들 + 단추 줄 바로 앞에 패널 둘
    expect([...form.children].map((el) => el.tagName)).toEqual([...BASE.slice(0, -1), "SECTION", "SECTION", "DIV"]);
    const slots = [...container.querySelectorAll('[data-panel-slot="finalize"]')];
    expect(slots.map((el) => el.getAttribute("data-panel"))).toEqual(["first", "fake"]);
    expect(panel.compareDocumentPosition(button) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy(); // 단추가 패널 뒤
    expect(form.lastElementChild).toContainElement(button);
    // 마무리할 버전을 고르면 패널이 받는 값도 바뀐다
    const other = draftFx.versions.find((v) => v !== runFx.draft_version)!;
    await screen.findByRole("option", { name: `v${other}` });
    await userEvent.selectOptions(screen.getByLabelText("마무리할 버전"), String(other));
    expect(await screen.findByText(`가짜 마무리 패널 ${id} v${other} final_reviewed`)).toBeInTheDocument();
  });

  it("패널 안의 Enter·제출 단추는 마무리 양식을 내지 않는다(패널의 동작은 그대로)", async () => {
    const { calls } = show(WITH);
    const input = await screen.findByLabelText("가짜 칸");
    // Enter 의 기본 동작(양식 제출)을 틀이 막는다 — fireEvent 는 막혔으면 false 를 돌려준다
    expect(fireEvent.keyDown(input, { key: "Enter" })).toBe(false);
    expect(fireEvent.keyDown(input, { key: "a" })).toBe(true);
    expect(fireEvent.keyDown(screen.getByLabelText("가짜 여러 줄"), { key: "Enter" })).toBe(true); // 줄바꿈은 그대로
    await userEvent.type(input, "한 자씩{Enter}");
    expect(input).toHaveValue("한 자씩");
    await userEvent.click(screen.getByRole("button", { name: "가짜 단추" }));
    expect(clicked).toHaveBeenCalledTimes(1); // 패널의 단추는 눌렸다
    expect(posts(calls)).toEqual([]); // 마무리 요청은 나가지 않았다
    // 패널 밖의 진짜 단추는 그대로 마무리한다
    await userEvent.click(screen.getByRole("button", { name: "HWPX 내려받기" }));
    await waitFor(() => expect(posts(calls)).toEqual([`/v1/runs/${id}/finalize`]));
  });

  it.each(["가짜 넣기", "가짜 고름 가", "가짜 고르기"])("패널의 %s 칸에서 Enter 를 눌러도 마무리하지 않는다", async (label) => {
    const { calls } = show(WITH);
    const field = await screen.findByLabelText(label);
    await screen.findByText(/알림 2건/);
    expect(fireEvent.keyDown(field, { key: "Enter" })).toBe(false); // 브라우저의 양식 제출을 막았다
    field.focus();
    await userEvent.keyboard("{Enter}");
    expect(posts(calls)).toEqual([]);
  });

  it("체크박스·라디오를 Space 로 켜고 끄기는 그대로다", async () => {
    const { calls } = show(WITH);
    const box = await screen.findByLabelText("가짜 넣기");
    expect(fireEvent.keyDown(box, { key: " " })).toBe(true); // 막지 않는다
    box.focus();
    await userEvent.keyboard(" ");
    expect(box).toBeChecked();
    await userEvent.keyboard(" ");
    expect(box).not.toBeChecked();
    const radio = screen.getByLabelText("가짜 고름 나");
    radio.focus();
    await userEvent.keyboard(" ");
    expect(radio).toBeChecked();
    expect(posts(calls)).toEqual([]);
  });

  it("서버가 끈 기능의 패널은 그리지 않는다", async () => {
    const { container, qc } = show(WITH);
    await screen.findByText("먼저 오는 패널");
    expect(screen.getByText(/가짜 마무리 패널/)).toBeInTheDocument(); // 스위치를 모르면 켜진 것으로 그린다
    qc.setQueryData(keys.health, { status: "ok", features: { beta: false } }); // 화면 틀이 받아 온 스위치
    await waitFor(() => expect(screen.queryByText(/가짜 마무리 패널/)).toBeNull());
    expect([...container.querySelectorAll("[data-panel]")].map((el) => el.getAttribute("data-panel"))).toEqual(["first"]);
  });
});

describe("⑥ 최종 마무리 — 별첨 알림", () => {
  it("마무리 응답이 알려 준 '별첨 n건 포함'을 점검 알림 자리에 보인다", async () => {
    const check = { ...checkFx, appendices: ["가짜 산출내역(안)"], appendix_failed: [] };
    const { calls } = show(NONE, { [`/v1/runs/${id}/finalize`]: finalizeResponse(check) });
    await userEvent.click(await screen.findByRole("button", { name: "HWPX 내려받기" }));
    expect(await screen.findByText(/v3 파일 생성 · 렌더 점검 알림 2건 · 별첨 1건 포함/)).toBeInTheDocument();
    expect(screen.queryByText(/붙이지 못했습니다/)).toBeNull();
    expect(posts(calls)).toEqual([`/v1/runs/${id}/finalize`]);
  });

  it("붙이지 못한 별첨은 경고로 알린다 — 내려받기는 됐다", async () => {
    const note = "별첨 '가짜 산출내역(안)'을(를) 붙이지 못했습니다 — 제안서는 이 별첨 없이 나갑니다.";
    const check = { ...checkFx, count: 3, notes: [note, ...checkFx.notes], appendices: [], appendix_failed: ["가짜 산출내역(안)"] };
    show(NONE, { [`/v1/runs/${id}/finalize`]: finalizeResponse(check) });
    await userEvent.click(await screen.findByRole("button", { name: "HWPX 내려받기" }));
    expect(await screen.findByText("별첨 1건을 붙이지 못했습니다")).toBeInTheDocument();
    expect(screen.getByText(/내려받은 파일에는 이 별첨이 없습니다/)).toHaveTextContent("가짜 산출내역(안)");
    const status = screen.getByText(/v3 파일 생성/);
    expect(status).toHaveTextContent("렌더 점검 알림 3건");
    expect(status).not.toHaveTextContent("별첨");
  });

  it("내려받은 뒤에만 제안서로 평가 신호를 보낸다 — 실패하면 묻지 않는다 (ADR 0131)", async () => {
    dropRatings();
    const answers = [() => problem(500, "실패"), finalizeResponse({ ...checkFx })];
    show(NONE, { [`/v1/runs/${id}/finalize`]: () => answers.shift()!() });
    const button = await screen.findByRole("button", { name: /HWPX 내려받기/ });
    await userEvent.click(button);
    await waitFor(() => expect(answers).toHaveLength(1));
    await waitFor(() => expect(screen.getByRole("button", { name: /HWPX 내려받기/ })).toBeEnabled());
    expect(takeRating()).toBeUndefined();
    await userEvent.click(screen.getByRole("button", { name: /HWPX 내려받기/ }));
    await waitFor(() => expect(takeRating()).toEqual({ source: "run", id }));
  });

  it("별첨이 없는 응답이면 종전 문구 그대로", async () => {
    show(NONE, { [`/v1/runs/${id}/finalize`]: finalizeResponse(checkFx) });
    await userEvent.click(await screen.findByRole("button", { name: "HWPX 내려받기" }));
    const status = await screen.findByText(/v3 파일 생성/);
    expect(status.textContent).toBe("v3 파일 생성 · 렌더 점검 알림 2건");
  });

  it("제출 전 점검이 알려 준 '붙을 별첨'을 점검 칸에 보인다", async () => {
    const { container } = show(NONE, { [`/v1/runs/${id}/render-check`]: { ...checkFx, appendices: ["가짜 산출내역(안)", "둘째 별첨"], appendix_failed: [] } });
    const line = await waitFor(() => {
      const el = container.querySelector("[data-appendix-planned]");
      expect(el).not.toBeNull();
      return el!;
    });
    expect(line).toHaveTextContent("별첨 2건이 파일 끝에 붙습니다: 가짜 산출내역(안), 둘째 별첨");
    expect(line.closest("section")).toHaveAccessibleName("렌더 전 점검");
  });
});

describe("⑥ 최종 마무리 — 실용화 계획은 직접 체크한 것만 (ADR 0123)", () => {
  const NOTE = "실용화 계획(가~차)에 체크한 항목이 없어 빈칸으로 나갑니다. AI 제안은 직접 체크해야 문서에 들어갑니다.";
  const check = { ...checkFx, count: checkFx.count + 1, notes: [...checkFx.notes, NOTE], unchecked: NOTE };
  const withConfirmed = (ids: string[]) => ({
    ...DRAFT,
    sections: DRAFT.sections.map((s) =>
      s.key === "utilization" && s.choices ? { ...s, choices: { ...s.choices, confirmed: s.choices.options.filter((o) => ids.includes(o.id)) } } : s,
    ),
  });
  const box = (name: RegExp) => screen.findByRole("checkbox", { name });
  const sent = async (calls: { url: string; init?: RequestInit }[]) => {
    await userEvent.click(screen.getByRole("button", { name: "HWPX 내려받기" }));
    await waitFor(() => expect(posts(calls)).toHaveLength(1));
    return JSON.parse(String(calls.find((c) => c.url.endsWith("/finalize"))?.init?.body)) as { utilization: string[] | null; task_type: string };
  };
  const done = { [`/v1/runs/${id}/finalize`]: finalizeResponse({ count: 0 }) };

  it("AI 제안은 글로만 — 체크 없음을 한 번만 알리고 막지 않으며 null 로 보낸다", async () => {
    const { calls } = show(NONE, { [`/v1/runs/${id}/render-check`]: check, ...done });
    expect(await box(/^사\. 컴퓨터/)).not.toBeChecked();
    expect(screen.getByText(/\(AI 제안: 마\. .*사\. 컴퓨터 프로그램의 개발 및 제공\)/)).toBeInTheDocument();
    await screen.findByText(/알림 2건/); // 옆 점검 목록의 건수·줄에는 다시 세지 않는다
    expect(screen.getAllByText(/체크한 항목이 없/)).toHaveLength(1);
    expect(screen.getByTestId("utilization-none")).toHaveAttribute("role", "status");
    const body = await sent(calls);
    expect(body.utilization).toBeNull();
    expect(body.task_type).toBe("applied"); // 과제유형은 종전처럼 제안값
  });

  it("직접 체크하면 안내가 사라지고 그것만 보낸다", async () => {
    const { calls } = show(NONE, done);
    await userEvent.click(await box(/^아\. 매뉴얼/));
    expect(screen.queryByTestId("utilization-none")).toBeNull();
    expect((await sent(calls)).utilization).toEqual(["manual"]);
  });

  it("확정한 것은 체크로 보이고, 모두 풀면 빈 목록으로 보낸다", async () => {
    const { calls } = show(NONE, { [`/v1/runs/${id}/draft`]: withConfirmed(["commercialization"]), ...done });
    const row = await box(/^차\. 실용화계획 있음/);
    expect(row).toBeChecked();
    expect(screen.queryByTestId("utilization-none")).toBeNull();
    await userEvent.click(row);
    expect(screen.getByTestId("utilization-none")).toBeInTheDocument();
    expect((await sent(calls)).utilization).toEqual([]);
  });

  it("고르는 사이 패널이 체크를 더하면 바로 보이고, 내려받을 때 지워지지 않는다", async () => {
    let confirmed: string[] = [];
    const { calls, qc } = show(NONE, { [`/v1/runs/${id}/draft`]: () => withConfirmed(confirmed), ...done });
    await userEvent.click(await box(/^사\. 컴퓨터/));
    confirmed = ["manual"];
    await qc.invalidateQueries({ queryKey: keys.draft(id) });
    await waitFor(() => expect(screen.getByRole("checkbox", { name: /^아\. 매뉴얼/ })).toBeChecked());
    expect((await sent(calls)).utilization).toEqual(["manual", "software"]);
    expect(screen.queryByTestId("utilization-merged")).toBeNull(); // 이미 보고 있던 것이다
  });

  /** 다른 창에서 저장한 값은 새로 읽기 전에는 이 화면에 보이지 않는다 */
  const elsewhere = async (first: string[], later: string[], act: () => Promise<void>) => {
    let confirmed = first;
    const view = show(NONE, { [`/v1/runs/${id}/draft`]: () => withConfirmed(confirmed), ...done });
    await box(/^아\. 매뉴얼/);
    await act();
    confirmed = later;
    return { ...view, body: await sent(view.calls) };
  };

  it("다른 창에서 더한 체크는 남기고 알린다 — 이 화면에서 더한 것과 함께 보낸다", async () => {
    const { body } = await elsewhere([], ["manual"], async () => userEvent.click(await box(/^사\. 컴퓨터/)));
    expect([...(body.utilization ?? [])].sort()).toEqual(["manual", "software"]);
    expect(await screen.findByTestId("utilization-merged")).toHaveTextContent(/더해진 항목: 아\. 매뉴얼 작성 및 배포$/);
  });

  it("이 화면에서 뺀 것은 다른 창에서 더한 것이 있어도 빠진다", async () => {
    const { body } = await elsewhere(["commercialization"], ["manual", "commercialization"], async () => userEvent.click(await box(/^차\. 실용화계획 있음/)));
    expect(body.utilization).toEqual(["manual"]);
  });

  it("체크했다가 푼 항목은 바꾼 것이 아니다 — 다른 창에서 한 체크를 빼지 않는다", async () => {
    const { body } = await elsewhere([], ["manual"], async () => {
      await userEvent.click(await box(/^아\. 매뉴얼/));
      await userEvent.click(await box(/^아\. 매뉴얼/));
    });
    expect(body.utilization).toBeNull(); // 저장된 "아" 가 그대로 나간다
  });

  it("손대지 않았으면 보내지 않지만, 다른 창에서 바뀐 것은 알린다", async () => {
    const { body } = await elsewhere(["commercialization"], ["manual"], async () => undefined);
    expect(body.utilization).toBeNull();
    const note = await screen.findByTestId("utilization-merged");
    expect(note).toHaveTextContent("더해진 항목: 아. 매뉴얼 작성 및 배포 / 빠진 항목: 차. 실용화계획 있음");
  });

  it("새로 읽지 못하면 보내지 않고 알린다 — 고른 것은 그대로, 다시 누르면 된다", async () => {
    let broken = false;
    const { calls } = show(NONE, { [`/v1/runs/${id}/draft`]: () => (broken ? problem(503, "잠시 뒤 다시 시도해 주십시오.") : DRAFT), ...done });
    await userEvent.click(await box(/^아\. 매뉴얼/));
    broken = true;
    await userEvent.click(screen.getByRole("button", { name: "HWPX 내려받기" }));
    expect(await screen.findByTestId("finalize-not-sent")).toHaveTextContent("내려받지 않았습니다");
    expect(posts(calls)).toEqual([]);
    expect(screen.getByRole("checkbox", { name: /^아\. 매뉴얼/ })).toBeChecked();
    broken = false;
    expect((await sent(calls)).utilization).toEqual(["manual"]);
    expect(screen.queryByTestId("finalize-not-sent")).toBeNull();
  });

  it("내려받은 뒤에는 저장된 값에서 다시 시작한다 — 그 뒤 다른 창에서 푼 것을 되살리지 않는다", async () => {
    let confirmed: string[] = [];
    const { calls } = show(NONE, { [`/v1/runs/${id}/draft`]: () => withConfirmed(confirmed), ...done });
    await userEvent.click(await box(/^아\. 매뉴얼/));
    await sent(calls);
    confirmed = ["manual"]; // 저장됐다 (화면이 새로 읽는다)
    await screen.findByText(/v3 파일 생성/);
    await waitFor(() => expect(screen.getByRole("button", { name: "HWPX 내려받기" })).toBeEnabled());
    confirmed = [];
    await userEvent.click(screen.getByRole("button", { name: "HWPX 내려받기" }));
    await waitFor(() => expect(posts(calls)).toHaveLength(2));
    const last = calls.filter((c) => c.url.endsWith("/finalize"))[1];
    expect((JSON.parse(String(last?.init?.body)) as { utilization: unknown }).utilization).toBeNull();
  });

  /** 마무리 응답을 붙잡아 둔다 — 그 사이 바꾼 것을 본다. 응답하면 서버는 보낸 것을 저장한다(reply 가 실패면 그대로) */
  const held = (reply: () => Response = finalizeResponse({ count: 0 }), manifests: FeatureManifest[] = NONE) => {
    let confirmed: string[] = [];
    let release!: () => void;
    const gate = new Promise<void>((ok) => (release = ok));
    const view = show(manifests, {
      [`/v1/runs/${id}/draft`]: () => withConfirmed(confirmed),
      [`/v1/runs/${id}/finalize`]: async () => {
        await gate;
        const out = reply();
        const body = JSON.parse(String(view.calls.filter((c) => c.url.endsWith("/finalize")).at(-1)?.init?.body)) as { utilization: string[] | null };
        if (out.ok && body.utilization) confirmed = body.utilization;
        return out;
      },
    });
    return { ...view, release };
  };
  const button = () => screen.getByRole("button", { name: "HWPX 내려받기" });
  const bodies = (calls: { url: string; init?: RequestInit }[]) =>
    calls.filter((c) => c.url.endsWith("/finalize")).map((c) => (JSON.parse(String(c.init?.body)) as { utilization: string[] | null }).utilization);

  it("파일을 만드는 동안 바꾼 체크는 남고 '아직 저장 전'으로 보이며, 다시 내려받으면 들어간다", async () => {
    const { calls, release } = held();
    await userEvent.click(await box(/^아\. 매뉴얼/));
    expect(await sent(calls)).toMatchObject({ utilization: ["manual"] });
    await userEvent.click(await box(/^사\. 컴퓨터/)); // 응답이 오기 전
    release();
    const note = await screen.findByTestId("utilization-late");
    expect(note).toHaveTextContent("아직 저장 전: 사. 컴퓨터 프로그램의 개발 및 제공(체크함).");
    expect(note).not.toHaveTextContent("매뉴얼"); // 보낸 것은 저장됐다
    expect(await box(/^사\. 컴퓨터/)).toBeChecked();
    expect(await box(/^아\. 매뉴얼/)).toBeChecked();
    await userEvent.click(button());
    await waitFor(() => expect(bodies(calls)).toEqual([["manual"], ["manual", "software"]]));
    await waitFor(() => expect(screen.queryByTestId("utilization-late")).toBeNull());
    await waitFor(() => expect(button()).toBeEnabled());
    expect(await box(/^사\. 컴퓨터/)).toBeChecked();
  });

  it("보낸 항목을 만드는 동안 풀면 푼 채로 남는다", async () => {
    const { calls, release } = held();
    await userEvent.click(await box(/^아\. 매뉴얼/));
    await sent(calls);
    await userEvent.click(await box(/^아\. 매뉴얼/));
    release();
    expect(await screen.findByTestId("utilization-late")).toHaveTextContent("아. 매뉴얼 작성 및 배포(풀었음)");
    expect(await box(/^아\. 매뉴얼/)).not.toBeChecked();
    await userEvent.click(button());
    await waitFor(() => expect(bodies(calls)).toEqual([["manual"], []]));
  });

  it("만드는 동안 바꾼 것이 없으면(바꿨다가 되돌려도) '아직 저장 전'이 없다", async () => {
    const { calls, release } = held();
    await userEvent.click(await box(/^아\. 매뉴얼/));
    await sent(calls);
    await userEvent.click(await box(/^사\. 컴퓨터/));
    await userEvent.click(await box(/^사\. 컴퓨터/));
    release();
    await waitFor(() => expect(button()).toBeEnabled());
    expect(screen.queryByTestId("utilization-late")).toBeNull();
    expect(await box(/^아\. 매뉴얼/)).toBeChecked();
  });

  it("거절(409)되면 고른 것과 만드는 동안 바꾼 것이 모두 남는다", async () => {
    let refuse = true;
    const { calls, release } = held(() => (refuse ? problem(409, "검토 중입니다.") : finalizeResponse({ count: 0 })()));
    await userEvent.click(await box(/^아\. 매뉴얼/));
    await userEvent.click(await box(/^사\. 컴퓨터/));
    await sent(calls);
    await userEvent.click(await box(/^사\. 컴퓨터/)); // 보낸 것을 풀고
    await userEvent.click(await box(/^차\. 실용화계획 있음/)); // 새로 체크했다
    release();
    await screen.findByText("검토 중입니다.");
    await waitFor(() => expect(button()).toBeEnabled());
    expect(await box(/^아\. 매뉴얼/)).toBeChecked();
    expect(await box(/^사\. 컴퓨터/)).not.toBeChecked();
    expect(await box(/^차\. 실용화계획 있음/)).toBeChecked();
    expect(screen.queryByTestId("utilization-late")).toBeNull();
    refuse = false;
    await userEvent.click(button());
    await waitFor(() => expect(bodies(calls)[1]?.sort()).toEqual(["commercialization", "manual"]));
  });

  it("만드는 동안 바꾼 항목을 그 뒤 다른 곳에서 저장하면 '아직 저장 전'에서 빠진다", async () => {
    let confirmed: string[] = [];
    let release!: () => void;
    const gate = new Promise<void>((ok) => (release = ok));
    const { calls, qc } = show(NONE, {
      [`/v1/runs/${id}/draft`]: () => withConfirmed(confirmed),
      [`/v1/runs/${id}/finalize`]: async () => {
        await gate;
        return finalizeResponse({ count: 0 })();
      },
    });
    await box(/^아\. 매뉴얼/);
    await sent(calls);
    await userEvent.click(await box(/^아\. 매뉴얼/));
    await userEvent.click(await box(/^사\. 컴퓨터/));
    release();
    expect(await screen.findByTestId("utilization-late")).toHaveTextContent(/사\. .*아\. /);
    await waitFor(() => expect(button()).toBeEnabled());
    confirmed = ["manual"]; // 아래 패널·다른 창에서 "아" 를 저장했다
    await qc.invalidateQueries({ queryKey: keys.draft(id) });
    await waitFor(() => expect(screen.getByTestId("utilization-late")).not.toHaveTextContent("매뉴얼"));
    expect(screen.getByTestId("utilization-late")).toHaveTextContent("사. 컴퓨터 프로그램의 개발 및 제공(체크함)");
    confirmed = ["manual", "software"];
    await qc.invalidateQueries({ queryKey: keys.draft(id) });
    await waitFor(() => expect(screen.queryByTestId("utilization-late")).toBeNull());
    expect(await box(/^아\. 매뉴얼/)).toBeChecked();
  });

  it("거절됐어도 서버에 저장됐을 수 있다 — 만드는 동안 푼 항목은 다음에 빠진다", async () => {
    let confirmed: string[] = [];
    let release!: () => void;
    const gate = new Promise<void>((ok) => (release = ok));
    let refuse = true;
    const { calls } = show(NONE, {
      [`/v1/runs/${id}/draft`]: () => withConfirmed(confirmed),
      [`/v1/runs/${id}/finalize`]: async () => {
        await gate;
        confirmed = ["manual"]; // 체크는 저장됐는데 파일을 만들다 실패했다
        return refuse ? problem(409, "만들지 못했습니다.") : finalizeResponse({ count: 0 })();
      },
    });
    await userEvent.click(await box(/^아\. 매뉴얼/));
    await sent(calls);
    await userEvent.click(await box(/^아\. 매뉴얼/));
    release();
    await screen.findByText("만들지 못했습니다.");
    await waitFor(() => expect(button()).toBeEnabled());
    refuse = false;
    await userEvent.click(button());
    await waitFor(() => expect(bodies(calls)).toEqual([["manual"], []]));
  });

  it("내려받은 뒤 저장된 값을 다시 읽지 못하면 고른 것과 바꾼 것을 남기고, 저장 여부를 말하지 않는다", async () => {
    let confirmed: string[] = [];
    let broken = false;
    let gate = Promise.resolve();
    const { calls } = show(NONE, {
      [`/v1/runs/${id}/draft`]: () => (broken ? problem(503, "잠시 뒤 다시 시도해 주십시오.") : withConfirmed(confirmed)),
      [`/v1/runs/${id}/finalize`]: async () => {
        await gate;
        return finalizeResponse({ count: 0 })();
      },
    });
    const press = async (n: number, during: RegExp) => {
      let release!: () => void;
      gate = new Promise<void>((ok) => (release = ok));
      await userEvent.click(button());
      await waitFor(() => expect(bodies(calls)).toHaveLength(n));
      await userEvent.click(await box(during));
      return release;
    };
    await box(/^아\. 매뉴얼/);
    const first = await press(1, /^사\. 컴퓨터/);
    first();
    await screen.findByTestId("utilization-late"); // "사" 가 남았다
    await waitFor(() => expect(button()).toBeEnabled());
    const second = await press(2, /^아\. 매뉴얼/);
    confirmed = ["software"];
    broken = true;
    second();
    await waitFor(() => expect(button()).toBeEnabled());
    expect(await box(/^사\. 컴퓨터/)).toBeChecked();
    expect(await box(/^아\. 매뉴얼/)).toBeChecked();
    expect(screen.queryByTestId("utilization-late")).toBeNull(); // "사" 는 들어갔는데 아니라고 하지 않는다
  });

  it("저장된 체크를 새로 읽는 동안에도 단추를 잠근다 — 두 번 눌러도 한 번만 보낸다", async () => {
    let wait: Promise<void> | null = null;
    let release!: () => void;
    const { calls } = show(NONE, {
      [`/v1/runs/${id}/draft`]: async () => {
        await wait;
        return DRAFT;
      },
      ...done,
    });
    await box(/^아\. 매뉴얼/);
    wait = new Promise<void>((ok) => (release = ok));
    const form = button().closest("form")!;
    fireEvent.submit(form);
    fireEvent.submit(form); // 화면이 잠기기 전에 연달아
    const locked = await screen.findByRole("button", { name: "양식 만드는 중…" });
    expect(locked).toBeDisabled();
    await userEvent.click(locked);
    expect(posts(calls)).toEqual([]); // 아직 읽는 중이다
    release();
    await screen.findByText(/v3 파일 생성/);
    await waitFor(() => expect(button()).toBeEnabled());
    expect(posts(calls)).toHaveLength(1);
  });

  it("체크 칸에 지금 보이는 항목을 패널에 넘긴다(저장 전 포함)", async () => {
    const Seen = ({ utilization, utilizationSaved }: PanelSlotProps["finalize"]) => (
      <>
        <p>보이는 체크: {(utilization ?? []).join(",") || "없음"}</p>
        <p>저장된 체크: {(utilizationSaved ?? []).join(",") || "없음"}</p>
      </>
    );
    show([{ id: "beta", panels: [{ slot: "finalize", id: "seen", element: Seen }] }], { [`/v1/runs/${id}/draft`]: withConfirmed(["other"]), ...done });
    await screen.findByText("보이는 체크: other");
    await userEvent.click(await box(/^아\. 매뉴얼/));
    expect(await screen.findByText("보이는 체크: other,manual")).toBeInTheDocument();
    expect(screen.getByText("저장된 체크: other")).toBeInTheDocument();
  });
});
