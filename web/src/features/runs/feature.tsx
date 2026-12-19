import { useQuery } from "@tanstack/react-query";
import { listRuns } from "@/api/endpoints";
import { keys } from "@/api/hooks";
import type { FeatureManifest } from "@/app/feature";

/** 내 제안서 건수 — 내 제안서 화면과 같은 캐시 키. 메뉴가 로그인 뒤에만 부른다 */
function useRunCount(): number | null {
  const q = useQuery({ queryKey: keys.runs, queryFn: () => listRuns(50) });
  return q.data ? q.data.runs.length : null;
}

/** 내 제안서(목록). 과제 폴더가 들어오면 `projects` 자리는 "내 과제"(/projects)가 차지한다 —
 *  그때 이 파일의 `menu` 를 지우고 `/runs` 는 `/projects` 로 넘긴다. 제안서 안 화면(`/runs/:id/…`)은 App.tsx. */
export const feature: FeatureManifest = {
  id: "proposal-list",
  menu: { slot: "projects", to: "/runs", label: "내 제안서", useCount: useRunCount },
  routes: [{ path: "/runs", auth: "login", crumb: "내 제안서", lazy: () => import("@/routes/Runs") }],
};
