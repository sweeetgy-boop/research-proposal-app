/** 공유와 의견 API (ADR 0103) — `/v1/shares…`. 사번 계정·관리자만(공용 계정은 서버가 403), 관리자는 읽기만.
 *  받는 사람은 사번으로 지정하지만 사번은 보내기만 하고 화면·캐시에 남기지 않는다 — 서버도 응답에 돌려주지 않는다("직원 n"). */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { rawRequest, request } from "@/api/client";
import { filenameFromDisposition } from "@/api/endpoints-format";
import { keys } from "@/api/hooks";
import type { PhotoGroupKind } from "@/api/types-photos";
import type { CellKind, ColumnKind } from "@/features/photos/model";
import { useSessionEpoch } from "@/features/notifications/sessionTag";

const V = "/v1";
const enc = encodeURIComponent;

export type ShareLevel = "view" | "comment";
export type ShareRole = "owner" | "commenter" | "viewer" | "admin" | "none";

/** 공유 한 줄 — 받는 사람은 "직원 n"(+ 공유한 사람이 붙인 메모 이름). 사번·계정 키는 오지 않는다 */
export interface ShareRow {
  id: string;
  label: string;
  memo: string;
  level: ShareLevel;
  level_label: string;
  created_at: string;
  updated_at: string;
}

export interface DocShares {
  doc_id: string;
  shares: ShareRow[];
  limit: number;
  can_manage: boolean;
}

export interface ReceivedDoc {
  doc_id: string;
  title: string;
  kind: string;
  kind_label: string;
  level: ShareLevel;
  level_label: string;
  /** 늘 "직원" — 공유한 사람의 이름·사번은 오지 않는다 */
  shared_by: string;
  shared_at: string;
  updated_at: string;
  open_comments: number;
}

/** 본문 한 항목(읽기 전용) — 서식 항목 또는 기능이 정한 구획. 마지막은 늘 "문서 전체"(key `whole`) */
export interface ShareItem {
  key: string;
  title: string;
  text: string;
  group: string;
}

/** 제안서 본문의 사진 묶음 — 격자는 서버가 계산해 준다(초안·한글 파일과 같은 배치) */
export interface ProposalPhotos {
  number: number;
  kind: PhotoGroupKind;
  caption: string;
  /** 이 수만큼의 문장 뒤. null = 항목 끝 */
  after: number | null;
  aspect: number;
  block_share: number;
  columns: [ColumnKind, number][];
  cells: [CellKind, number | null][][];
  photos: { image: string; label: string }[];
}

/** 제안서(ADR 0128)의 본문 한 항목 — 문장·굵은 구절·고른 항목 이름·확인한 그림·사진만 온다 */
export interface ProposalItem extends Omit<ShareItem, "text"> {
  text?: undefined;
  sentences: { text: string; bold: string[] }[];
  choices: string[];
  figures: { caption: string; image: string }[];
  photos: ProposalPhotos[];
}

export type BodyItem = ShareItem | ProposalItem;

export interface SharedDocView {
  doc: { id: string; title: string; kind: string; kind_label: string; version?: number; updated_at: string; has_hwpx: boolean };
  role: ShareRole;
  role_label: string;
  level: ShareLevel | null;
  level_label: string;
  can: { comment: boolean; resolve: boolean; manage: boolean; edit_body: boolean };
  /** 문서 머리의 안내(변리사 검토용·홍보 단계·출원 전 주의 등) — 받은 사람이 보는 그대로 */
  notices?: string[];
  items: BodyItem[];
  comment_max_chars: number;
  memo_max_chars: number;
}

export interface ShareCommentRow {
  id: string;
  item_key: string;
  item_title: string;
  body: string;
  /** "나" · "문서 작성자" · "직원 n"(문서 주인에게는 메모 이름을 덧붙여) */
  author_label: string;
  mine: boolean;
  created_at: string;
  updated_at: string;
  resolved: boolean;
  resolved_at: string | null;
  /** 고치기 — 자기 의견만(해결 전). 남의 의견은 문서 주인도 고치지 못한다 */
  can_edit: boolean;
  /** 지우기 — 자기 의견(해결 전), 문서 주인은 남의 의견도(부적절한 글을 내린다) */
  can_delete: boolean;
  can_resolve: boolean;
}

export interface CommentList {
  doc_id: string;
  comments: ShareCommentRow[];
  open: number;
}

/** 과제 응답에 서버가 더한 칸(`project.shares`) — 공유나 의견이 있는 문서만 */
export type ProjectShareSummary = Record<string, { shares: number; open_comments: number }>;

export interface ShareCreateBody {
  doc_id: string;
  staff_no: string;
  level: ShareLevel;
  memo?: string;
}

export const createShare = (body: ShareCreateBody) =>
  request<{ share: ShareRow; created: boolean }>(`${V}/shares`, { method: "POST", body });
export const listDocShares = (docId: string) => request<DocShares>(`${V}/shares?doc_id=${enc(docId)}`);
export const patchShare = (id: string, body: { level?: ShareLevel; memo?: string }) =>
  request<{ share: ShareRow }>(`${V}/shares/${enc(id)}`, { method: "PATCH", body });
