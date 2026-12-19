import { Suspense } from "react";
import { SkeletonBlock } from "@/components/ui/skeleton";
import { FeatureOffNotice, Guard } from "./access";
import type { RegisteredRoute } from "./registry";

export function ScreenFallback() {
  return (
    <div className="min-h-64 py-6">
      <SkeletonBlock lines={4} />
    </div>
  );
}

/** 등록된 화면 하나 — 서버가 껐으면 안내, 아니면 `auth` 로 감싸고 화면 코드를 나눠 받는 동안 틀은 그대로 둔다 */
export function FeatureScreen({ route, off }: { route: RegisteredRoute; off: boolean }) {
  if (off) return <FeatureOffNotice />;
  return (
    <Guard auth={route.auth}>
      <Suspense fallback={<ScreenFallback />}>
        <route.Component />
      </Suspense>
    </Guard>
  );
}
