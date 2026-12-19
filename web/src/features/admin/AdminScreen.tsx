/** 관리자 화면 틀 (ADR 0093) — 탭만 그린다. 탭은 기능이 `adminTabs` 로 더한다(`useAdminTabs()`).
 *  지금 탭은 주소의 `?tab=` 에 둔다(새로 고쳐도 그 탭). 탭 하나의 오류는 그 탭 안에 가둔다. */
import { Suspense } from "react";
import { useSearchParams } from "react-router";
import { ScreenFailedNotice } from "@/app/access";
import { ErrorBoundary } from "@/app/ErrorBoundary";
import { useAdminTabs } from "@/app/useFeatures";
import { Eyebrow } from "@/components/ui/eyebrow";
import { SkeletonBlock } from "@/components/ui/skeleton";
import { TabPanel, Tabs } from "@/components/ui/tabs";

export default function AdminScreen() {
  const tabs = useAdminTabs();
  const [params, setParams] = useSearchParams();
  const wanted = params.get("tab");
  const current = tabs.find((t) => t.id === wanted) ?? tabs[0];
  const select = (id: string) => {
    const next = new URLSearchParams(params);
    next.set("tab", id);
    setParams(next, { replace: true });
  };
  return (
    <div className="space-y-4">
      <header>
        <Eyebrow>ADMIN</Eyebrow>
        <h1 className="mt-1 text-xl font-semibold">관리자 화면</h1>
      </header>
      {!current ? (
        <p className="text-sm text-muted-foreground">보일 탭이 없습니다.</p>
      ) : (
        <>
          <Tabs items={tabs.map((t) => ({ id: t.id, label: t.label }))} value={current.id} onChange={select} label="관리자 화면 탭" />
          <TabPanel id={current.id} active>
            <ErrorBoundary resetKey={current.id} fallback={<ScreenFailedNotice />}>
              <Suspense fallback={<SkeletonBlock lines={4} />}>
                <current.Component />
              </Suspense>
            </ErrorBoundary>
          </TabPanel>
        </>
      )}
    </div>
  );
}
