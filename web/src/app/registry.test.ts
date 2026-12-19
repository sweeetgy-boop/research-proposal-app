/** 기능 등록 틀 — 자리 순서, 묶음 숨김, 사번 계정 전용, 서버 스위치, 충돌 검사, 과제 폴더·관리자 확장 지점 (ADR 0091). */
import type { FeatureManifest } from "./feature";
import {
  COMMON_SLOTS,
  MENU_GROUPS,
  adminTabsOf,
  buildRegistry,
  collectManifests,
  componentsOn,
  docKindOf,
  matchFeatureRoute,
  menuView,
  openDoc,
  projectActionsFor,
  registry,
  roleAllows,
} from "./registry";

const Screen = () => null;
const page = (path: string, auth: "public" | "login" | "staff" | "admin" = "login") => ({ path, auth, crumb: path, element: Screen });

const NEW: FeatureManifest = { id: "proposal-new", menu: { slot: "new", to: "/new", label: "새 제안서" } };
const LIST: FeatureManifest = { id: "proposal-list", menu: { slot: "projects", to: "/runs", label: "내 제안서" } };
const REVIEW: FeatureManifest = {
  id: "feasibility",
  menu: { slot: "review", to: "/feasibility", label: "제안서 검토", staffOnly: true },
  routes: [page("/feasibility", "staff"), page("/feasibility/:id", "staff")],
};
const TRENDS: FeatureManifest = { id: "trends", menu: { slot: "trends", to: "/trends", label: "연구동향보고서" }, routes: [page("/trends")] };
const PROMO: FeatureManifest = { id: "promo", menu: { slot: "promo", to: "/promo", label: "성과 홍보문" }, routes: [page("/promo")] };
const GUIDE: FeatureManifest = { id: "guide", menu: { slot: "guide", to: "/guide", label: "작성 가이드" } };
const FEEDBACK: FeatureManifest = { id: "feedback", menu: { slot: "feedback", label: "오류·건의", onSelect: () => undefined } };

const labels = (items: { label: string }[]) => items.map((i) => i.label);

describe("메뉴 자리와 묶음", () => {
  it("자리 순서는 등록 순서가 아니라 정해진 순서", () => {
    const reg = buildRegistry([FEEDBACK, PROMO, GUIDE, TRENDS, REVIEW, LIST, NEW]);
    const view = menuView(reg, { role: "staff" });
    expect(view.groups.map((g) => g.label)).toEqual(["연구작업실", "연구정보실"]);
    expect(labels(view.groups[0]!.items)).toEqual(["새 제안서", "내 제안서", "제안서 검토"]);
    expect(labels(view.groups[1]!.items)).toEqual(["연구동향보고서", "성과 홍보문"]);
    expect(labels(view.common)).toEqual(["작성 가이드", "오류·건의"]);
    expect(MENU_GROUPS.map((g) => g.slots)).toEqual([["new", "projects", "review", "refine", "patents"], ["trends", "promo"]]);
    expect(COMMON_SLOTS).toEqual(["guide", "sources", "feedback"]);
  });

  it("자리를 차지한 기능이 없으면 그 항목이 없고, 항목이 없는 묶음은 머리글도 없다", () => {
    const view = menuView(buildRegistry([NEW, LIST, GUIDE]), { role: "staff" });
    expect(view.groups.map((g) => g.id)).toEqual(["workspace"]);
    expect(labels(view.groups[0]!.items)).toEqual(["새 제안서", "내 제안서"]);
    // 기능이 생기면 묶음과 항목이 나타난다
    const later = menuView(buildRegistry([NEW, LIST, GUIDE, PROMO]), { role: "staff" });
    expect(later.groups.map((g) => g.label)).toEqual(["연구작업실", "연구정보실"]);
  });

  it("묶음 머리글이 갈 곳 — 연구작업실은 홈, 연구정보실은 연구동향보고서 목록(없으면 묶음의 첫 항목)", () => {
    const both = menuView(buildRegistry([NEW, TRENDS, PROMO]), { role: null });
    expect(both.groups.map((g) => g.to)).toEqual(["/", "/trends"]);
    const promoOnly = menuView(buildRegistry([NEW, PROMO]), { role: null });
    expect(promoOnly.groups[1]!.to).toBe("/promo");
  });

  it("사번 계정 전용 항목 — 로그인 전·공용 계정에는 숨기고 사번 계정·관리자에게 보인다", () => {
    const reg = buildRegistry([NEW, REVIEW]);
    const seen = (role: string | null) => labels(menuView(reg, { role }).groups[0]!.items).includes("제안서 검토");
    expect(seen(null)).toBe(false);
    expect(seen("guest")).toBe(false);
    expect(seen("staff")).toBe(true);
    expect(seen("admin")).toBe(true);
  });

  it("서버 스위치 — false 인 기능만 숨긴다. 목록이 없거나 이름이 없으면 켜진 것", () => {
    const reg = buildRegistry([NEW, TRENDS, { ...PROMO, enabledKey: "promo_text" }]);
    const info = (features?: Record<string, boolean> | null) => labels(menuView(reg, { role: "staff", features }).groups[1]?.items ?? []);
    expect(info(undefined)).toEqual(["연구동향보고서", "성과 홍보문"]);
    expect(info(null)).toEqual(["연구동향보고서", "성과 홍보문"]);
    expect(info({})).toEqual(["연구동향보고서", "성과 홍보문"]);
    expect(info({ trends: true })).toEqual(["연구동향보고서", "성과 홍보문"]);
    expect(info({ trends: false })).toEqual(["성과 홍보문"]); // 기본 이름 = 기능 이름
    expect(info({ promo: false })).toEqual(["연구동향보고서", "성과 홍보문"]); // enabledKey 를 따로 줬으면 그 이름만 본다
    expect(info({ promo_text: false })).toEqual(["연구동향보고서"]);
    expect(info({ trends: false, promo_text: false })).toEqual([]); // 묶음째 사라진다
    expect(menuView(reg, { role: "staff", features: { trends: false, promo_text: false } }).groups.map((g) => g.id)).toEqual(["workspace"]);
  });

  it("선택 표시 — 그 주소와 그 아래 주소, 동작 항목은 선택되지 않는다", () => {
    const view = menuView(buildRegistry([NEW, LIST, FEEDBACK]), { role: "staff" });
    const [newItem, list] = view.groups[0]!.items;
    expect(newItem!.isActive("/new")).toBe(true);
    expect(newItem!.isActive("/new/precheck")).toBe(true);
    expect(newItem!.isActive("/news")).toBe(false);
    expect(list!.isActive("/runs/abc/draft")).toBe(true);
    const fb = view.common[0]!;
    expect(fb.to).toBeUndefined();
    expect(fb.onSelect).toBeTypeOf("function");
    expect(fb.isActive("/")).toBe(false);
  });
});

