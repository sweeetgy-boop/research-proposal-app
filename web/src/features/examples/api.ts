/** 예시 과제 API (ADR 0130) — `GET /v1/examples…`. 읽기만 있다. 서버가 준 모양을 그대로 그린다. */
import { useQuery } from "@tanstack/react-query";
import { request } from "@/api/client";

const BASE = "/v1/examples";

export interface ExampleTable {
  columns: string[];
  rows: string[][];
  /** 첫 열이 줄 이름 */
  row_titles: boolean;
}
export interface ExampleSection {
  group: string;
  title: string;
  kind: "text" | "paragraphs" | "table" | "choice" | "blank";
  text: string;
  lines: string[];
  table: ExampleTable | null;
  options: { label: string; checked: boolean }[];
  /** 빈칸(표는 비워 둔 열)의 안내 문구 */
  note: string;
}
export interface ExampleDoc {
  kind: string;
  label: string;
  title: string;
  form: string;
  sections: ExampleSection[];
}
export interface Example {
  id: string;
  mark: string;
  notice: string;
  title: string;
  summary: string;
  documents: ExampleDoc[];
}
export interface ExampleRow {
  id: string;
  mark: string;
  title: string;
  summary: string;
  documents: { kind: string; label: string }[];
}

/** 앱이 떠 있는 동안 바뀌지 않는 자료 */
const FIXED = { staleTime: Infinity } as const;

export function useExamples() {
  return useQuery({ queryKey: ["examples"], queryFn: () => request<{ examples: ExampleRow[] }>(BASE), ...FIXED });
}

export function useExample(id: string | undefined) {
  return useQuery({
    queryKey: ["examples", id],
    queryFn: () => request<Example>(`${BASE}/${encodeURIComponent(id ?? "")}`),
    enabled: id !== undefined,
    ...FIXED,
  });
}
