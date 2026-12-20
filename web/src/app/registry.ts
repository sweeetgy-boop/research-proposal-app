/** 웹 기능 등록 틀 (ADR 0091) — `features/<기능>/feature.tsx` 의 manifest 를 모아 메뉴·라우트·확장 지점을 만든다.
 *  메뉴 묶음과 자리 순서는 이 파일만 안다. App·Sidebar·MobileMenu·crumbs 는 여기서 만든 값만 읽는다.
 *  만드는 함수(`buildRegistry`)와 고르는 함수는 순수 함수라 시험에서 가짜 manifest 를 넣어 볼 수 있다. */
import { lazy, type ComponentType } from "react";
import { matchPath, matchRoutes } from "react-router";
import type { LucideIcon } from "lucide-react";
import type {
  AdminTab,
  DocKindDef,
  DocRef,
  FeatureManifest,
  FeatureMenu,
  FeaturePanel,
  MenuActionContext,
  MenuSlot,
  PanelSlot,
  ProjectAction,
  ProjectPanel,
  ProjectRef,
  RouteAuth,
  RouteParams,
} from "./feature";

/** 왼쪽 메뉴 묶음 — 머리글을 누르면 `to` 로 간다. 자리 순서 = 화면 순서 */
export interface MenuGroupDef {
  id: string;
  label: string;
  to: string;
  slots: readonly MenuSlot[];
}

export const MENU_GROUPS: readonly MenuGroupDef[] = [
  { id: "workspace", label: "연구작업실", to: "/", slots: ["new", "projects", "review", "refine", "patents"] },
  { id: "info", label: "연구정보실", to: "/trends", slots: ["trends", "promo"] },
];

/** 묶음 밖 공통 메뉴 자리 */
export const COMMON_SLOTS: readonly MenuSlot[] = ["guide", "sources", "feedback"];

/** 홈(작업실 홈) 이름 — 메뉴 머리글·경로 표시가 같이 쓴다 */
export const HOME_LABEL = MENU_GROUPS[0]!.label;

const ALL_SLOTS: readonly MenuSlot[] = [...MENU_GROUPS.flatMap((g) => g.slots), ...COMMON_SLOTS];

/** 로그인 종류 코드 — 로그인 전이면 null */
export type Role = "admin" | "staff" | "guest" | (string & {}) | null;

/** `/healthz features` — 없으면(옛 서버) 전부 켜진 것으로 본다. false 만 끈다 */
export type ServerFeatures = Readonly<Record<string, boolean>> | null | undefined;

interface Owned {
  featureId: string;
  /** 서버 기능 스위치 이름 */
  enabledKey: string;
}

export interface RegisteredRoute extends Owned {
  path: string;
  auth: RouteAuth;
  crumb: string | ((params: RouteParams) => string);
  Component: ComponentType;
}
export interface RegisteredMenu extends Owned {
  entry: FeatureMenu;
}
export interface RegisteredDocKind extends Owned, DocKindDef {}
export interface RegisteredProjectAction extends Owned, ProjectAction {}
export interface RegisteredProjectPanel extends Owned {
  id: string;
  order: number;
  staffOnly?: boolean;
  when?: (project: ProjectRef) => boolean;
  Component: ComponentType<{ project: ProjectRef }>;
}
/** 과제 폴더 밖 화면 자리의 패널 — 자리(slot)마다 그 자리의 값을 받는다 */
export interface RegisteredPanel extends Owned {
  slot: PanelSlot;
  id: string;
  order: number;
  staffOnly?: boolean;
  // 자리마다 받는 값이 다르다 — 그리는 쪽(`FeaturePanels`)이 자리의 값만 넘긴다
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  Component: ComponentType<any>;
}
export interface RegisteredAdminTab extends Owned {
  id: string;
  label: string;
  order: number;
  Component: ComponentType;
}
export interface RegisteredComponent extends Owned {
  key: string;
  Component: ComponentType;
}

