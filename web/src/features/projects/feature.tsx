import { useQuery } from "@tanstack/react-query";
import type { FeatureManifest } from "@/app/feature";
import { listProjects, projectKeys } from "./api";

/** 내 과제 건수 — 내 과제 화면과 같은 캐시 키. 메뉴가 로그인 뒤에만 부른다 */
function useProjectCount(): number | null {
  const q = useQuery({ queryKey: projectKeys.all, queryFn: listProjects });
  return q.data ? q.data.projects.length : null;
}

/** 과제 폴더 (ADR 0092) — 내 과제(목록)와 과제 폴더. 서버 스위치 이름은 `projects`
 *  (`config/projects.yaml enabled`). 꺼지면 이 메뉴 자리에 종전 "내 제안서"(`features/runs`)가 돌아온다.
 *  제안서 문서는 여기서 여는 주소를 정한다 — 다른 문서 종류는 그 문서를 만드는 기능이 등록한다. */
export const feature: FeatureManifest = {
  id: "projects",
  menu: { slot: "projects", to: "/projects", label: "내 과제", useCount: useProjectCount },
  routes: [
    { path: "/projects", auth: "login", crumb: "내 과제", lazy: () => import("./ProjectList") },
    { path: "/projects/:id", auth: "login", crumb: "과제 폴더", lazy: () => import("./ProjectFolder") },
  ],
  docKinds: [{ kind: "proposal", label: "제안서", open: (doc) => `/runs/${doc.doc_id}` }],
};
