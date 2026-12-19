/** 웹 기능 등록 틀 (ADR 0091) — 기능 하나 = `features/<기능>/feature.tsx` 가 내보내는 `feature: FeatureManifest`.
 *  `app/registry.ts` 가 모아서 메뉴·라우트·과제 폴더 확장 지점에 꽂는다. 공용 파일(App·Sidebar·crumbs …)은 고치지 않는다.
 *  manifest 파일은 첫 화면 번들에 들어간다 — 화면 코드는 `lazy: () => import("./Screen")` 로만 가리킨다. */
import type { ComponentType } from "react";
import type { LucideIcon } from "lucide-react";

/** 왼쪽 메뉴 자리 — 묶음과 순서는 registry 가 정한다. 자리를 차지한 기능이 있을 때만 그 메뉴가 보인다. */
export type MenuSlot = "new" | "projects" | "review" | "refine" | "patents" | "trends" | "promo" | "guide" | "sources" | "feedback";

/** 화면에 들어올 수 있는 사람 — public: 누구나 / login: 로그인 / staff: 사번 계정 또는 관리자 / admin: 관리자 토큰만 */
export type RouteAuth = "public" | "login" | "staff" | "admin";

export type RouteParams = Record<string, string | undefined>;

interface RouteBase {
  /** react-router 경로 ("/trends", "/trends/:id") */
  path: string;
  auth: RouteAuth;
  /** 위쪽 경로 표시의 마지막 칸. 제목처럼 화면이 알아야 하는 값은 화면에서 `useCrumbTitle(제목)` 으로 바꾼다 */
  crumb: string | ((params: RouteParams) => string);
}

/** 화면 코드는 나눠 받는다(`lazy`). 아주 작은 화면만 `element` 로 바로 넣는다 */
export type FeatureRoute = RouteBase &
  ({ lazy: () => Promise<{ default: ComponentType }>; element?: never } | { element: ComponentType; lazy?: never });

/** 메뉴를 눌렀을 때 주소 이동 대신 동작(대화상자 열기 등)을 하는 항목이 받는 도우미 */
export interface MenuActionContext {
  /** 로그인돼 있으면 바로, 아니면 로그인 창을 띄운 뒤 이어 간다 */
  requireLogin: (next?: string | (() => void)) => void;
}

interface MenuBase {
  slot: MenuSlot;
  label: string;
  /** 사번 계정(과 관리자)에게만 보인다 — 로그인 전·공용 계정에는 숨긴다 */
  staffOnly?: boolean;
  /** 없으면 자리의 기본 아이콘 */
  icon?: LucideIcon;
  /** 항목 오른쪽 건수(훅). 로그인 뒤에만 불린다 — null 이면 표시하지 않는다 */
  useCount?: () => number | null;
}

export type FeatureMenu = MenuBase &
  (
    | {
        to: string;
        /** 이 주소에서 선택된 것으로 볼지 — 없으면 `to` 와 같거나 `to/` 로 시작할 때 */
        match?: (pathname: string) => boolean;
        onSelect?: never;
      }
    | { onSelect: (ctx: MenuActionContext) => void; to?: never; match?: never }
  );

/** 과제 폴더(A3)가 문서 카드·동작 버튼에 넘기는 값의 최소 모양(공통 설계 §2 의 DocLink·Project).
 *  A3 가 실제 응답 타입에 맞춰 넓힌다 — 기능은 여기 있는 칸만 믿는다. */
export interface DocRef {
  doc_id: string;
  kind: string;
  title?: string;
  status?: string;
  /** "run" 이면 doc_id 가 제안서 번호 */
  source?: "run" | "doc";
  updated_at?: string;
}

export interface ProjectRef {
  id: string;
  title?: string;
  started_on?: string | null;
  due_on?: string | null;
  documents?: DocRef[];
  archived?: boolean;
}

/** 과제 폴더(A3)의 문서 카드 — 문서 종류별 이름과 여는 주소 */
export interface DocKindDef {
  kind: string;
  label: string;
  open: (doc: DocRef) => string;
}

/** 과제 폴더(A3)의 동작 버튼 */
export interface ProjectAction {
  id: string;
  label: string;
  to: (project: ProjectRef) => string;
  /** 사번 계정(과 관리자)에게만 보인다 */
  staffOnly?: boolean;
  when?: (project: ProjectRef) => boolean;
  /** 작은 수가 먼저(기본 100) */
  order?: number;
}

/** 관리자 화면(A4)의 탭 */
export type AdminTab = { id: string; label: string; order?: number } & (
  | { lazy: () => Promise<{ default: ComponentType }>; element?: never }
  | { element: ComponentType; lazy?: never }
);

export interface FeatureManifest {
  /** 기능 이름(영문 소문자·숫자·`-`·`_`). 서버 기능 스위치 이름과 같으면 `enabledKey` 를 적지 않아도 된다 */
  id: string;
  routes?: FeatureRoute[];
  menu?: FeatureMenu;
  docKinds?: DocKindDef[];
  projectActions?: ProjectAction[];
  adminTabs?: AdminTab[];
  /** 모든 화면에 떠 있는 버튼 — 화면 틀(Layout)이 그린다 */
  globalButtons?: ComponentType[];
  /** 위쪽 막대 오른쪽(통합 검색과 작성 가이드 사이)에 놓는 것 — 알림 종 등 */
  topBarItems?: ComponentType[];
  /** 서버 `/healthz features` 의 이름. 그 값이 false 면 이 기능의 메뉴·화면·확장 지점을 숨긴다. 기본은 `id` */
  enabledKey?: string;
}