export interface Registry {
  features: readonly FeatureManifest[];
  routes: readonly RegisteredRoute[];
  menu: Readonly<Partial<Record<MenuSlot, RegisteredMenu>>>;
  /** 자리를 차지한 기능이 없거나 꺼졌을 때 대신 보일 항목(`menu.fallback`) */
  menuFallback: Readonly<Partial<Record<MenuSlot, RegisteredMenu>>>;
  docKinds: readonly RegisteredDocKind[];
  projectActions: readonly RegisteredProjectAction[];
  projectPanels: readonly RegisteredProjectPanel[];
  /** 과제 폴더 밖 화면 자리의 패널(② 유사과제 확인·연구계획서) */
  panels: readonly RegisteredPanel[];
  adminTabs: readonly RegisteredAdminTab[];
  globalButtons: readonly RegisteredComponent[];
  topBarItems: readonly RegisteredComponent[];
}

const ID_RE = /^[a-z][a-z0-9_-]{0,39}$/;
const DEFAULT_ORDER = 100;

/** `App.tsx` 가 직접 가진 주소 — 기능이 같은 주소를 등록하면 그 화면에 닿지 못한다(먼저 온 라우트가 이긴다) */
export const RESERVED_PATHS: readonly string[] = [
  "/",
  "/login",
  "/new",
  "/new/precheck",
  "/new/brief",
  "/new/clarify",
  "/runs/:id",
  "/runs/:id/idea",
  "/runs/:id/precheck",
  "/runs/:id/draft",
  "/runs/:id/edit",
  "/runs/:id/versions",
  "/runs/:id/final-review",
  "/runs/:id/submit-check",
  "/runs/:id/finalize",
  "/search",
];

/** 주소의 꼴 — 매개변수 이름을 지운다(`/x/:id` 와 `/x/:name` 은 같은 주소다). 끝의 `/` 도 뗀다 */
export function pathShape(path: string): string {
  const trimmed = path.replace(/\/+$/, "") || "/";
  return trimmed
    .split("/")
    .map((seg) => (seg.startsWith(":") ? (seg.endsWith("?") ? ":?" : ":") : seg))
    .join("/");
}

const RESERVED_SHAPES = new Map(RESERVED_PATHS.map((p) => [pathShape(p), p]));

function component<P extends object = object>(
  def: { lazy?: () => Promise<{ default: ComponentType<P> }>; element?: ComponentType<P> },
  what: string,
): ComponentType<P> {
  if (def.lazy) return lazy(def.lazy) as unknown as ComponentType<P>;
  if (def.element) return def.element;
  throw new Error(`기능 등록 오류: ${what} 에 lazy 또는 element 가 없습니다.`);
}

/** manifest 목록 → registry. 충돌(같은 기능 이름·같은 메뉴 자리·같은 주소·같은 문서 종류)은
 *  `strict`(개발·시험 기본) 면 오류로 멈추고, 아니면 먼저 온 것만 쓰고 콘솔에 남긴다. */
