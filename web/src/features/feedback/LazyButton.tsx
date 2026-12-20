/** 떠 있는 단추를 나눠 받는 껍데기 — `feature.tsx` 는 첫 화면 묶음에 들어가므로 단추·대화상자 코드는 따로 받는다 */
import * as React from "react";

const Button = React.lazy(() => import("./FeedbackButton"));

export function FeedbackButton() {
  return (
    <React.Suspense fallback={null}>
      <Button />
    </React.Suspense>
  );
}
