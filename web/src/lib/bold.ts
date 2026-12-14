/** 본문 강조(굵은 글씨, ADR 0074) — 서버가 준 구절(`bold`)로 문장을 (조각, 굵게 여부)로 나눈다.
 * 구절마다 첫 번째 나온 자리, 겹치면 앞의 것만. 이어 붙이면 원래 글과 같다.
 * 규칙(문단당 2곳·한 구절·제외 항목)은 서버가 이미 걸었다 — 여기서는 나누기만 한다.
 * 백엔드 `domain/rules/emphasis.segments` 와 같은 동작. */
export interface BoldSegment {
  text: string;
  bold: boolean;
}

export function boldSegments(text: string, phrases: readonly string[] | null | undefined): BoldSegment[] {
  const spans: [number, number][] = [];
  for (const phrase of phrases ?? []) {
    if (!phrase) continue;
    const start = text.indexOf(phrase);
    if (start < 0) continue;
    const end = start + phrase.length;
    if (spans.some(([a, b]) => start < b && a < end)) continue;
    spans.push([start, end]);
  }
  spans.sort((x, y) => x[0] - y[0]);
  const out: BoldSegment[] = [];
  let pos = 0;
  for (const [start, end] of spans) {
    if (start > pos) out.push({ text: text.slice(pos, start), bold: false });
    out.push({ text: text.slice(start, end), bold: true });
    pos = end;
  }
  if (pos < text.length || out.length === 0) out.push({ text: text.slice(pos), bold: false });
  return out;
}