export function buildRegistry(manifests: readonly FeatureManifest[], opts: { strict?: boolean } = {}): Registry {
  const strict = opts.strict ?? import.meta.env.DEV;
  /** 충돌을 알린다 — true 를 돌려주면 그 조각을 건너뛴다 */
  const conflict = (message: string): true => {
    const text = `기능 등록 오류: ${message}`;
    if (strict) throw new Error(text);
    console.error(text);
    return true;
  };

  const features: FeatureManifest[] = [];
  const routes: RegisteredRoute[] = [];
  const menu: Partial<Record<MenuSlot, RegisteredMenu>> = {};
  const menuFallback: Partial<Record<MenuSlot, RegisteredMenu>> = {};
  const docKinds: RegisteredDocKind[] = [];
  const projectActions: RegisteredProjectAction[] = [];
  const projectPanels: RegisteredProjectPanel[] = [];
  const panels: RegisteredPanel[] = [];
  const adminTabs: RegisteredAdminTab[] = [];
  const globalButtons: RegisteredComponent[] = [];
  const topBarItems: RegisteredComponent[] = [];
  const ids = new Set<string>();

  for (const m of manifests) {
    if (!ID_RE.test(m.id)) {
      conflict(`기능 이름 "${m.id}" — 영문 소문자로 시작하고 소문자·숫자·-·_ 만 씁니다.`);
      continue;
    }
    if (ids.has(m.id)) {
      conflict(`기능 이름 "${m.id}" 가 두 번 등록됐습니다.`);
      continue;
    }
    ids.add(m.id);
    features.push(m);
    const owned: Owned = { featureId: m.id, enabledKey: m.enabledKey ?? m.id };

    if (m.menu) {
      const slot = m.menu.slot;
      const table = m.menu.fallback ? menuFallback : menu;
      const taken = table[slot];
      if (!ALL_SLOTS.includes(slot)) conflict(`"${m.id}" 의 메뉴 자리 "${slot}" 는 없는 자리입니다.`);
      else if (taken)
        conflict(`메뉴 자리 "${slot}"${m.menu.fallback ? "(대신 보일 항목)" : ""} 를 "${taken.featureId}" 와 "${m.id}" 가 함께 차지했습니다.`);
      else table[slot] = { ...owned, entry: m.menu };
    }
    for (const r of m.routes ?? []) {
      const shape = pathShape(r.path);
      const reserved = RESERVED_SHAPES.get(shape);
      if (reserved) {
        conflict(`"${m.id}" 의 주소 "${r.path}" 는 앱이 이미 쓰는 주소(${reserved})입니다.`);
        continue;
      }
      // 매개변수 이름만 다른 주소(`/x/:id` 와 `/x/:name`)도 같은 주소다
      const other = routes.find((x) => pathShape(x.path) === shape);
      if (other) {
        conflict(`주소 "${r.path}" 를 "${other.featureId}"(${other.path}) 와 "${m.id}" 가 함께 등록했습니다.`);
        continue;
      }
      routes.push({ ...owned, path: r.path, auth: r.auth, crumb: r.crumb, Component: component(r, `"${m.id}" 의 주소 ${r.path}`) });
    }
    for (const d of m.docKinds ?? []) {
      const other = docKinds.find((x) => x.kind === d.kind);
      if (other) conflict(`문서 종류 "${d.kind}" 를 "${other.featureId}" 와 "${m.id}" 가 함께 등록했습니다.`);
      else docKinds.push({ ...owned, ...d });
    }
    for (const a of m.projectActions ?? []) {
      const other = projectActions.find((x) => x.id === a.id);
      if (other) conflict(`과제 동작 "${a.id}" 를 "${other.featureId}" 와 "${m.id}" 가 함께 등록했습니다.`);
      else projectActions.push({ ...owned, ...a });
    }
    for (const p of m.projectPanels ?? []) {
      const other = projectPanels.find((x) => x.id === p.id);
      if (other) conflict(`과제 패널 "${p.id}" 를 "${other.featureId}" 와 "${m.id}" 가 함께 등록했습니다.`);
      else
        projectPanels.push({
          ...owned,
          id: p.id,
          order: p.order ?? DEFAULT_ORDER,
          staffOnly: p.staffOnly,
          when: p.when,
          Component: component<{ project: ProjectRef }>(p as ProjectPanel, `"${m.id}" 의 과제 패널 ${p.id}`),
        });
    }
    for (const p of m.panels ?? []) {
      const other = panels.find((x) => x.slot === p.slot && x.id === p.id);
      if (other) conflict(`화면 패널 "${p.slot}/${p.id}" 를 "${other.featureId}" 와 "${m.id}" 가 함께 등록했습니다.`);
      else
        panels.push({
          ...owned,
          slot: p.slot,
          id: p.id,
          order: p.order ?? DEFAULT_ORDER,
          staffOnly: p.staffOnly,
          // eslint-disable-next-line @typescript-eslint/no-explicit-any
          Component: component<any>(p as FeaturePanel & { lazy?: () => Promise<{ default: ComponentType<any> }> }, `"${m.id}" 의 화면 패널 ${p.slot}/${p.id}`),
        });
    }
    for (const t of m.adminTabs ?? []) {
      const other = adminTabs.find((x) => x.id === t.id);
      if (other) conflict(`관리자 탭 "${t.id}" 를 "${other.featureId}" 와 "${m.id}" 가 함께 등록했습니다.`);
      else adminTabs.push({ ...owned, id: t.id, label: t.label, order: t.order ?? DEFAULT_ORDER, Component: component(t as AdminTab, `"${m.id}" 의 관리자 탭 ${t.id}`) });
    }
    (m.globalButtons ?? []).forEach((Component, i) => globalButtons.push({ ...owned, key: `${m.id}:${i}`, Component }));
    (m.topBarItems ?? []).forEach((Component, i) => topBarItems.push({ ...owned, key: `${m.id}:${i}`, Component }));
  }

  projectActions.sort((a, b) => (a.order ?? DEFAULT_ORDER) - (b.order ?? DEFAULT_ORDER) || a.id.localeCompare(b.id));
  projectPanels.sort((a, b) => a.order - b.order || a.id.localeCompare(b.id));
  panels.sort((a, b) => a.order - b.order || a.id.localeCompare(b.id));
  adminTabs.sort((a, b) => a.order - b.order || a.id.localeCompare(b.id));
  return { features, routes, menu, menuFallback, docKinds, projectActions, projectPanels, panels, adminTabs, globalButtons, topBarItems };
}

