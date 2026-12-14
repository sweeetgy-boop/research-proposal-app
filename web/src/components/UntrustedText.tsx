import { cn } from "@/lib/utils";
import { boldSegments } from "@/lib/bold";

/** 비신뢰 텍스트(수집 문서·LLM 출력)는 항상 텍스트 노드로만 그린다. HTML 해석 없음.
 * bold(서버가 준 강조 구절)가 있으면 그 구절만 <strong> 텍스트 노드로 감싼다 (ADR 0074). */
export function UntrustedText({
  text,
  as: Tag = "span",
  className,
  onClick,
  bold,
}: {
  text: string | null | undefined;
  as?: "span" | "p" | "div" | "li" | "td" | "h3";
  className?: string;
  /** 보조 클릭(같은 동작의 진짜 버튼이 옆에 있어야 한다 — 키보드 사용자는 그 버튼으로) */
  onClick?: () => void;
  /** 굵게 보일 구절 — 초안 본문 문장에만 쓴다 */
  bold?: readonly string[] | null;
}) {
  const value = text ?? "";
  return (
    <Tag className={cn("whitespace-pre-wrap", className)} onClick={onClick}>
      {bold && bold.length > 0
        ? boldSegments(value, bold).map((seg, i) =>
            seg.bold ? (
              <strong key={i} className="font-bold">
                {seg.text}
              </strong>
            ) : (
              seg.text
            ),
          )
        : value}
    </Tag>
  );
}