export const revokeShare = (id: string) => request<void>(`${V}/shares/${enc(id)}`, { method: "DELETE" });
export const listReceived = () => request<{ docs: ReceivedDoc[] }>(`${V}/shares/received`);
export const getSharedDoc = (docId: string) => request<SharedDocView>(`${V}/shares/docs/${enc(docId)}`);
export const listComments = (docId: string) => request<CommentList>(`${V}/shares/docs/${enc(docId)}/comments`);
export const addComment = (docId: string, body: { item_key: string; body: string }) =>
  request<{ comment: ShareCommentRow }>(`${V}/shares/docs/${enc(docId)}/comments`, { method: "POST", body });
export const editComment = (docId: string, id: string, body: string) =>
  request<{ comment: ShareCommentRow }>(`${V}/shares/docs/${enc(docId)}/comments/${enc(id)}`, { method: "PATCH", body: { body } });
export const deleteComment = (docId: string, id: string) =>
  request<void>(`${V}/shares/docs/${enc(docId)}/comments/${enc(id)}`, { method: "DELETE" });
export const setResolved = (docId: string, id: string, resolved: boolean) =>
  request<{ comment: ShareCommentRow }>(`${V}/shares/docs/${enc(docId)}/comments/${enc(id)}/${resolved ? "resolve" : "reopen"}`, {
    method: "POST",
  });

/** 지금 버전의 한글 파일 — 공용 경로(`GET /v1/docs/{id}/hwpx`, 공유받은 사람에게도 열린다) */
export async function downloadSharedHwpx(docId: string): Promise<{ blob: Blob; filename: string }> {
  const res = await rawRequest(`${V}/docs/${enc(docId)}/hwpx`);
  return { blob: await res.blob(), filename: filenameFromDisposition(res.headers.get("content-disposition"), "document.hwpx") };
}

export const SHARES_ROOT = "shares";
/** 캐시 키 끝의 꼬리표는 로그인마다 달라진다 — 같은 탭의 다음 사람에게 앞사람의 받은 문서가 보이지 않게 */
export const shareKeys = {
  received: (epoch: number) => [SHARES_ROOT, "received", epoch] as const,
  doc: (docId: string, epoch: number) => [SHARES_ROOT, "doc", docId, epoch] as const,
  comments: (docId: string, epoch: number) => [SHARES_ROOT, "comments", docId, epoch] as const,
  shares: (docId: string, epoch: number) => [SHARES_ROOT, "shares", docId, epoch] as const,
};

const FRESH = { staleTime: 0, refetchOnMount: "always", retry: false } as const;

export function useReceived() {
  const epoch = useSessionEpoch();
  return useQuery({ queryKey: shareKeys.received(epoch), queryFn: listReceived, ...FRESH });
}

export function useSharedDoc(docId: string) {
  const epoch = useSessionEpoch();
  return useQuery({ queryKey: shareKeys.doc(docId, epoch), queryFn: () => getSharedDoc(docId), enabled: docId !== "", ...FRESH });
}

export function useComments(docId: string, enabled = true) {
  const epoch = useSessionEpoch();
  return useQuery({ queryKey: shareKeys.comments(docId, epoch), queryFn: () => listComments(docId), enabled: enabled && docId !== "", ...FRESH });
}

export function useDocShares(docId: string, enabled: boolean) {
  const epoch = useSessionEpoch();
  return useQuery({ queryKey: shareKeys.shares(docId, epoch), queryFn: () => listDocShares(docId), enabled: enabled && docId !== "", ...FRESH });
}

/** 공유를 바꾸면 그 문서의 공유 목록과 과제 폴더(공유 건수 칸)를 새로 읽는다 */
function useInvalidateShares(docId: string) {
  const qc = useQueryClient();
  return () => {
    void qc.invalidateQueries({ queryKey: [SHARES_ROOT, "shares", docId] });
    void qc.invalidateQueries({ queryKey: keys.runs });
  };
}

export function useCreateShare(docId: string) {
  const done = useInvalidateShares(docId);
  return useMutation({ mutationFn: (body: Omit<ShareCreateBody, "doc_id">) => createShare({ ...body, doc_id: docId }), onSuccess: done });
}

export function usePatchShare(docId: string) {
  const done = useInvalidateShares(docId);
  return useMutation({ mutationFn: ({ id, ...body }: { id: string; level?: ShareLevel; memo?: string }) => patchShare(id, body), onSuccess: done });
}

export function useRevokeShare(docId: string) {
  const done = useInvalidateShares(docId);
  return useMutation({ mutationFn: (id: string) => revokeShare(id), onSuccess: done });
}

function useInvalidateComments(docId: string) {
  const qc = useQueryClient();
  return () => {
    void qc.invalidateQueries({ queryKey: [SHARES_ROOT, "comments", docId] });
    void qc.invalidateQueries({ queryKey: keys.runs });
  };
}

export function useAddComment(docId: string) {
  const done = useInvalidateComments(docId);
  return useMutation({ mutationFn: (body: { item_key: string; body: string }) => addComment(docId, body), onSuccess: done });
}

export function useEditComment(docId: string) {
  const done = useInvalidateComments(docId);
  return useMutation({ mutationFn: ({ id, body }: { id: string; body: string }) => editComment(docId, id, body), onSuccess: done });
}

export function useDeleteComment(docId: string) {
  const done = useInvalidateComments(docId);
  return useMutation({ mutationFn: (id: string) => deleteComment(docId, id), onSuccess: done });
}

export function useSetResolved(docId: string) {
  const done = useInvalidateComments(docId);
  return useMutation({ mutationFn: ({ id, resolved }: { id: string; resolved: boolean }) => setResolved(docId, id, resolved), onSuccess: done });
}
