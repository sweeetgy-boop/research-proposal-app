import type { HealthOut } from "@/api/types";

/** 화면에 보이는 외부 AI 모델 이름 (ADR 0084) — 서버 설정(llm.yaml 의 모델 이름표 label)을 /healthz `llm.models` 로 받아 쓴다.
 *  화면 문구는 "AI" 로만 쓰고 실제 모델 이름은 여기서 읽어 한 곳(화면 하단)에 보인다 — 모델이 또 바뀌어도 화면 코드를 고치지 않는다.
 *  main = 초안 작성·검토, fast = 검색어·문제 정의 카드·유사과제 판정 같은 짧은 작업. 값이 없으면(옛 서버·설정에 이름표 없음) 표시하지 않는다. */
export interface AiModels {
  main: string | null;
  fast: string | null;
}

const clean = (v: unknown): string | null => (typeof v === "string" && v.trim() ? v.trim().slice(0, 60) : null);

export function aiModelsOf(health: HealthOut | null | undefined): AiModels {
  const models = health?.llm?.models;
  return { main: clean(models?.main), fast: clean(models?.fast) };
}

/** 화면 하단 한 줄 — "AI 모델 Gemini 4 Carbon · 짧은 작업 Gemini 4 Neon". 두 칸이 같으면 한 번만. 이름이 없으면 null */
export function aiModelsLine(models: AiModels): string | null {
  if (!models.main && !models.fast) return null;
  if (!models.fast || models.fast === models.main) return `AI 모델 ${models.main}`;
  if (!models.main) return `AI 모델 ${models.fast}`;
  return `AI 모델 ${models.main} · 짧은 작업 ${models.fast}`;
}
