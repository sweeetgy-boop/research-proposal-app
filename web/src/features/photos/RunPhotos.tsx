/** ④ 직접 수정의 사진 묶음 (계약 6·9.1절) — 항목 본문의 제자리에 묶음 미리보기 + [사진 고치기]·[위로]·[아래로]·[삭제],
 *  항목마다 [사진 묶음 추가]. 사진을 바꾸는 요청 하나가 새 버전 하나다(같은 내용이면 새 버전 없음).
 *  - 추가: 편집기에서 묶음을 만든 뒤 "본문에 '(사진 n)' 표시를 넣을까요?" [넣기]·[넣지 않기] → POST …/photos (insert_ref)
 *  - 삭제: 확인 뒤 DELETE — 본문 표시 정리·번호 다시 매김은 서버가 하고 응답이 반영된다
 *  - 저장하지 않은 글 편집이 있으면 버튼을 잠근다(서버도 409 photo_unsaved_edits) */
import * as React from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import {
  ArrowDown,
  ArrowUp,
  ImagePlus,
  Pencil,
  Quote,
  Trash2,
} from "lucide-react";
import { keys } from "@/api/hooks";
import type {
  PhotoChangeOut,
  PhotoGroup,
  PhotoGroupOut,
} from "@/api/types-photos";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Label } from "@/components/ui/label";
import { Select } from "@/components/ui/select";
import { useToast } from "@/components/ui/toast";
import { sectionTitle } from "@/lib/sections";
import {
  addRunPhotoGroup,
  deleteRunPhotoGroup,
  putRunPhotoGroup,
  runPhotoRef,
  stagedImageUrl,
  usePhotoConfig,
} from "./api";
import {
  DEFAULT_SECTION,
  emptyGroup,
  numbering,
  photoErrorMessage,
  stepAfter,
  toGroupIn,
  totalPhotos,
} from "./model";
import { PhotoGroupEditor, editorLimits } from "./PhotoGroupEditor";
import { PhotoGroupView, viewFromServer } from "./PhotoGroupView";

export const PHOTO_LOCKED_EDITING = "사진은 편집을 저장한 뒤 바꿀 수 있습니다.";
export const PHOTO_UNREFERENCED = "본문이 이 사진을 가리키지 않습니다.";

interface SectionLike {
  key: string;
  sentences: { sentence_id?: string; text: string }[];
}

/** 항목 안 자리 — after 를 그 항목의 문단 수로 자른 값 (null = 끝) */
export function slotOf(after: number | null, sentences: number): number {
  return after === null ? sentences : Math.min(after, sentences);
}

/** 그 항목의 position(0 = 맨 앞 … n = 끝) 자리에 놓인 묶음 (문서 순서) */
export function groupsAt(
  groups: PhotoGroupOut[],
  sectionKey: string,
  position: number,
  sentences: number,
): PhotoGroupOut[] {
  return groups.filter(
    (g) =>
      (g.section || DEFAULT_SECTION) === sectionKey &&
      slotOf(g.after, sentences) === position,
  );
}

export function fromServer(g: PhotoGroupOut): PhotoGroup {
  return {
    id: g.id,
    kind: g.kind,
    caption: g.caption,
    section: g.section,
    after: g.after,
    photos: g.photos.map((p) => ({
      id: p.id,
      label: p.label,
      note: p.note,
      focus_x: p.focus_x,
      focus_y: p.focus_y,
      width: p.width,
      height: p.height,
    })),
  };
}

type EditorState = {
  mode: "add" | "edit";
  group: PhotoGroup;
  error: string | null;
};
type AskRef = {
  group: PhotoGroup;
  number: number;
  sentences: { id: string; text: string }[];
  sentenceId: string;
};

