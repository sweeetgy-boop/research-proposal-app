/** 위쪽 경로 표시 — 주소 → "Research Studio › 연구작업실 › …". 순수 함수(제안서 제목은 밖에서 넣는다). */
import { stepLabel, runStepFromSub } from "@/lib/runSteps";
import {
  HOME_LABEL,
  groupOfSlot,
  matchFeatureRoute,
  menuAt,
  registry as defaultRegistry,
  type Registry,
  type ServerFeatures,
} from "@/app/registry";

export const APP_NAME = "Research Studio";

export interface Crumb {
  label: string;
  /** 누르면 갈 곳. 없으면 지금 화면(마지막 칸) */
  to?: string;
}

const RUN_SUB: Record<string, string> = {
  "": "진행",
  idea: "아이디어",
  precheck: "유사과제",
  draft: "초안 보기",
  edit: "직접 수정",
  versions: "버전·비교",
  "final-review": "최종 검토",
  "submit-check": "제출 전 점검",
  finalize: "최종 마무리",
};

const NEW_SUB: Record<string, { label: string; step: number }> = {
  "/new": { label: "아이디어 입력", step: 1 },
  "/new/precheck": { label: "유사과제 확인", step: 2 },
  "/new/brief": { label: "선행연구 브리핑", step: 2 },
  "/new/clarify": { label: "보강 질문", step: 3 },
};

/** 등록 틀 밖에 남은 화면(메뉴 항목이 없는 것) */
const PAGES: Record<string, string> = {
  "/search": "자료 검색",
};

const circled = (n: number) => "①②③④⑤⑥"[n - 1] ?? "";

export interface CrumbContext {
  /** 기본은 이 앱에 든 기능 전부 */
  registry?: Registry;
  /** 화면이 정한 마지막 칸 제목(`useCrumbTitle`) — 등록된 화면에서만 쓴다 */
  title?: string | null;
  /** 서버 기능 스위치 — 꺼진 기능의 메뉴 대신 보일 항목을 고를 때 쓴다(없으면 전부 켜진 것) */
  features?: ServerFeatures;
}

/** 경로 → 칸 목록. 첫 칸은 앱 이름, 둘째 칸은 묶음(연구작업실·연구정보실). runTitle 은 제안서 안에서만 쓴다.
 *  메뉴 이름과 등록된 화면의 칸 이름은 기능 등록 틀(`app/registry`)에서 읽는다. */
export function crumbsFor(pathname: string, runTitle?: string | null, ctx: CrumbContext = {}): Crumb[] {
  const registry = ctx.registry ?? defaultRegistry;
  const menus = [...Object.values(registry.menu), ...Object.values(registry.menuFallback)];
  const app: Crumb = { label: APP_NAME, to: "/" };
  const base: Crumb[] = [app, { label: HOME_LABEL, to: "/" }];
  const path = pathname.replace(/\/+$/, "") || "/";
  if (path === "/") return [app, { label: HOME_LABEL }];

  const n = NEW_SUB[path];
  if (n) return [...base, { label: registry.menu.new?.entry.label ?? "새 제안서", to: "/new" }, { label: `${circled(n.step)} ${n.label}` }];

  // 기능이 등록한 화면 — 묶음 › (그 기능의 메뉴) › 화면
  const hit = matchFeatureRoute(registry, path);
  if (hit) {
    // 메뉴 없는 기능은 주소가 그 아래에 있는 메뉴의 것이다(연구동향보고서 › 주간·월간)
    const menu = (menus.find((m) => m.featureId === hit.route.featureId) ?? menus.find((m) => m.entry.to && m.entry.to !== "/" && path.startsWith(`${m.entry.to}/`)))?.entry;
    const group = menu ? groupOfSlot(menu.slot) : null;
    const head: Crumb[] =
      group && group.to !== "/"
        ? [app, { label: group.label, to: registry.routes.some((r) => r.path === group.to) ? group.to : (menu?.to ?? "/") }]
        : base;
    const crumb = hit.route.crumb;
    const label = (ctx.title ?? "").trim() || (typeof crumb === "string" ? crumb : crumb(hit.params));
    const parent: Crumb[] = menu?.to && menu.to !== path ? [{ label: menu.label, to: menu.to }] : [];
    return [...head, ...parent, { label }];
  }

  // 메뉴 항목이 가리키는 화면(라우트는 App.tsx 에 남은 것)
  const item = menus.find((m) => m.entry.to === path)?.entry;
  if (item) return [...base, { label: item.label }];
  const page = PAGES[path];
  if (page) return [...base, { label: page }];

  const m = /^\/runs\/([^/]+)(?:\/([a-z-]+))?$/.exec(path);
  if (m) {
    const sub = m[2] ?? "";
    const title = (runTitle ?? "").trim() || "제목 미정";
    const step = runStepFromSub(sub || undefined);
    const subLabel = RUN_SUB[sub] ?? stepLabel(step ?? 0);
    const last = step ? `${circled(step)} ${subLabel}` : subLabel;
    // 제안서가 든 목록 — "내 과제"(/projects), 과제 폴더가 꺼져 있으면 "내 제안서"(/runs)
    const list = menuAt(registry, "projects", ctx.features)?.entry;
    const parent: Crumb = list?.to ? { label: list.label, to: list.to } : { label: "내 제안서", to: "/runs" };
    return [...base, parent, { label: title, to: `/runs/${m[1]}` }, { label: last }];
  }
  return [app, { label: HOME_LABEL }];
}
