import { Suspense } from "react";
import { SkeletonBlock } from "@/components/ui/skeleton";
import { FeatureOffNotice, Guard } from "./access";
import { isOn, type RegisteredRoute } from "./registry";
import { useServerFeatures } from "./useFeatures";

export function ScreenFallback() {
  return (
    <div className="min-h-64 py-6">
      <SkeletonBlock lines={4} />
    </div>
  );
}

/** 등록된 화면 하나 — 서버가 껐으면 안내, 아니면 `auth` 로 감싸고 화면 코드를 나눠 받는 동안 틀은 그대로 둔다.
 *  서버 스위치는 여기서 읽는다 — App 이 `/healthz` 응답마다 다시 그려지지 않게(첫 화면 그리는 순서가 바뀌지 않게). */
export function FeatureScreen({ route }: { route: RegisteredRoute }) {
  const features = useServerFeatures();
  if (!isOn(route, features)) return <FeatureOffNotice />;
  return (
    <Guard auth={route.auth}>
      <Suspense fallback={<ScreenFallback />}>
        <route.Component />
      </Suspense>
    </Guard>
  );
}
