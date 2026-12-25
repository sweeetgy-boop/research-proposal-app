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
  /** 대신 보일 항목 — 이 자리를 차지한 기능이 없거나 서버가 껐을 때만 보인다
   *  (과제 폴더가 꺼지면 "내 과제" 자리에 종전 "내 제안서"가 돌아온다). 한 자리에 하나만 */
  fallback?: boolean;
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

/** 과제에 달린 문서 한 줄 — `GET /v1/projects…` 응답의 `documents[]` (ADR 0092).
 *  시험·옛 응답도 받을 수 있게 `doc_id`·`kind` 말고는 모두 선택 칸이다. */
export interface DocRef {
  doc_id: string;
  /** 문서 종류 코드 — 모르는 종류가 올 수 있다(나중 버전이 더한 종류) */
  kind: string;
  /** 서버가 아는 종류 이름("제안서"·"연구계획서" …, 모르면 "문서") */
  kind_label?: string;
  title?: string;
  /** 제안서(source "run")면 제안서 상태 코드, 작업 문서면 draft|done */
  status?: string;
  /** 작업 문서의 상태 이름("작성 중"·"완료"). 제안서는 빈 값 — 화면이 제안서 목록과 같은 표로 바꾼다 */
  status_label?: string;
  /** "run" 이면 doc_id 가 제안서 번호 */
  source?: "run" | "doc";
  updated_at?: string;
  /** 잠긴 문서(ADR 0108) — 더 새 버전에서 만들었거나 그 문서의 기능이 꺼져 있어 지금은 열 수 없다. 제목·종류만 보인다.
   *  기능의 패널·고르기 목록은 `@/lib/lockedDoc` 의 `openDocs()` 로 잠긴 문서를 뺀다 */
  locked?: boolean;
  /** 잠긴 까닭의 안내 문구(서버가 준다) */
  lock_message?: string;
}

/** 과제의 기한 한 줄 — `basis` 는 근거(조항 번호 등, 없으면 빈 값) */
export interface DeadlineRef {
  key: string;
  label: string;
  /** YYYY-MM-DD */
  date: string;
  basis?: string;
  /** 오늘부터 남은 날 수(지났으면 음수) */
  days_left?: number;
}

export interface StageStep {
  key: string;
  label: string;
  /** past = 지나온 단계(그 단계의 일이 끝났다는 뜻이 아니다 — 완료 표시를 붙이지 않는다) */
  state: "past" | "current" | "todo";
}

/** 과제 한 건 — `GET /v1/projects…` 응답의 `project` (ADR 0092). 확장 기능이 더한 칸은 이름으로 읽는다 */
export interface ProjectRef {
  id: string;
  title?: string;
  started_on?: string | null;
  due_on?: string | null;
  documents?: DocRef[];
  archived?: boolean;
  /** 현재 단계 코드(proposal·review·plan·running·done)와 이름 */
  stage?: string;
  stage_label?: string;
  stage_steps?: StageStep[];
  doc_count?: number;
  deadlines?: DeadlineRef[];
  next_deadline?: DeadlineRef | null;
  created_at?: string;
  /** 과제와 달린 문서 가운데 가장 최근 수정 시각 */
  updated_at?: string;
  /** "auto" = 기존 제안서를 옮기며 앱이 만든 과제 */
  origin?: "user" | "auto";
  /** 확장 기능이 과제 응답에 더한 칸 */
  [extra: string]: unknown;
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

/** 과제 폴더 안에 그리는 패널(기한·예상 성과·공유 …) — 화면은 `{ project }` 를 받는다 */
export type ProjectPanel = {
  id: string;
  /** 작은 수가 먼저(기본 100) */
  order?: number;
  /** 사번 계정(과 관리자)에게만 보인다 */
  staffOnly?: boolean;
  when?: (project: ProjectRef) => boolean;
} & (
  | { lazy: () => Promise<{ default: ComponentType<{ project: ProjectRef }> }>; element?: never }
  | { element: ComponentType<{ project: ProjectRef }>; lazy?: never }
);

/** 과제 폴더 밖 화면의 작은 패널 자리(ADR 0097) — 자리마다 화면이 넘겨 주는 값.
 *  - precheck: ② 유사과제 확인 화면의 결과 아래([다음] 막대 위). `idea` = 지금 입력(제안 글 — 서버로 보낼 꼴)
 *  - plan: 연구계획서 화면의 연구개발비 표 아래(계획서 칸 묶음 안 — 패널은 `<form>` 을 쓰지 않는다)
 *  - finalize: ⑥ 최종 마무리 화면의 [HWPX 내려받기] 단추 위(ADR 0116). 마무리 양식(`<form>`) 안이다 — 패널은
 *    `<form>` 을 쓰지 않고, 패널 안의 Enter·단추가 마무리를 일으키지 않게 틀이 막는다(`FeaturePanels inForm`).
 *    단추는 `type="button"`(공용 `Button` 은 이것이 기본)만 쓰고, 패널이 띄운 창(대화 상자) 안에도 `<form>` 을 쓰지 않는다
 *    — 화면에서는 떨어져 보여도 창의 제출이 마무리 양식까지 올라온다 */
export interface PanelSlotProps {
  precheck: { idea: Record<string, unknown> };
  /** dirty = 계획서 칸에 저장하지 않은 고침이 있다(그때 패널은 계획서 값을 바꾸지 않는다) */
  plan: { planDocId: string; planVersion: number; projectId: string | null; dirty: boolean };
  /** runId = 제안서 번호, version = 마무리할 버전(초안 전이면 null), status = 제안서 상태 코드(화면에 그대로 내지 않는다),
   *  utilization = 위 체크 칸에 지금 보이는 실용화 계획 항목(저장 전 포함), utilizationSaved = 그 가운데 저장된 값 —
   *  화면이 주지 않으면 없음 */
  finalize: { runId: string; version: number | null; status: string; utilization?: string[]; utilizationSaved?: string[] };
}
export type PanelSlot = keyof PanelSlotProps;

type PanelOf<S extends PanelSlot> = {
  slot: S;
  id: string;
  /** 작은 수가 먼저(기본 100) */
  order?: number;
  /** 사번 계정(과 관리자)에게만 보인다 */
  staffOnly?: boolean;
} & (
  | { lazy: () => Promise<{ default: ComponentType<PanelSlotProps[S]> }>; element?: never }
  | { element: ComponentType<PanelSlotProps[S]>; lazy?: never }
);

/** 화면 자리에 그리는 패널 — 자리마다 그 자리의 값(`PanelSlotProps[slot]`)을 받는다(패널마다 오류 경계가 있다) */
export type FeaturePanel = { [S in PanelSlot]: PanelOf<S> }[PanelSlot];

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
  /** 과제 폴더 안에 그리는 패널 */
  projectPanels?: ProjectPanel[];
  /** 과제 폴더 밖 화면(② 유사과제 확인·연구계획서·⑥ 최종 마무리)의 패널 자리 */
  panels?: FeaturePanel[];
  adminTabs?: AdminTab[];
  /** 모든 화면에 떠 있는 버튼 — 화면 틀(Layout)이 그린다 */
  globalButtons?: ComponentType[];
  /** 위쪽 막대 오른쪽(통합 검색과 작성 가이드 사이)에 놓는 것 — 알림 종 등 */
  topBarItems?: ComponentType[];
  /** 서버 `/healthz features` 의 이름. 그 값이 false 면 이 기능의 메뉴·화면·확장 지점을 숨긴다. 기본은 `id` */
  enabledKey?: string;
}
