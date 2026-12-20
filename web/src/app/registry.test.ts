/** 기능 등록 틀 — 자리 순서, 묶음 숨김, 사번 계정 전용, 서버 스위치, 충돌 검사, 과제 폴더·관리자 확장 지점 (ADR 0091). */
import type { ComponentType } from "react";
import { expectMenuShape } from "@/test/menuOrder";
import appSource from "@/App.tsx?raw";
import type { FeatureManifest, ProjectRef } from "./feature";
import {
  COMMON_SLOTS,
  MENU_GROUPS,
  adminTabsOf,
  buildRegistry,
  collectManifests,
  componentsOn,
  docKindOf,
  matchFeatureRoute,
  menuAt,
  menuView,
  openDoc,
  pathShape,
  projectActionsFor,
  projectPanelsFor,
  registry,
  RESERVED_PATHS,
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

  it("앱이 직접 가진 주소(/, /login, /new…, /runs/:id…, /search)는 기능이 등록할 수 없다", () => {
    const strict = { strict: true };
    for (const path of ["/", "/login", "/new", "/new/precheck", "/runs/:id", "/runs/:id/draft", "/search", "/search/"]) {
      expect(() => buildRegistry([{ id: "a", routes: [page(path)] }], strict), path).toThrow(/앱이 이미 쓰는 주소/);
    }
    // 매개변수 이름만 다른 것도 같은 주소다
    expect(() => buildRegistry([{ id: "a", routes: [page("/runs/:runId/edit")] }], strict)).toThrow(/앱이 이미 쓰는 주소\(\/runs\/:id\/edit\)/);
    // 예약되지 않은 주소는 그대로 등록된다 — 제안서 목록(/runs)·제안서 아래의 새 화면
    const reg = buildRegistry([{ id: "a", routes: [page("/runs"), page("/runs/:id/outcomes"), page("/newsletter")] }], strict);
    expect(reg.routes.map((r) => r.path)).toEqual(["/runs", "/runs/:id/outcomes", "/newsletter"]);
    expect(RESERVED_PATHS).toContain("/runs/:id/finalize");
    // 운영 빌드에서는 멈추지 않고 그 주소만 건너뛴다
    const err = vi.spyOn(console, "error").mockImplementation(() => undefined);
    expect(buildRegistry([{ id: "a", routes: [page("/search"), page("/ok")] }], { strict: false }).routes.map((r) => r.path)).toEqual(["/ok"]);
    expect(err).toHaveBeenCalledOnce();
    err.mockRestore();
  });

  it("예약 주소 목록(RESERVED_PATHS)은 App.tsx 가 실제로 가진 주소와 같다 — 손으로 맞추는 목록이 어긋나면 멈춘다", () => {
    // App.tsx 의 `<Route path="…">` 와 `<Route index …>` 를 읽는다. 상대 주소는 제안서 안(`/runs/:id`)의 화면이다
    const paths = [...appSource.matchAll(/<Route\s+path="([^"]+)"/g)].map((m) => m[1]!);
    const parent = "/runs/:id";
    expect(paths).toContain(parent);
    const actual = new Set<string>(["/"]); // `<Route index element={<Home />}>`
    for (const path of paths) {
      if (path === "*") continue; // 없는 주소 → 홈
      actual.add(path.startsWith("/") ? path : `${parent}/${path}`);
    }
    expect([...appSource.matchAll(/<Route\s+index\b/g)]).toHaveLength(2); // 홈, 제안서 진행 화면
    expect([...RESERVED_PATHS].sort()).toEqual([...actual].sort());
  });

  it("매개변수 이름만 다른 주소(/x/:id 와 /x/:name)도 같은 주소로 잡는다", () => {
    const strict = { strict: true };
    expect(() => buildRegistry([{ id: "a", routes: [page("/x/:id")] }, { id: "b", routes: [page("/x/:name")] }], strict)).toThrow(/주소 "\/x\/:name" 를 "a"\(\/x\/:id\) 와 "b"/);
    expect(() => buildRegistry([{ id: "a", routes: [page("/x/:id"), page("/x/:other/")] }], strict)).toThrow(/함께 등록/);
    // 정적 주소와 매개변수 주소는 다른 주소다 (라우터가 정적 주소를 먼저 고른다)
    expect(buildRegistry([{ id: "a", routes: [page("/x/:id"), page("/x/new"), page("/x/:id/edit")] }], strict).routes).toHaveLength(3);
    expect(pathShape("/x/:id/")).toBe("/x/:");
    expect(pathShape("/x/:id")).toBe(pathShape("/x/:name"));
    expect(pathShape("/x/new")).not.toBe(pathShape("/x/:id"));
    expect(pathShape("/")).toBe("/");
  });

  it("대신 보일 메뉴(fallback)는 같은 자리에 함께 등록되고, 자리를 차지한 기능이 없거나 꺼졌을 때만 보인다", () => {
    const projects: FeatureManifest = { id: "projects", menu: { slot: "projects", to: "/projects", label: "내 과제" } };
    const spare: FeatureManifest = { id: "proposal-list", menu: { slot: "projects", to: "/runs", label: "내 제안서", fallback: true } };
    const reg = buildRegistry([spare, NEW, projects], { strict: true }); // 충돌이 아니다
    const items = (features?: Record<string, boolean>) => labels(menuView(reg, { role: "staff", features }).groups[0]!.items);
    expect(items()).toEqual(["새 제안서", "내 과제"]);
    expect(items({ projects: true })).toEqual(["새 제안서", "내 과제"]);
    expect(items({ projects: false })).toEqual(["새 제안서", "내 제안서"]);
    expect(items({ projects: false, "proposal-list": false })).toEqual(["새 제안서"]);
    expect(menuAt(reg, "projects")?.entry.to).toBe("/projects");
    expect(menuAt(reg, "projects", { projects: false })?.entry.to).toBe("/runs");
    expect(menuAt(reg, "review")).toBeNull();
    // 자리를 차지한 기능이 아예 없으면 대신 보일 항목이 보인다
    expect(labels(menuView(buildRegistry([NEW, spare]), { role: null }).groups[0]!.items)).toEqual(["새 제안서", "내 제안서"]);
    // 대신 보일 항목끼리는 한 자리에 하나만
    expect(() => buildRegistry([spare, { ...spare, id: "other" }], { strict: true })).toThrow(/대신 보일 항목/);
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

  it("경로 표시는 화면을 고르는 라우터와 같은 주소를 고른다 — 등록 순서가 아니라 더 구체적인 주소", () => {
    // `/trends/:id` 를 `/trends/new` 보다 먼저 등록해도 `/trends/new` 는 "새 보고서" 화면이다
    const reg = buildRegistry([
      {
        id: "trends",
        routes: [
          { path: "/trends/:id", auth: "login", crumb: "보고서", element: Screen },
          { path: "/trends/new", auth: "login", crumb: "새 보고서", element: Screen },
          { path: "/trends", auth: "login", crumb: "연구동향보고서", element: Screen },
          { path: "/trends/:id/edit", auth: "login", crumb: "보고서 고치기", element: Screen },
        ],
      },
    ]);
    const crumb = (path: string) => matchFeatureRoute(reg, path)?.route.crumb;
    expect(crumb("/trends/new")).toBe("새 보고서");
    expect(crumb("/trends/d-1")).toBe("보고서");
    expect(crumb("/trends")).toBe("연구동향보고서");
    expect(crumb("/trends/d-1/edit")).toBe("보고서 고치기");
    expect(matchFeatureRoute(reg, "/trends/d-1")?.params).toEqual({ id: "d-1" });
    expect(matchFeatureRoute(reg, "/trends/new")?.params).toEqual({});
    expect(matchFeatureRoute(reg, "/trends/d-1/edit/more")).toBeNull();
    expect(matchFeatureRoute(buildRegistry([]), "/trends")).toBeNull();
  });

  it("과제 패널 — order 순, 사번 계정 전용·when·서버 스위치를 지난 것만", () => {
    const Panel: ComponentType<{ project: ProjectRef }> = () => null;
    const reg = buildRegistry([
      { id: "outcomes", projectPanels: [{ id: "outcomes", element: Panel, order: 30, when: (p) => (p.documents ?? []).length > 0 }] },
      { id: "deadlines", projectPanels: [{ id: "deadlines", element: Panel, order: 10 }] },
      { id: "shares", projectPanels: [{ id: "shares", lazy: () => Promise.resolve({ default: Panel }), staffOnly: true }] },
    ]);
    const withDoc = { id: "p-1", documents: [{ doc_id: "r1", kind: "proposal" }] };
    const ids = (role: string | null, project = withDoc, features?: Record<string, boolean>) =>
      projectPanelsFor(reg, project, { role, features }).map((p) => p.id);
    expect(ids("staff")).toEqual(["deadlines", "outcomes", "shares"]);
    expect(ids("guest")).toEqual(["deadlines", "outcomes"]);
    expect(ids("staff", { id: "p-2", documents: [] })).toEqual(["deadlines", "shares"]);
    expect(ids("admin", withDoc, { deadlines: false })).toEqual(["outcomes", "shares"]);
    expect(reg.projectPanels[0]!.Component).toBe(Panel);
    expect(() => buildRegistry([{ id: "a", projectPanels: [{ id: "x", element: Panel }] }, { id: "b", projectPanels: [{ id: "x", element: Panel }] }], { strict: true })).toThrow(/과제 패널 "x"/);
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
  it("충돌 없이 모이고, 메뉴는 정해진 순서의 부분열 — 늘 있는 것은 새 제안서·내 과제·작성 가이드·자료 현황", () => {
    for (const role of [null, "guest", "staff", "admin"] as const) {
      const view = menuView(registry, { role });
      // 기능이 늘 때마다 이 줄을 고치지 않게 모양만 본다(src/test/menuOrder.ts)
      const shown = view.groups.flatMap((g) => [g.label, ...labels(g.items)]).concat(labels(view.common));
      expectMenuShape(shown, { staff: role === "staff" || role === "admin" ? undefined : false });
      expect(view.groups[0]!.label).toBe("연구작업실");
      expect(labels(view.groups[0]!.items).slice(0, 2)).toEqual(["새 제안서", "내 과제"]);
      expect(view.groups[0]!.items[1]!.to).toBe("/projects");
    }
    // 기능이 늘 때마다 이 목록을 고치지 않게 "들어 있다"만 본다 — 기능의 주소는 그 기능의 시험이 본다
    expect(registry.routes.map((r) => `${r.path}:${r.auth}`)).toEqual(
      expect.arrayContaining(["/guide:public", "/projects/:id:login", "/projects:login", "/runs:login", "/sources:login"]),
    );
    // 로그인 없이 열리는 주소는 **정확히** 이것뿐이다 — 기능이 몰래 늘리지 못하게(늘리려면 이 줄을 고친다)
    expect(registry.routes.filter((r) => r.auth === "public").map((r) => r.path)).toEqual(["/guide"]);
    // 알림(ADR 0093): 설정 화면은 로그인한 누구나, 관리자 화면은 관리자 토큰만
    expect(registry.routes.find((r) => r.path === "/notifications/settings")?.auth).toBe("login");
    expect(registry.routes.find((r) => r.path === "/admin")?.auth).toBe("admin");
    expect(registry.topBarItems.map((i) => i.featureId)).toEqual(expect.arrayContaining(["admin", "notifications"]));
    expect(registry.adminTabs.map((t) => t.label)).toEqual(expect.arrayContaining(["알림·설정"]));
  });

  it("서버가 과제 폴더를 껐으면(`/healthz features.projects === false`) 그 자리에 종전 내 제안서가 돌아온다", () => {
    const view = menuView(registry, { role: "staff", features: { projects: false } });
    expect(labels(view.groups[0]!.items).slice(0, 2)).toEqual(["새 제안서", "내 제안서"]); // 뒤 칸은 다른 기능
    expectMenuShape(view.groups.flatMap((g) => [g.label, ...labels(g.items)]).concat(labels(view.common)), { mine: "내 제안서" });
    expect(view.groups[0]!.items[1]!.to).toBe("/runs");
    expect(registry.menu.projects?.featureId).toBe("projects"); // 서버 스위치 이름과 같다
    expect(registry.menuFallback.projects?.featureId).toBe("proposal-list");
  });

  it("제안서 문서는 과제 폴더가 여는 주소를 정한다 — 다른 종류는 그 문서를 만드는 기능이 등록한다", () => {
    expect(openDoc(registry, { doc_id: "20261201090000-abcd1234", kind: "proposal" })).toBe("/runs/20261201090000-abcd1234");
    expect(docKindOf(registry, "proposal")?.label).toBe("제안서");
    expect(openDoc(registry, { doc_id: "d-aaaaaaaaaaaa", kind: "some_future_kind" })).toBeNull();
    // 과제 폴더 자신은 패널을 두지 않는다 — 패널은 다른 기능(기한·예상 성과·공유)이 더한다
    expect(registry.projectPanels.filter((p) => p.featureId === "projects")).toEqual([]);
  });
});
