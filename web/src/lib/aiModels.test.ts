import { aiModelsLine, aiModelsOf } from "./aiModels";

describe("AI 모델 이름 (서버 설정에서 읽는다)", () => {
  it("healthz 의 llm.models 에서 main·fast 를 읽고, 없거나 글이 아니면 null", () => {
    expect(aiModelsOf({ status: "ok", llm: { gemini: "ok", since: null, models: { main: " 가 ", fast: "나" } } })).toEqual({ main: "가", fast: "나" });
    expect(aiModelsOf({ status: "ok", llm: { gemini: "ok", since: null } })).toEqual({ main: null, fast: null });
    expect(aiModelsOf({ status: "ok", llm: { gemini: "ok", since: null, models: { main: 3 as unknown as string } } })).toEqual({ main: null, fast: null });
    expect(aiModelsOf(undefined)).toEqual({ main: null, fast: null });
  });

  it("한 줄 문구 — 두 칸이 같으면 한 번만, 이름이 없으면 null", () => {
    expect(aiModelsLine({ main: "가", fast: "나" })).toBe("AI 모델 가 · 짧은 작업 나");
    expect(aiModelsLine({ main: "가", fast: "가" })).toBe("AI 모델 가");
    expect(aiModelsLine({ main: "가", fast: null })).toBe("AI 모델 가");
    expect(aiModelsLine({ main: null, fast: "나" })).toBe("AI 모델 나");
    expect(aiModelsLine({ main: null, fast: null })).toBeNull();
  });
});
