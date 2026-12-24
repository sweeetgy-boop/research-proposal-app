/** 과제 폴더 밖 화면의 패널 자리 (ADR 0097) — 화면은 자기 자리에 한 줄만 둔다:
 *
 *    <FeaturePanels slot="precheck" props={{ idea }} />      // ② 유사과제 확인 — 결과 아래, [다음] 막대 위
 *    <FeaturePanels slot="plan" props={{ planDocId, planVersion, projectId }} />   // 연구계획서 — 연구개발비 표 아래
 *    <FeaturePanels slot="finalize" props={{ runId, version, status }} inForm />   // ⑥ 최종 마무리 — [HWPX 내려받기] 단추 위
 *
 *  기능은 manifest 에 `panels: [{ slot: "plan", id, lazy: () => import("./PlanPanel"), order }]` 를 둔다.
 *  서버가 끈 기능·볼 수 없는 사람(staffOnly)의 패널은 그리지 않는다. 패널마다 오류 경계가 있어 한 패널이 깨져도
 *  화면 전체가 사라지지 않고 그 자리에 짧은 안내만 보인다(과제 폴더 패널과 같은 방식). 패널이 없으면 아무것도 그리지 않는다. */
import * as React from "react";
import { SkeletonBlock } from "@/components/ui/skeleton";
import type { PanelSlot, PanelSlotProps } from "./feature";
import { ErrorBoundary } from "./ErrorBoundary";
import { useQuery } from "@tanstack/react-query";
import { getHealth } from "@/api/endpoints";
import { keys } from "@/api/hooks";
import { useLoggedIn, useSessionRole } from "@/auth/useSession";
import { panelsFor, type RegisteredPanel, type Role } from "./registry";
import { useRegistry } from "./useFeatures";

const card = "rounded-xl border bg-card p-4 shadow-card sm:p-5";

/** 이 자리에 그릴 패널 — 순서대로. 서버 기능 스위치는 화면 틀이 이미 읽은 `/healthz` 캐시만 본다(이 부품은 새 호출을
 *  더하지 않는다 — 캐시가 비었으면 전부 켜진 것으로 그리고, 틀이 받아 오면 그때 스위치를 따른다). */
function useFeaturePanels(slot: PanelSlot): RegisteredPanel[] {
  const registry = useRegistry();
  const loggedIn = useLoggedIn();
  const sessionRole = useSessionRole();
  const role: Role = loggedIn ? sessionRole : null;
  const features = useQuery({ queryKey: keys.health, queryFn: getHealth, enabled: false, select: (h) => h.features ?? null }).data;
  return React.useMemo(() => panelsFor(registry, slot, { role, features }), [registry, slot, role, features]);
}

export function PanelFailed() {
  return <p className="text-sm text-muted-foreground">이 부분을 불러오지 못했습니다. 화면을 새로 고쳐도 같으면 관리자에게 알려 주십시오.</p>;
}

/** 화면의 `<form>` 안에 놓인 자리(⑥ 최종 마무리)에서 — 패널 안의 Enter 와 제출 단추가 바깥 양식을 내지 않게 한다.
 *  체크박스·라디오의 Enter 도 양식을 낸다 — 함께 막는다(켜고 끄기는 Space 라 그대로 된다).
 *  (패널의 단추 동작은 그대로 돈다 — 양식 제출만 막는다. 여러 줄 칸의 Enter 는 줄바꿈이라 그대로 둔다.) */
function keepEnterInside(e: React.KeyboardEvent<HTMLElement>) {
  const el = e.target;
  if (e.key !== "Enter") return;
  if (el instanceof HTMLSelectElement) e.preventDefault();
  if (el instanceof HTMLInputElement && !["button", "submit", "reset", "file"].includes(el.type)) e.preventDefault();
}
function keepSubmitInside(e: React.MouseEvent<HTMLElement>) {
  const el = e.target instanceof Element ? e.target.closest("button, input") : null;
  if ((el instanceof HTMLButtonElement || el instanceof HTMLInputElement) && el.type === "submit") e.preventDefault();
}

export function FeaturePanels<S extends PanelSlot>({ slot, props, resetKey, inForm = false }: { slot: S; props: PanelSlotProps[S]; resetKey?: string; inForm?: boolean }) {
  const panels = useFeaturePanels(slot);
  if (panels.length === 0) return null;
  const guard = inForm ? { onKeyDown: keepEnterInside, onClick: keepSubmitInside } : {};
  return (
    <>
      {panels.map((p) => (
        <section key={`${p.featureId}:${p.id}`} data-panel={p.id} data-panel-slot={slot} className={card} {...guard}>
          <ErrorBoundary resetKey={resetKey} fallback={<PanelFailed />}>
            <React.Suspense fallback={<SkeletonBlock lines={3} />}>
              <p.Component {...props} />
            </React.Suspense>
          </ErrorBoundary>
        </section>
      ))}
    </>
  );
}
