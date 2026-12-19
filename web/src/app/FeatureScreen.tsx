import { Suspense } from "react";
import { SkeletonBlock } from "@/components/ui/skeleton";
import { FeatureOffNotice, Guard } from "./access";
import { isOn, type RegisteredRoute } from "./registry";
import { useServerFeaturesState } from "./useFeatures";

export function ScreenFallback() {
  return (
    <div className="min-h-64 py-6">
      <SkeletonBlock lines={4} />
    </div>
  );
}

/** 등록된 화면 하나 — 서버가 껐으면 안내, 아니면 `auth` 로 감싸고 화면 코드를 나눠 받는 동안 틀은 그대로 둔다.
 *  서버 스위치는 여기서 읽는다 — App 이 `/healthz` 응답마다 다시 그려지지 않게(첫 화면 그리는 순서가 바뀌지 않게).
 *  스위치를 아직 받는 중이면 뼈대만 보인다 — 꺼진 기능의 화면이 응답 전에 잠깐 그려지지 않게. 조회가 실패하면
 *  전부 켜진 것으로 보고 그린다(종전과 같다). 조회는 화면 하단 버전과 같은 한 번뿐이다. */
export function FeatureScreen({ route }: { route: RegisteredRoute }) {
  const { features, loading } = useServerFeaturesState();
  if (loading) return <ScreenFallback />;
  if (!isOn(route, features)) return <FeatureOffNotice />;
  return (
    <Guard auth={route.auth}>
      <Suspense fallback={<ScreenFallback />}>
        <route.Component />
      </Suspense>
    </Guard>
  );
}
