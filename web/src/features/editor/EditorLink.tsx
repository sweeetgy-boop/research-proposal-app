/** [문서 모양으로 고치기] — 편집 화면으로 가는 단추. 이 파일은 편집기 라이브러리를 부르지 않는다(다른 화면이 쓴다). */
import { Link, useLocation } from "react-router";
import { FilePenLine } from "lucide-react";
import { useServerFeatures } from "@/app/useFeatures";
import { buttonVariants } from "@/components/ui/button";

/** 서버가 `editor: true` 라고 답했을 때만 보인다 — 아직 받지 못했거나 옛 서버면 숨긴다(꺼진 기능의 단추가 잠깐
 *  보였다 사라지지 않게). */
export function EditorLink({ docRef }: { docRef: string }) {
  const features = useServerFeatures();
  const { pathname, search } = useLocation();
  if (features?.editor !== true) return null;
  return (
    <Link to={`/editor/${encodeURIComponent(docRef)}`} state={{ from: pathname + search }} className={buttonVariants({ variant: "outline", size: "sm" })} data-testid="editor-link">
      <FilePenLine aria-hidden="true" />
      문서 모양으로 고치기
    </Link>
  );
}