describe("충돌 검사", () => {
  const twice: FeatureManifest = { id: "other", menu: { slot: "new", to: "/other", label: "다른 것" } };

  it("같은 자리를 두 기능이 차지하면 개발 중에는 오류", () => {
    expect(() => buildRegistry([NEW, twice], { strict: true })).toThrow(/메뉴 자리 "new".*"proposal-new".*"other"/);
    expect(() => buildRegistry([NEW, twice])).toThrow(/메뉴 자리/); // 시험·개발 기본이 strict
  });

  it("운영 빌드에서는 멈추지 않고 먼저 온 기능만 쓰며 콘솔에 남긴다", () => {
    const err = vi.spyOn(console, "error").mockImplementation(() => undefined);
    const reg = buildRegistry([NEW, twice], { strict: false });
    expect(reg.menu.new?.featureId).toBe("proposal-new");
    expect(err).toHaveBeenCalledOnce();
    err.mockRestore();
  });

  it("같은 기능 이름·주소·문서 종류·과제 동작·관리자 탭, 잘못된 이름·없는 자리도 오류", () => {
    const strict = { strict: true };
    expect(() => buildRegistry([NEW, { ...LIST, id: "proposal-new" }], strict)).toThrow(/두 번 등록/);
    expect(() => buildRegistry([{ id: "Bad Name" }], strict)).toThrow(/기능 이름/);
    expect(() => buildRegistry([{ id: "a", menu: { slot: "nowhere" as never, to: "/a", label: "가" } }], strict)).toThrow(/없는 자리/);
    expect(() => buildRegistry([{ id: "a", routes: [page("/x")] }, { id: "b", routes: [page("/x")] }], strict)).toThrow(/주소 "\/x"/);
    const kind = { kind: "slides", label: "발표자료", open: () => "/slides" };
    expect(() => buildRegistry([{ id: "a", docKinds: [kind] }, { id: "b", docKinds: [kind] }], strict)).toThrow(/문서 종류 "slides"/);
    const act = { id: "make", label: "만들기", to: () => "/x" };
    expect(() => buildRegistry([{ id: "a", projectActions: [act] }, { id: "b", projectActions: [act] }], strict)).toThrow(/과제 동작 "make"/);
    const tab = { id: "usage", label: "사용 실적", element: Screen };
    expect(() => buildRegistry([{ id: "a", adminTabs: [tab] }, { id: "b", adminTabs: [tab] }], strict)).toThrow(/관리자 탭 "usage"/);
  });

  it("feature 를 내보내지 않는 feature.tsx 는 오류, 모으는 순서는 파일 경로 순", () => {
    expect(() => collectManifests({ "../features/x/feature.tsx": {} })).toThrow(/feature/);
    const got = collectManifests({ "../features/b/feature.tsx": { feature: LIST }, "../features/a/feature.tsx": { feature: NEW } });
    expect(got.map((m) => m.id)).toEqual(["proposal-new", "proposal-list"]);
  });
});

