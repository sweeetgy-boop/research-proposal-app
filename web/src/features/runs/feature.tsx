import { useQuery } from "@tanstack/react-query";
import { listRuns } from "@/api/endpoints";
import { keys } from "@/api/hooks";
import type { FeatureManifest } from "@/app/feature";

/** 내 제안서 건수 — 내 제안서 화면과 같은 캐시 키. 메뉴가 로그인 뒤에만 부른다 */
function useRunCount(): number | null {
  const q = useQuery({ queryKey: keys.runs, queryFn: () => listRuns(50) });
  return q.data ? q.data.runs.length : null;
}

/** 내 제안서(목록) — 과제 폴더(`features/projects`, ADR 0092)가 켜져 있으면 `/runs` 는 `/projects` 로 넘기고
 *  메뉴에도 나오지 않는다. 서버가 과제 폴더를 껐을 때만(`/healthz features.projects === false`) 이 메뉴가
 *  "내 과제" 자리에 돌아오고 `/runs` 가 종전 목록을 그린다. 제안서 안 화면(`/runs/:id/…`)은 App.tsx. */
export const feature: FeatureManifest = {
  id: "proposal-list",
  menu: { slot: "projects", to: "/runs", label: "내 제안서", useCount: useRunCount, fallback: true },
  routes: [{ path: "/runs", auth: "login", crumb: "내 제안서", lazy: () => import("./RunsEntry") }],
};
