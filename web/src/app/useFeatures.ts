/** registry 를 화면에서 읽는 훅 — 지금 보는 사람(로그인 종류)과 서버 기능 스위치를 반영한다. */
import * as React from "react";
import { useQuery } from "@tanstack/react-query";
import { getHealth } from "@/api/endpoints";
import { keys } from "@/api/hooks";
import { useLoggedIn, useSessionRole } from "@/auth/useSession";
import type { DocRef, ProjectRef } from "./feature";
import { RegistryContext } from "./registryContext";
import {
  adminTabsOf,
  componentsOn,
  docKindOf,
  menuView,
  openDoc,
  projectActionsFor,
  type MenuView,
  type RegisteredAdminTab,
  type RegisteredComponent,
  type RegisteredDocKind,
  type RegisteredProjectAction,
  type Registry,
  type Role,
  type ServerFeatures,
  type Viewer,
} from "./registry";

export function useRegistry(): Registry {
  return React.useContext(RegistryContext);
}

/** 서버 기능 스위치(`/healthz features`) — 화면 하단 버전·AI 상태 띠와 같은 조회(같은 캐시 키)를 함께 쓴다.
 *  새 호출을 더하지 않는다. 응답에 `features` 가 없거나 조회가 실패하면 undefined = 전부 켜짐. */
export function useServerFeatures(): ServerFeatures {
  return useQuery({
    queryKey: keys.health,
    queryFn: getHealth,
    staleTime: 5 * 60_000,
    retry: false,
    select: (h) => h.features ?? null,
  }).data;
}

/** 지금 보는 사람 — 로그인 전이면 role 은 null */
export function useViewer(): Viewer {
  const loggedIn = useLoggedIn();
  const sessionRole = useSessionRole();
  const role: Role = loggedIn ? sessionRole : null;
  const features = useServerFeatures();
  return React.useMemo(() => ({ role, features }), [role, features]);
}

/** 왼쪽 메뉴(넓은 화면 사이드바·좁은 화면 접는 메뉴 공용) */
export function useMenu(): MenuView {
  const registry = useRegistry();
  const viewer = useViewer();
  return React.useMemo(() => menuView(registry, viewer), [registry, viewer]);
}

/** 과제 폴더(A3)용 — 문서 종류 이름·여는 주소 */
export function useDocKinds(): { of: (kind: string) => RegisteredDocKind | null; open: (doc: DocRef) => string | null } {
  const registry = useRegistry();
  const features = useServerFeatures();
  return React.useMemo(
    () => ({ of: (kind: string) => docKindOf(registry, kind, features), open: (doc: DocRef) => openDoc(registry, doc, features) }),
    [registry, features],
  );
}

/** 과제 폴더(A3)용 — 이 과제에 보일 동작 버튼 */
export function useProjectActions(project: ProjectRef | null | undefined): RegisteredProjectAction[] {
  const registry = useRegistry();
  const viewer = useViewer();
  return React.useMemo(() => (project ? projectActionsFor(registry, project, viewer) : []), [registry, project, viewer]);
}

/** 관리자 화면(A4)용 탭 */
export function useAdminTabs(): RegisteredAdminTab[] {
  const registry = useRegistry();
  const features = useServerFeatures();
  return React.useMemo(() => adminTabsOf(registry, features), [registry, features]);
}

/** 모든 화면에 떠 있는 버튼(화면 틀이 그린다) */
export function useGlobalButtons(): RegisteredComponent[] {
  const registry = useRegistry();
  const features = useServerFeatures();
  return React.useMemo(() => componentsOn(registry.globalButtons, features), [registry, features]);
}

/** 위쪽 막대에 놓는 것(알림 종 등) */
export function useTopBarItems(): RegisteredComponent[] {
  const registry = useRegistry();
  const features = useServerFeatures();
  return React.useMemo(() => componentsOn(registry.topBarItems, features), [registry, features]);
}
