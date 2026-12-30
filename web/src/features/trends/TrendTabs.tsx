/** 연구동향보고서의 두 갈래 — 주제별 보고서와 주간·월간 정기 보고서(ADR 0147). 정기 보고서가 꺼져 있으면 탭도 없다. */
import { NavLink } from "react-router";
import { useServerFeatures } from "@/app/useFeatures";
import { cn } from "@/lib/utils";

const TABS = [
  { to: "/trends", label: "주제별" },
  { to: "/trends/periodicals", label: "주간·월간" },
];

export function TrendTabs() {
  // 서버가 켰다고 말했을 때만 — 답을 받기 전에 꺼진 기능의 탭이 잠깐 보이지 않게
  if (useServerFeatures()?.periodicals !== true) return null;
  return (
    <nav aria-label="연구동향보고서의 종류" className="flex gap-5 border-b">
      {TABS.map((t) => (
        <NavLink
          key={t.to}
          to={t.to}
          end
          className={({ isActive }) =>
            cn("-mb-px border-b-2 border-transparent px-1 py-2.5 text-sm font-semibold text-muted-foreground hover:text-foreground", isActive && "border-primary text-primary")
          }
        >
          {t.label}
        </NavLink>
      ))}
    </nav>
  );
}
