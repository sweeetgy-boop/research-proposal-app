/** 보고회 발표자료(ADR 0105) — 과제 폴더 단추, 만들기 화면(보고회 종류·착수 순서 안내), 편집 화면(근거 항목·자리 표시·
 *  발표자 빈칸·치는 동안 저장 안 함·[저장] 때만 바뀐 슬라이드·저장 전 내려받기 막힘·거절 안내), 순수 규칙. 자료는 지어낸 것이다. */
import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ProjectRef } from "@/app/feature";
import { buildRegistry, projectActionsFor } from "@/app/registry";
import { expectNoA11yViolations, mockFetch, problem, renderWithProviders } from "@/test/utils";
import type { SlidesView } from "./api";
import { feature } from "./feature";
import { basisLine, changedSlides, draftsOf, hasSourceDoc, MEETINGS, placeholderShown, startPath } from "./model";
import SlidesDoc from "./SlidesDoc";
import SlidesStart from "./SlidesStart";

const PROJECT: ProjectRef = {
  id: "p-aaaaaaaaaaaa",
  title: "가상 승강장 혼잡 안내",
  documents: [{ doc_id: "20261201090000-abcd1234", kind: "proposal", source: "run" }],
};

function view(over: Partial<SlidesView> = {}): SlidesView {
  return {
    doc_id: "d-aaaaaaaaaaaa",
    version: 1,
    title: "착수보고회 발표자료 — 가상 승강장 혼잡 안내 연구",
    name: "보고회 발표자료 초안",
    project_id: PROJECT.id,
    updated_at: "2026-12-21T00:00:00Z",
    shared: false,
    editable: true,
    meeting: "kickoff",
    meeting_label: "착수보고회",
    cover: { title: "가상 승강장 혼잡 안내 연구", subtitle: "착수보고회 발표자료" },
    notice: "초안 — 내용을 확인한 뒤 쓰십시오",
    order_note: "세칙 제27조 제1항의 항목 순서",
    basis_note: "세칙 제27조(착수보고회)",
    presenter: [
      { label: "발표자", value: "" },
      { label: "부서", value: "" },
    ],
    slides: [
      {
        key: "period_scope",
        number: 2,
        title: "연구기간 및 연구범위",
        bullets: [{ text: "혼잡도 추정 모델 개발", origin: "ai", origin_label: "AI 요약" }],
        basis: [{ source_label: "연구계획서", title: "최종목표" }],
        placeholder: "",
        needs_results: false,
        extra: false,
        table: { title: "연구내용별 추진일정 (연구계획서)", columns: ["연구내용", "보합(%)"], rows: [["자료 수집", "30"]], truncated: false },
      },
      {
        key: "cooperation",
        number: 5,
        title: "관계부서의 협조가 필요한 사항",
        bullets: [],
        basis: [],
        placeholder: "문서에 아직 이 내용이 없습니다 — 직접 채워 주십시오",
        needs_results: false,
        extra: false,
        table: null,
      },
    ],
    sources: [{ label: "제안서", title: "" }],
    placeholders: 1,
    dropped: 2,
    dropped_notice: "AI 글머리 2개를 뺐습니다 — 문서에 없는 수치·이름·결과 2",
    ai: { ok: true, called: true, notice: null },
    limits: { bullets: 8, chars: 200 },
    ...over,
  };
}

describe("순수 규칙", () => {
  it("과제 폴더 단추 — 근거 문서가 있을 때만", () => {
    const reg = buildRegistry([feature]);
    const labels = (p: ProjectRef) => projectActionsFor(reg, p, { role: "guest" }).map((a) => a.label);
    expect(labels(PROJECT)).toEqual(["보고회 발표자료 만들기"]);
    expect(labels({ id: "p-x", documents: [] })).toEqual([]);
    expect(labels({ id: "p-x", documents: [{ doc_id: "d-x", kind: "report", source: "doc" }] })).toEqual(["보고회 발표자료 만들기"]);
    expect(hasSourceDoc({ id: "p-y", documents: [{ doc_id: "d-y", kind: "slides" }] })).toBe(false);
    expect(startPath(PROJECT)).toBe("/slides/new?project=p-aaaaaaaaaaaa");
  });

  it("착수보고회 항목 순서는 세칙 제27조 제1항", () => {
    expect(MEETINGS[0]?.items).toEqual([
      "연구기간 및 연구범위",
      "연구과제 수행 방법",
      "연구성과에 대한 실용화 방안",
      "관계부서의 협조가 필요한 사항",
    ]);
    expect(MEETINGS[1]?.order).toBe("규정에 정한 순서 없음 — 앱의 구성");
  });

  it("바뀐 슬라이드만, 빈 줄은 빼고 보낸다", () => {
    const v = view();
    const d = draftsOf(v);
    expect(changedSlides(v, d)).toEqual([]);
    expect(changedSlides(v, { ...d, cooperation: ["  역 운영 부서 협조 ", ""] })).toEqual([
      { key: "cooperation", bullets: ["역 운영 부서 협조"] },
    ]);
    const coop = v.slides[1]!;
    expect(placeholderShown(coop, [])).toContain("직접 채워 주십시오");
    expect(placeholderShown(coop, ["채움"])).toBe("");
    expect(basisLine(v.slides[0]!)).toBe("근거: 연구계획서 · 최종목표");
    expect(basisLine(coop)).toBe("근거 문서 없음");
  });
});