/** 서버가 끄지 않은 기능인지 — 스위치 목록이 없거나 이름이 없으면 켜진 것 */
export function isOn(owned: { enabledKey: string }, server: ServerFeatures): boolean {
  return server?.[owned.enabledKey] !== false;
}

/** 사번 계정 전용 항목을 볼 수 있는지 — 사번 계정과 관리자 */
export function canSeeStaffOnly(role: Role): boolean {
  return role === "staff" || role === "admin";
}

/** 화면에 들어올 수 있는지(로그인은 됐다고 보고 종류만 본다) */
export function roleAllows(auth: RouteAuth, role: Role): boolean {
  if (auth === "staff") return canSeeStaffOnly(role);
  if (auth === "admin") return role === "admin";
  return true;
}

export interface Viewer {
  role: Role;
  features?: ServerFeatures;
}

export interface MenuItemView {
  slot: MenuSlot;
  featureId: string;
  label: string;
  icon?: LucideIcon;
  /** 주소 이동 항목 */
  to?: string;
  /** 동작 항목(대화상자 열기 등) */
  onSelect?: (ctx: MenuActionContext) => void;
  useCount?: () => number | null;
  isActive: (pathname: string) => boolean;
}

export interface MenuGroupView {
  id: string;
  label: string;
  /** 머리글을 누르면 갈 곳 */
  to: string;
  items: MenuItemView[];
}

export interface MenuView {
  /** 보이는 항목이 하나라도 있는 묶음만 */
  groups: MenuGroupView[];
  common: MenuItemView[];
}

const startsAt = (to: string) => (pathname: string) => pathname === to || pathname.startsWith(`${to}/`);

/** 그 자리에 지금 보일 메뉴 — 자리를 차지한 기능이 켜져 있으면 그것, 없거나 꺼졌으면 대신 보일 항목 */
export function menuAt(registry: Registry, slot: MenuSlot, features?: ServerFeatures): RegisteredMenu | null {
  const main = registry.menu[slot];
  if (main && isOn(main, features)) return main;
  const spare = registry.menuFallback[slot];
  return spare && isOn(spare, features) ? spare : null;
}

function itemsOf(registry: Registry, slots: readonly MenuSlot[], viewer: Viewer): MenuItemView[] {
  const out: MenuItemView[] = [];
  for (const slot of slots) {
    const reg = menuAt(registry, slot, viewer.features);
    if (!reg) continue;
    const e = reg.entry;
    if (e.staffOnly && !canSeeStaffOnly(viewer.role)) continue;
    out.push({
      slot,
      featureId: reg.featureId,
      label: e.label,
      icon: e.icon,
      to: e.to,
      onSelect: e.onSelect,
      useCount: e.useCount,
      isActive: e.to === undefined ? () => false : (e.match ?? startsAt(e.to)),
    });
  }
  return out;
}

/** 지금 보는 사람에게 보일 메뉴 — 자리 순서대로, 자리를 차지한 기능이 있고 서버가 끄지 않았고 볼 수 있는 항목만.
 *  묶음에 보이는 항목이 없으면 묶음(머리글)도 뺀다. */
export function menuView(registry: Registry, viewer: Viewer): MenuView {
  const groups: MenuGroupView[] = [];
  for (const g of MENU_GROUPS) {
    const items = itemsOf(registry, g.slots, viewer);
    if (items.length === 0) continue;
    // 머리글이 가리키는 화면이 아직 없으면(그 기능이 없거나 꺼짐) 묶음의 첫 항목으로 보낸다
    const reachable =
      g.to === "/" ||
      items.some((it) => it.to === g.to) ||
      registry.routes.some((r) => r.path === g.to && isOn(r, viewer.features));
    groups.push({ id: g.id, label: g.label, to: reachable ? g.to : (items.find((it) => it.to)?.to ?? g.to), items });
  }
  return { groups, common: itemsOf(registry, COMMON_SLOTS, viewer) };
}