export function useRunPhotos({
  runId,
  version,
  groups,
  sections,
  editable,
  dirty,
  onApplied,
}: {
  runId: string;
  version: number;
  groups: PhotoGroupOut[];
  sections: SectionLike[];
  /** 편집할 수 있는 상태인가 (검토 중·마무리 뒤·옛 방식이면 false) */
  editable: boolean;
  /** 저장하지 않은 글 편집(화면·서버 임시 저장)이 있는가 */
  dirty: boolean;
  onApplied?: (out: PhotoChangeOut) => void;
}) {
  const qc = useQueryClient();
  const { toast } = useToast();
  const config = usePhotoConfig();
  const enabled = config.data?.enabled ?? groups.length > 0;
  const locked = !editable || dirty;
  const [editor, setEditor] = React.useState<EditorState | null>(null);
  const [askRef, setAskRef] = React.useState<AskRef | null>(null);
  const [askDelete, setAskDelete] = React.useState<PhotoGroupOut | null>(null);
  const [error, setError] = React.useState<string | null>(null);
  const urls = React.useMemo(
    () =>
      new Map(
        groups.flatMap((g) => g.photos.map((p) => [p.id, p.url] as const)),
      ),
    [groups],
  );
  const imageUrl = React.useCallback(
    (id: string) => urls.get(id) ?? stagedImageUrl(id),
    [urls],
  );
  const limits = editorLimits(config.data);
  const sectionOf = (key: string | null) =>
    sections.find((s) => s.key === (key || DEFAULT_SECTION));

  const done = (out: PhotoChangeOut, what: string) => {
    toast(
      out.created
        ? `v${out.version} 으로 저장했습니다 (${what})`
        : "바뀐 내용이 없어 새 버전을 만들지 않았습니다.",
      out.created ? "success" : "info",
    );
    void qc.invalidateQueries({ queryKey: keys.run(runId) });
    onApplied?.(out);
  };
  const fail = (e: unknown) => {
    const msg = photoErrorMessage(e);
    setError(msg);
    toast(msg, "error");
  };

  const add = useMutation({
    mutationFn: (v: {
      group: PhotoGroup;
      insert: boolean;
      sentenceId: string | null;
    }) =>
      addRunPhotoGroup(runId, {
        base_version: version,
        group: toGroupIn(v.group),
        insert_ref: v.insert,
        ref_sentence_id: v.insert ? v.sentenceId : null,
      }),
    onSuccess: (out) => {
      setAskRef(null);
      setEditor(null);
      setError(null);
      done(
        out,
        out.ref?.inserted
          ? `사진 추가 · 본문에 (사진 ${out.ref.number}) 표시`
          : "사진 추가",
      );
    },
    onError: fail,
  });
  const put = useMutation({
    mutationFn: (g: PhotoGroup) =>
      putRunPhotoGroup(runId, g.id, {
        base_version: version,
        group: toGroupIn(g),
      }),
    onSuccess: (out) => {
      setEditor(null);
      setError(null);
      done(out, "사진 변경");
    },
    onError: fail,
  });
  const del = useMutation({
    mutationFn: (g: PhotoGroupOut) => deleteRunPhotoGroup(runId, g.id, version),
    onSuccess: (out) => {
      setAskDelete(null);
      setError(null);
      done(out, "사진 삭제");
    },
    onError: fail,
  });
  const ref = useMutation({
    mutationFn: (g: PhotoGroupOut) =>
      runPhotoRef(runId, g.id, { base_version: version, action: "insert" }),
    onSuccess: (out) => {
      setError(null);
      if (out.ref && !out.ref.inserted)
        toast(
          "표시를 붙일 문장을 찾지 못했습니다 — 본문에 직접 (사진 n) 을 적어 주십시오.",
          "info",
        );
      done(out, "본문에 사진 표시");
    },
    onError: fail,
  });
  const busy = add.isPending || put.isPending || del.isPending || ref.isPending;

  const others = (id: string) => groups.filter((g) => g.id !== id);
  const openAdd = (sectionKey: string) => {
    setError(null);
    setEditor({ mode: "add", group: emptyGroup(sectionKey), error: null });
  };
  const openEdit = (g: PhotoGroupOut) => {
    setError(null);
    setEditor({ mode: "edit", group: fromServer(g), error: null });
  };
  const move = (g: PhotoGroupOut, dir: -1 | 1) => {
    const n = sectionOf(g.section)?.sentences.length ?? 0;
    put.mutate({ ...fromServer(g), after: stepAfter(g.after, n, dir) });
  };

  /** [적용] — 추가면 "본문에 표시를 넣을까요?" 를 먼저 묻는다 */
  const apply = () => {
    if (!editor) return;
    const g = editor.group;
    if (g.photos.length === 0)
      return setEditor({ ...editor, error: "사진을 한 장 이상 올려 주세요." });
    const placed = [
      ...groups
        .filter((x) => x.id !== g.id)
        .map((x) => ({ id: x.id, section: x.section, after: x.after })),
      { id: g.id, section: g.section || DEFAULT_SECTION, after: g.after },
    ];
    const number = numbering(placed)[g.id] ?? groups.length + 1;
    if (!g.caption.trim())
      return setEditor({
        ...editor,
        error: `사진 설명을 적어 주세요 (사진 ${number}).`,
      });
    if (editor.mode === "edit") return put.mutate(g);
    const sec = sectionOf(g.section);
    const sentences = (sec?.sentences ?? [])
      .filter((s) => s.sentence_id)
      .map((s) => ({ id: s.sentence_id!, text: s.text }));
    const position = slotOf(g.after, sentences.length);
    const before = sentences[Math.max(0, position - 1)];
    setAskRef({ group: g, number, sentences, sentenceId: before?.id ?? "" });
  };

  const lockNote = locked && editable ? PHOTO_LOCKED_EDITING : null;

  /** 항목의 position 자리 — 그 자리에 놓인 묶음들 (없으면 null) */
  const block = (sec: SectionLike, position: number): React.ReactNode => {
    const here = groupsAt(groups, sec.key, position, sec.sentences.length);
    if (here.length === 0) return null;
    const n = sec.sentences.length;
    return (
      <div
        className="space-y-2"
        data-testid="run-photo-slot"
        data-section={sec.key}
        data-position={position}
      >
        {here.map((g) => (
          <div
            key={g.id}
            className="rounded-lg border border-dashed bg-card/60 p-2"
            data-testid="run-photo-group"
            data-group={g.id}
          >
            <PhotoGroupView view={viewFromServer(g)} />
            {!g.referenced && (
              <Alert
                variant="warning"
                className="mb-2 py-2"
                data-testid="photo-unreferenced"
              >
                <Quote aria-hidden="true" />
                <AlertDescription className="flex flex-1 flex-wrap items-center gap-2">
                  <span>{PHOTO_UNREFERENCED}</span>
                  {enabled && (
                    <Button
                      type="button"
                      size="sm"
                      variant="outline"
                      className="min-h-11"
                      disabled={locked || busy}
                      onClick={() => ref.mutate(g)}
                    >
                      본문에 표시 넣기
                    </Button>
                  )}
                </AlertDescription>
              </Alert>
            )}
            {enabled && (
              <div
                className="flex flex-wrap gap-1.5"
                role="group"
                aria-label={`사진 ${g.number} 도구`}
              >
                <Button
                  type="button"
                  variant="outline"
                  className="min-h-11"
                  disabled={locked || busy}
                  onClick={() => openEdit(g)}
                >
                  <Pencil aria-hidden="true" />
                  사진 고치기
                </Button>
                <Button
                  type="button"
                  variant="outline"
                  className="min-h-11"
                  disabled={locked || busy || slotOf(g.after, n) === 0}
                  onClick={() => move(g, -1)}
                  aria-label={`사진 ${g.number} 위로 (한 문단 앞)`}
                >
                  <ArrowUp aria-hidden="true" />
                  위로
                </Button>
                <Button
                  type="button"
                  variant="outline"
                  className="min-h-11"
                  disabled={locked || busy || g.after === null}
                  onClick={() => move(g, 1)}
                  aria-label={`사진 ${g.number} 아래로 (한 문단 뒤)`}
                >
                  <ArrowDown aria-hidden="true" />
                  아래로
                </Button>
                <Button
                  type="button"
                  variant="outline"
                  className="min-h-11"
                  disabled={locked || busy}
                  onClick={() => setAskDelete(g)}
                  aria-label={`사진 ${g.number} 삭제`}
                >
                  <Trash2 aria-hidden="true" />
                  삭제
                </Button>
              </div>
            )}
            {lockNote && (
              <p className="mt-1 text-xs text-muted-foreground">{lockNote}</p>
            )}
          </div>
        ))}
      </div>
    );
  };

  const allowed = new Set(limits.sections.map((s) => s.key));
  const addButton = (sectionKey: string): React.ReactNode =>
    enabled && allowed.has(sectionKey) ? (
      <Button
        type="button"
        variant="outline"
        size="sm"
        className="min-h-11"
        disabled={locked || busy || totalPhotos(groups) >= limits.maxTotal}
        onClick={() => openAdd(sectionKey)}
        aria-label={`${sectionTitle(sectionKey)} 사진 묶음 추가`}
        title={lockNote ?? undefined}
      >
        <ImagePlus aria-hidden="true" />
        사진 묶음 추가
      </Button>
    ) : null;

  const editing = editor?.group;
  const editingNumber = editing
    ? (groups.find((g) => g.id === editing.id)?.number ?? null)
    : null;
  const dialogs = (
    <>
      <Dialog
        open={editor !== null}
        onClose={() => setEditor(null)}
        title={
          editor?.mode === "add"
            ? "사진 묶음 추가"
            : `사진 ${editingNumber ?? ""} 고치기`
        }
        description="고친 내용은 [적용] 을 눌러야 새 버전으로 저장됩니다."
        className="w-[min(96vw,48rem)] max-sm:h-dvh max-sm:w-screen max-sm:max-w-none max-sm:max-h-none max-sm:rounded-none"
        footer={
          <>
            <Button
              type="button"
              variant="outline"
              className="min-h-11"
              onClick={() => setEditor(null)}
            >
              취소
            </Button>
            <Button
              type="button"
              className="min-h-11"
              onClick={apply}
              disabled={busy}
            >
              {busy ? "저장 중…" : "적용"}
            </Button>
          </>
        }
      >
        {editing && (
          <div className="space-y-3">
            {(editor?.error || error) && (
              <p role="alert" className="text-sm text-destructive">
                {editor?.error || error}
              </p>
            )}
            <PhotoGroupEditor
              group={editing}
              number={editingNumber}
              others={others(editing.id)}
              limits={limits}
              onChange={(fn) =>
                setEditor((s) =>
                  s ? { ...s, group: fn(s.group), error: null } : s,
                )
              }
              imageUrl={imageUrl}
              position="run"
            />
          </div>
        )}
      </Dialog>

      <Dialog
        open={askRef !== null}
        onClose={() => setAskRef(null)}
        title={
          askRef
            ? `본문에 '(사진 ${askRef.number})' 표시를 넣을까요?`
            : "본문 표시"
        }
        description="표시는 문장 끝 마침표 앞에 붙습니다. 나중에 넣거나 뺄 수도 있습니다."
        footer={
          <>
            <Button
              type="button"
              variant="outline"
              className="min-h-11"
              disabled={add.isPending}
              onClick={() =>
                askRef &&
                add.mutate({
                  group: askRef.group,
                  insert: false,
                  sentenceId: null,
                })
              }
            >
              넣지 않기
            </Button>
            <Button
              type="button"
              className="min-h-11"
              disabled={add.isPending}
              onClick={() =>
                askRef &&
                add.mutate({
                  group: askRef.group,
                  insert: true,
                  sentenceId: askRef.sentenceId || null,
                })
              }
            >
              {add.isPending ? "저장 중…" : "넣기"}
            </Button>
          </>
        }
      >
        {askRef && askRef.sentences.length > 0 ? (
          <div className="space-y-1.5">
            <Label htmlFor="photo-ref-sentence">표시를 붙일 문장</Label>
            <Select
              id="photo-ref-sentence"
              className="min-h-11"
              value={askRef.sentenceId}
              onChange={(e) =>
                setAskRef({ ...askRef, sentenceId: e.target.value })
              }
            >
              {askRef.sentences.map((s, i) => (
                <option key={s.id} value={s.id}>
                  {i + 1}.{" "}
                  {s.text.length > 60 ? `${s.text.slice(0, 60)}…` : s.text}
                </option>
              ))}
            </Select>
            <p className="text-xs text-muted-foreground">
              기본은 묶음 바로 앞 문장입니다.
            </p>
          </div>
        ) : (
          <p className="text-sm text-muted-foreground">
            이 항목에 아직 문장이 없습니다 — [넣기] 를 고르면 앱이 붙일 문장을
            찾습니다.
          </p>
        )}
        {error && (
          <p role="alert" className="mt-2 text-sm text-destructive">
            {error}
          </p>
        )}
      </Dialog>

      <Dialog
        open={askDelete !== null}
        onClose={() => setAskDelete(null)}
        title={askDelete ? `사진 ${askDelete.number} 삭제` : "사진 삭제"}
        footer={
          <>
            <Button
              type="button"
              variant="outline"
              className="min-h-11"
              onClick={() => setAskDelete(null)}
            >
              취소
            </Button>
            <Button
              type="button"
              variant="destructive"
              className="min-h-11"
              disabled={del.isPending}
              onClick={() => askDelete && del.mutate(askDelete)}
            >
              {del.isPending ? "지우는 중…" : "삭제"}
            </Button>
          </>
        }
      >
        {askDelete && (
          <p className="text-sm">
            사진 {askDelete.number} 를 지우면 본문의 '(사진 {askDelete.number})'
            표시도 함께 지워지고 뒤 번호가 당겨집니다.
          </p>
        )}
      </Dialog>
    </>
  );

  return { block, addButton, dialogs, locked, lockNote, enabled };
}
