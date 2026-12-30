/** [문서 모양으로 고치기] — 편집 화면으로 가는 단추. 이 파일은 편집기 라이브러리를 부르지 않는다(다른 화면이 쓴다). */
import type * as React from "react";
import { Link, useLocation } from "react-router";
import { FilePenLine } from "lucide-react";
import { useServerFeatures } from "@/app/useFeatures";
import { buttonVariants } from "@/components/ui/button";
import { editorPath } from "./places";

interface Props {
  docRef: string;
  /** 이 자리에서 연다 — 칸 key 나 문서 안 요소의 번호(`?at=`) */
  at?: string;
  /** 단추의 글. 여러 개를 한 화면에 두면 `label` 로 어느 자리인지 말한다 */
  children?: React.ReactNode;
  label?: string;
}

/** 서버가 `editor: true` 라고 답했을 때만 보인다 — 아직 받지 못했거나 옛 서버면 숨긴다(꺼진 기능의 단추가 잠깐
 *  보였다 사라지지 않게). */
export function EditorLink({ docRef, at, children = "문서 모양으로 고치기", label }: Props) {
  const features = useServerFeatures();
  const { pathname, search } = useLocation();
  if (features?.editor !== true) return null;
  return (
    <Link to={editorPath(docRef, at)} state={{ from: pathname + search }} className={buttonVariants({ variant: "outline", size: "sm" })} data-testid="editor-link" aria-label={label}>
      <FilePenLine aria-hidden="true" />
      {children}
    </Link>
  );
}