/** 자리가 속한 묶음 — 공통 자리면 null */
export function groupOfSlot(slot: MenuSlot): MenuGroupDef | null {
  return MENU_GROUPS.find((g) => g.slots.includes(slot)) ?? null;
}

export interface RouteMatch {
  route: RegisteredRoute;
  params: RouteParams;
}

/** 주소 → 등록된 화면(서버 스위치와 무관하게 찾는다). 화면을 고르는 라우터와 같은 순위로 고른다 —
 *  등록 순서가 아니라 더 구체적인 주소가 이긴다(`/trends/new` 는 `/trends/:id` 보다 먼저). */
export function matchFeatureRoute(registry: Registry, pathname: string): RouteMatch | null {
  if (registry.routes.length === 0) return null;
  const table = registry.routes.map((route, index) => ({ path: route.path, id: String(index) }));
  const hit = matchRoutes(table, pathname)?.at(-1);
  if (!hit) return null;
  const route = registry.routes[Number(hit.route.id)];
  if (!route) return null;
  // 라우터는 끝의 `/` 차이를 받아 준다 — 매개변수는 그 주소 꼴로 다시 읽는다
  const params = matchPath({ path: route.path, end: true }, pathname)?.params ?? hit.params;
  return { route, params };
}

/** 문서 종류 → 이름·여는 주소. 등록한 기능이 없거나 꺼졌으면 null */
export function docKindOf(registry: Registry, kind: string, features?: ServerFeatures): RegisteredDocKind | null {
  const d = registry.docKinds.find((x) => x.kind === kind);
  return d && isOn(d, features) ? d : null;
}

/** 문서를 여는 주소 — 종류를 등록한 기능이 없으면 null(카드는 이름만 보인다) */
export function openDoc(registry: Registry, doc: DocRef, features?: ServerFeatures): string | null {
  return docKindOf(registry, doc.kind, features)?.open(doc) ?? null;
}

/** 과제 폴더에 보일 동작 버튼 — 순서대로, 서버가 끄지 않았고 볼 수 있고 `when` 을 지난 것만 */
export function projectActionsFor(registry: Registry, project: ProjectRef, viewer: Viewer): RegisteredProjectAction[] {
  return registry.projectActions.filter(
    (a) => isOn(a, viewer.features) && (!a.staffOnly || canSeeStaffOnly(viewer.role)) && (a.when ? a.when(project) : true),
  );
}

/** 과제 폴더 안에 그릴 패널 — 순서대로, 서버가 끄지 않았고 볼 수 있고 `when` 을 지난 것만 */
export function projectPanelsFor(registry: Registry, project: ProjectRef, viewer: Viewer): RegisteredProjectPanel[] {
  return registry.projectPanels.filter(
    (p) => isOn(p, viewer.features) && (!p.staffOnly || canSeeStaffOnly(viewer.role)) && (p.when ? p.when(project) : true),
  );
}

/** 화면 자리(slot)에 그릴 패널 — 순서대로, 서버가 끄지 않았고 볼 수 있는 것만 */
export function panelsFor(registry: Registry, slot: PanelSlot, viewer: Viewer): RegisteredPanel[] {
  return registry.panels.filter((p) => p.slot === slot && isOn(p, viewer.features) && (!p.staffOnly || canSeeStaffOnly(viewer.role)));
}

export function adminTabsOf(registry: Registry, features?: ServerFeatures): RegisteredAdminTab[] {
  return registry.adminTabs.filter((t) => isOn(t, features));
}

export function componentsOn(list: readonly RegisteredComponent[], features?: ServerFeatures): RegisteredComponent[] {
  return list.filter((c) => isOn(c, features));
}

/** `import.meta.glob` 결과 → manifest 목록(파일 경로 순 — 순서가 빌드마다 같다) */
export function collectManifests(modules: Record<string, { feature?: FeatureManifest }>): FeatureManifest[] {
  return Object.keys(modules)
    .sort()
    .map((path) => {
      const feature = modules[path]?.feature;
      if (!feature) throw new Error(`기능 등록 오류: ${path} 가 \`feature\` 를 내보내지 않습니다.`);
      return feature;
    });
}

/** 이 앱에 들어 있는 기능 전부 — `features/<기능>/feature.tsx` 를 두면 여기 모인다 */
export const registry: Registry = buildRegistry(
  collectManifests(import.meta.glob<{ feature?: FeatureManifest }>("../features/*/feature.tsx", { eager: true })),
);