describe("만들기 화면", () => {
  it("보고회 종류를 골라 초안을 만든다", async () => {
    const posts: unknown[] = [];
    mockFetch({
      "/v1/projects/p-aaaaaaaaaaaa": { project: { ...PROJECT, documents: PROJECT.documents } },
      "/v1/slides/ai/draft": (init?: RequestInit) => {
        posts.push(JSON.parse(String(init?.body)));
        return { slides: view({ meeting: "interim", meeting_label: "중간보고회" }) };
      },
      "/v1/slides/d-aaaaaaaaaaaa": { slides: view() },
    });
    const { container } = renderWithProviders(<SlidesStart />, {
      route: "/slides/new?project=p-aaaaaaaaaaaa",
      path: "/slides/new",
    });
    expect(await screen.findByText(/세칙 제27조 제1항의 항목 순서/)).toBeInTheDocument();
    const user = userEvent.setup();
    await user.click(screen.getByRole("radio", { name: /중간보고회/ }));
    await user.click(screen.getByRole("button", { name: "초안 만들기" }));
    await waitFor(() => expect(posts).toEqual([{ project_id: "p-aaaaaaaaaaaa", kind: "interim" }]));
    await expectNoA11yViolations(container);
  });
});

describe("편집 화면", () => {
  it("근거·자리 표시·발표자 빈칸, 치는 동안 저장하지 않고 [저장] 때 바뀐 슬라이드만", async () => {
    const puts: unknown[] = [];
    mockFetch({
      "/v1/slides/d-aaaaaaaaaaaa": (init?: RequestInit) => {
        if (init?.method === "PUT") {
          const body = JSON.parse(String(init.body)) as { slides: { key: string; bullets: string[] }[] };
          puts.push(body);
          const next = view({ version: 2 });
          next.slides[1] = {
            ...next.slides[1]!,
            bullets: (body.slides[0]?.bullets ?? []).map((t) => ({ text: t, origin: "user", origin_label: "직접 고침" })),
          };
          return { slides: next, saved: true };
        }
        return { slides: view() };
      },
    });
    const { container } = renderWithProviders(<SlidesDoc />, { route: "/slides/d-aaaaaaaaaaaa", path: "/slides/:docId" });
    expect(await screen.findByTestId("draft-notice")).toHaveTextContent("초안 — 내용을 확인한 뒤 쓰십시오");
    expect(screen.getByTestId("order-note")).toHaveTextContent("세칙 제27조 제1항의 항목 순서");
    expect(screen.getByTestId("presenter-blank")).toHaveTextContent("발표자: 빈칸");
    expect(screen.getByTestId("dropped-notice")).toHaveTextContent("2개를 뺐습니다");
    expect(screen.getByText("근거: 연구계획서 · 최종목표")).toBeInTheDocument();
    expect(screen.getByTestId("slide-placeholder")).toHaveTextContent("직접 채워 주십시오");
    expect(screen.getByRole("cell", { name: "자료 수집" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "저장" })).toBeDisabled();

    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: "슬라이드 5 글머리 더하기" }));
    await user.type(screen.getByLabelText("슬라이드 5 글머리 1"), "역 운영 부서 협조");
    expect(puts).toHaveLength(0);
    expect(screen.queryByTestId("slide-placeholder")).toBeNull();
    expect(screen.getByRole("button", { name: "PPTX 내려받기" })).toBeDisabled();
    await user.click(screen.getByRole("button", { name: "저장" }));
    await waitFor(() => expect(puts).toHaveLength(1));
    expect(puts[0]).toEqual({ base_version: 1, slides: [{ key: "cooperation", bullets: ["역 운영 부서 협조"] }] });
    expect(await screen.findByTestId("save-note")).toHaveTextContent("저장했습니다");
    await waitFor(() => expect(screen.getByRole("button", { name: "PPTX 내려받기" })).toBeEnabled());
    await expectNoA11yViolations(container);
  });

  it("근거 없는 새 수치 거절은 안내 그대로", async () => {
    mockFetch({
      "/v1/slides/d-aaaaaaaaaaaa": (init?: RequestInit) => {
        if (init?.method === "PUT") {
          return problem(422, "「관계부서의 협조가 필요한 사항」에 근거 문서에 없는 수치가 있습니다: 7개");
        }
        return { slides: view() };
      },
    });
    renderWithProviders(<SlidesDoc />, { route: "/slides/d-aaaaaaaaaaaa", path: "/slides/:docId" });
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "슬라이드 5 글머리 더하기" }));
    await user.type(screen.getByLabelText("슬라이드 5 글머리 1"), "7개 부서 협조");
    await user.click(screen.getByRole("button", { name: "저장" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("근거 문서에 없는 수치가 있습니다: 7개");
  });

  it("파일 기능이 준비되지 않았으면(503) 관리자에게 알리라는 안내 그대로", async () => {
    mockFetch({
      "/v1/slides/d-aaaaaaaaaaaa/pptx": () =>
        problem(503, "발표자료 파일 기능이 아직 준비되지 않았습니다 — 관리자에게 알려 주십시오."),
      "/v1/slides/d-aaaaaaaaaaaa": { slides: view() },
    });
    renderWithProviders(<SlidesDoc />, { route: "/slides/d-aaaaaaaaaaaa", path: "/slides/:docId" });
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "PPTX 내려받기" }));
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("관리자에게 알려 주십시오");
    expect(alert).not.toHaveTextContent("다시 시도");
  });

  it("공유받은 문서는 읽기만", async () => {
    mockFetch({ "/v1/slides/d-aaaaaaaaaaaa": { slides: view({ shared: true, editable: false, project_id: null }) } });
    renderWithProviders(<SlidesDoc />, { route: "/slides/d-aaaaaaaaaaaa", path: "/slides/:docId" });
    expect(await screen.findByText("혼잡도 추정 모델 개발")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "저장" })).toBeNull();
    expect(screen.queryByLabelText("슬라이드 2 글머리 1")).toBeNull();
  });
});
