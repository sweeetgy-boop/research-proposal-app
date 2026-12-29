/** 물음 상자를 나눠 받는 껍데기 — `feature.tsx` 는 첫 화면 묶음에 들어간다 */
import * as React from "react";

const Asker = React.lazy(() => import("./RatingAsker"));

export function RatingAsker() {
  return (
    <React.Suspense fallback={null}>
      <Asker />
    </React.Suspense>
  );
}
