/** `/runs` — 과제 폴더가 켜져 있으면 내 과제(`/projects`)로 넘기고, 서버가 껐을 때만 종전 "내 제안서" 목록을 그린다.
 *  스위치는 이 화면을 감싼 `FeatureScreen` 이 이미 받아 둔 것을 읽는다(받는 중에는 이 화면이 그려지지 않는다). */
import { Navigate } from "react-router";
import { useRegistry, useServerFeatures } from "@/app/useFeatures";
import { isOn } from "@/app/registry";
import Runs from "@/routes/Runs";

export default function RunsEntry() {
  const registry = useRegistry();
  const features = useServerFeatures();
  const projects = registry.menu.projects;
  if (projects?.entry.to && projects.entry.to !== "/runs" && isOn(projects, features)) {
    return <Navigate to={projects.entry.to} replace />;
  }
  return <Runs />;
}
