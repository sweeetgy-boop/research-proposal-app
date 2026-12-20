/** 화면 패널 자리(ADR 0097) — 가짜 기능을 넣어 "자리에 맞는 패널만 순서대로", 자리의 값 전달, 한 패널의 오류는 그 자리에
 *  갇힌다(오류 경계), 서버가 끈 기능·사번 전용 패널은 안 보인다, 이 부품은 새 호출을 하지 않는다. */
import { screen } from "@testing-library/react";
import { keys } from "@/api/hooks";
import { clearSession, setSession } from "@/auth/session";
import { mockFetch, renderWithProviders } from "@/test/utils";
import type { FeatureManifest, PanelSlotProps } from "./feature";
import { FeaturePanels } from "./FeaturePanels";
import { RegistryProvider } from "./RegistryProvider";
import { buildRegistry } from "./registry";

const PlanA = ({ planDocId }: PanelSlotProps["plan"]) => <p>계획 패널 A {planDocId}</p>;
const PlanB = () => <p>계획 패널 B</p>;
const Pre = ({ idea }: PanelSlotProps["precheck"]) => <p>② 패널 {String(idea.goal)}</p>;
const Broken = () => {
  throw new Error("그리다 실패 — 사용자 글이 섞일 수 있음");
};

const FEATURES: FeatureManifest[] = [
  {
    id: "alpha",
    panels: [
      { slot: "plan", id: "a", element: PlanA, order: 20 },
      { slot: "precheck", id: "a", element: Pre },
    ],
  },
  { id: "beta", panels: [{ slot: "plan", id: "b", element: PlanB, order: 10 }] },
  { id: "gamma", panels: [{ slot: "plan", id: "g", element: Broken, order: 30 }] },
  { id: "delta", panels: [{ slot: "plan", id: "d", element: () => <p>사번 전용 패널</p>, staffOnly: true, order: 40 }] },
];
const PLAN = { planDocId: "d-plan", planVersion: 3, projectId: null, dirty: false };

function show(slot: "plan" | "precheck", { health, manifests = FEATURES }: { health?: object; manifests?: FeatureManifest[] } = {}) {
  const fetched = mockFetch({});
  const view = renderWithProviders(
    <RegistryProvider registry={buildRegistry(manifests, { strict: true })}>
      {slot === "plan" ? <FeaturePanels slot="plan" props={PLAN} /> : <FeaturePanels slot="precheck" props={{ idea: { goal: "조기 감지" } }} />}
    </RegistryProvider>,
  );
  if (health) view.qc.setQueryData(keys.health, health);
  return { ...fetched, ...view };
}

afterEach(() => {
  vi.unstubAllGlobals();
  clearSession();
});

describe("화면 패널 자리", () => {
  it("자리에 맞는 패널만 순서대로, 자리의 값을 넘기고, 한 패널의 오류는 그 자리에 갇힌다", async () => {
    vi.spyOn(console, "error").mockImplementation(() => undefined);
    const { container, calls } = show("plan");
    expect(await screen.findByText("계획 패널 A d-plan")).toBeInTheDocument();
    const order = [...container.querySelectorAll("[data-panel]")].map((el) => el.getAttribute("data-panel"));
    expect(order).toEqual(["b", "a", "g"]); // 사번 전용(d)은 로그인 전에 안 보인다, ② 자리 패널도 없다
    expect(screen.getByText("계획 패널 B")).toBeInTheDocument();
    expect(screen.getByText(/이 부분을 불러오지 못했습니다/)).toBeInTheDocument();
    expect(container.textContent).not.toContain("사용자 글이 섞일 수 있음");
    expect(screen.queryByText("② 패널 조기 감지")).toBeNull();
    expect(calls).toEqual([]); // 새 호출(/healthz 등)을 하지 않는다
  });

  it("② 자리는 지금 입력을 받는다", async () => {
    show("precheck");
    expect(await screen.findByText("② 패널 조기 감지")).toBeInTheDocument();
  });

  it("서버가 끈 기능의 패널은 안 보이고, 사번 전용은 사번 계정에게만", async () => {
    setSession("csrf", "staff", "사번 계정");
    show("plan", { health: { status: "ok", features: { alpha: false } } });
    expect(await screen.findByText("사번 전용 패널")).toBeInTheDocument();
    expect(screen.queryByText(/계획 패널 A/)).toBeNull();
    expect(screen.getByText("계획 패널 B")).toBeInTheDocument();
  });

  it("패널이 없으면 아무것도 그리지 않는다", () => {
    const { container } = show("precheck", { manifests: [] });
    expect(container.querySelector("[data-panel]")).toBeNull();
  });

  it("같은 자리에 같은 패널 이름이 두 번이면 등록 오류", () => {
    const twice: FeatureManifest[] = [
      { id: "x", panels: [{ slot: "plan", id: "p", element: PlanB }] },
      { id: "y", panels: [{ slot: "plan", id: "p", element: PlanB }] },
    ];
    expect(() => buildRegistry(twice, { strict: true })).toThrow(/화면 패널 "plan\/p"/);
    // 자리가 다르면 같은 이름이어도 된다
    expect(buildRegistry([{ id: "x", panels: [{ slot: "plan", id: "p", element: PlanB }, { slot: "precheck", id: "p", element: Pre }] }], { strict: true }).panels).toHaveLength(2);
  });
});
