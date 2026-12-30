/** [편집 화면에서 고치기] — 그 자리에서 여는 단추. 주인에게만, 쓰는 중이 아닐 때만 보인다. */
import { EditorLink } from "@/features/editor/EditorLink";
import type { ReportView } from "./api";

export function EditHere({ view, at, name, locked, children = "편집 화면에서 고치기" }: { view: ReportView; at: string; /** 어느 자리인지 */ name: string; locked?: boolean; children?: string }) {
  if (!view.editable || locked) return null;
  return (
    <EditorLink docRef={view.doc_id} at={at} label={`${children} — ${name}`}>
      {children}
    </EditorLink>
  );
}
