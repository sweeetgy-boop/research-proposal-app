/** 서버가 준 낱말 단위 차이를 그린다. 빠진 말은 취소선, 들어온 말은 밑줄 — 색만으로 구별하지 않고, 화면 읽기 프로그램에는 말로 알린다. */
import type { DiffPart } from "./rewriteApi";

export function DiffText({ parts }: { parts: DiffPart[] }) {
  return (
    <p className="whitespace-pre-wrap break-words text-sm leading-relaxed">
      {parts.map((p, i) => {
        if (p.op === "same") return <span key={i}>{p.text}</span>;
        if (p.op === "del")
          return (
            <del key={i} className="rounded-sm bg-destructive/10 text-destructive line-through">
              <span className="sr-only"> 빠진 말: </span>
              {p.text}
              <span className="sr-only"> 끝. </span>
            </del>
          );
        return (
          <ins key={i} className="rounded-sm bg-primary/10 font-medium underline underline-offset-2">
            <span className="sr-only"> 넣은 말: </span>
            {p.text}
            <span className="sr-only"> 끝. </span>
          </ins>
        );
      })}
    </p>
  );
}