describe("화면·과제 폴더·관리자 확장 지점", () => {
  it("주소 → 등록된 화면(매개변수 포함), 종류별 접근", () => {
    const reg = buildRegistry([REVIEW, TRENDS]);
    expect(matchFeatureRoute(reg, "/feasibility/d-abc")?.params).toEqual({ id: "d-abc" });
    expect(matchFeatureRoute(reg, "/trends")?.route.featureId).toBe("trends");
    expect(matchFeatureRoute(reg, "/nope")).toBeNull();
    expect([null, "guest", "staff", "admin"].map((r) => roleAllows("staff", r))).toEqual([false, false, true, true]);
    expect([null, "guest", "staff", "admin"].map((r) => roleAllows("admin", r))).toEqual([false, false, false, true]);
    expect(roleAllows("login", "guest")).toBe(true);
  });

  it("문서 종류 — 등록한 기능이 여는 주소를 준다. 없거나 꺼졌으면 null", () => {
    const reg = buildRegistry([{ id: "slides", docKinds: [{ kind: "slides", label: "발표자료", open: (d) => `/slides/${d.doc_id}` }] }]);
    expect(docKindOf(reg, "slides")?.label).toBe("발표자료");
    expect(openDoc(reg, { doc_id: "d-1", kind: "slides" })).toBe("/slides/d-1");
    expect(openDoc(reg, { doc_id: "d-1", kind: "promo" })).toBeNull();
    expect(openDoc(reg, { doc_id: "d-1", kind: "slides" }, { slides: false })).toBeNull();
  });

  it("과제 동작 — order 순, 사번 계정 전용·when·서버 스위치를 지난 것만", () => {
    const reg = buildRegistry([
      { id: "slides", projectActions: [{ id: "slides-make", label: "발표자료 만들기", to: (p) => `/slides/new?project=${p.id}`, order: 30 }] },
      {
        id: "feasibility",
        projectActions: [
          { id: "review", label: "타당성 검토", to: (p) => `/feasibility?project=${p.id}`, staffOnly: true, order: 10 },
          { id: "plan", label: "연구계획서", to: () => "/plans", when: (p) => (p.documents ?? []).some((d) => d.kind === "proposal") },
        ],
      },
    ]);
    const withProposal = { id: "p-1", documents: [{ doc_id: "r1", kind: "proposal" }] };
    const ids = (role: string | null, project = withProposal, features?: Record<string, boolean>) =>
      projectActionsFor(reg, project, { role, features }).map((a) => a.id);
    expect(ids("staff")).toEqual(["review", "slides-make", "plan"]);
    expect(ids("guest")).toEqual(["slides-make", "plan"]);
    expect(ids("staff", { id: "p-2", documents: [] })).toEqual(["review", "slides-make"]);
    expect(ids("staff", withProposal, { slides: false })).toEqual(["review", "plan"]);
    expect(projectActionsFor(reg, withProposal, { role: "staff" })[1]!.to(withProposal)).toBe("/slides/new?project=p-1");
  });

  it("관리자 탭은 order 순, 떠 있는 버튼·위쪽 막대 항목은 서버 스위치를 따른다", () => {
    const reg = buildRegistry([
      { id: "usage", adminTabs: [{ id: "usage", label: "사용 실적", element: Screen, order: 20 }] },
      { id: "feedback", adminTabs: [{ id: "feedback", label: "오류·건의", element: Screen, order: 10 }], globalButtons: [Screen] },
      { id: "notifications", topBarItems: [Screen] },
    ]);
    expect(adminTabsOf(reg).map((t) => t.label)).toEqual(["오류·건의", "사용 실적"]);
    expect(adminTabsOf(reg, { feedback: false }).map((t) => t.label)).toEqual(["사용 실적"]);
    expect(componentsOn(reg.globalButtons).map((b) => b.key)).toEqual(["feedback:0"]);
    expect(componentsOn(reg.globalButtons, { feedback: false })).toEqual([]);
    expect(componentsOn(reg.topBarItems).map((b) => b.featureId)).toEqual(["notifications"]);
  });
});

describe("이 앱에 든 기능", () => {
  it("충돌 없이 모이고, 지금 보이는 메뉴는 연구작업실(새 제안서·내 제안서)과 공통(작성 가이드·자료 현황)뿐", () => {
    for (const role of [null, "guest", "staff", "admin"]) {
      const view = menuView(registry, { role });
      expect(view.groups.map((g) => g.label)).toEqual(["연구작업실"]);
      expect(labels(view.groups[0]!.items)).toEqual(["새 제안서", "내 제안서"]);
      expect(labels(view.common)).toEqual(["작성 가이드", "자료 현황"]);
    }
    expect(registry.routes.map((r) => `${r.path}:${r.auth}`).sort()).toEqual(["/guide:public", "/runs:login", "/sources:login"]);
    expect(registry.globalButtons).toEqual([]);
  });
});
