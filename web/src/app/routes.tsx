/** 등록된 화면을 라우트로 펼친다 — App.tsx 가 `<Routes>` 안 한 군데에서 부른다. */
import { Route } from "react-router";
import { FeatureScreen } from "./FeatureScreen";
import { isOn, type RegisteredRoute, type ServerFeatures } from "./registry";

/** `<Route>` 의 자식으로 넣을 라우트 목록 (`<Routes>` 는 `<Route>` 만 받으므로 컴포넌트가 아니라 함수) */
export function featureRoutes(routes: readonly RegisteredRoute[], features: ServerFeatures) {
  return routes.map((r) => <Route key={r.path} path={r.path} element={<FeatureScreen route={r} off={!isOn(r, features)} />} />);
}
