/** 현황 사진 호출·훅 (계약 docs/contracts/site-photos.md 5절).
 *  올리기는 몸통이 파일 그대로(멀티파트 아님) — 한 번에 한 장. 제안서 묶음을 바꾸는 요청은 새 버전을 만들므로
 *  성공하면 그 제안서 쿼리(keys.run)를 무효화해 초안·버전·변경 수가 함께 새로 고쳐진다. */
import { useQuery } from "@tanstack/react-query";
import { request } from "@/api/client";
import type {
  PhotoChangeOut,
  PhotoGroupAddIn,
  PhotoGroupOut,
  PhotoGroupPutIn,
  PhotoLimitsOut,
  PhotoListOut,
  PhotoOrderIn,
  PhotoRefIn,
  PhotoUploadOut,
  RunPhotosOut,
} from "@/api/types-photos";

const V = "/v1";
const enc = encodeURIComponent;
const MAX_LIST_IDS = 16;

// ── 보관함 (제안서가 생기기 전) ───────────────────────────
export const uploadPhoto = (file: Blob, signal?: AbortSignal) =>
  request<PhotoUploadOut>(`${V}/photos`, {
    method: "POST",
    rawBody: file,
    signal,
  });
export const getPhotoConfig = () =>
  request<PhotoLimitsOut>(`${V}/photos/config`);
export async function listStaged(ids: string[]): Promise<PhotoListOut> {
  const out: PhotoListOut = { photos: [], missing: [] };
  for (let i = 0; i < ids.length; i += MAX_LIST_IDS) {
    const part = await request<PhotoListOut>(
      `${V}/photos?ids=${ids
        .slice(i, i + MAX_LIST_IDS)
        .map(enc)
        .join(",")}`,
    );
    out.photos.push(...part.photos);
    out.missing.push(...part.missing);
  }
  return out;
}
export const deleteStaged = (photoId: string) =>
  request<void>(`${V}/photos/${enc(photoId)}`, { method: "DELETE" });
/** 보관함 사진 주소 (같은 출처, 로그인·소유자 확인) */
export const stagedImageUrl = (photoId: string) =>
  `${V}/photos/${enc(photoId)}/image`;

// ── 제안서의 사진 묶음 ────────────────────────────────────
export const getRunPhotos = (id: string, version?: number | null) =>
  request<RunPhotosOut>(
    `${V}/runs/${enc(id)}/photos${version ? `?version=${version}` : ""}`,
  );
export const addRunPhotoGroup = (id: string, body: PhotoGroupAddIn) =>
  request<PhotoChangeOut>(`${V}/runs/${enc(id)}/photos`, {
    method: "POST",
    body,
  });
export const putRunPhotoGroup = (
  id: string,
  groupId: string,
  body: PhotoGroupPutIn,
) =>
  request<PhotoChangeOut>(`${V}/runs/${enc(id)}/photos/${enc(groupId)}`, {
    method: "PUT",
    body,
  });
export const deleteRunPhotoGroup = (
  id: string,
  groupId: string,
  baseVersion: number,
) =>
  request<PhotoChangeOut>(
    `${V}/runs/${enc(id)}/photos/${enc(groupId)}?base_version=${baseVersion}`,
    { method: "DELETE" },
  );
export const orderRunPhotoGroups = (id: string, body: PhotoOrderIn) =>
  request<PhotoChangeOut>(`${V}/runs/${enc(id)}/photos/order`, {
    method: "POST",
    body,
  });
export const runPhotoRef = (id: string, groupId: string, body: PhotoRefIn) =>
  request<PhotoChangeOut>(`${V}/runs/${enc(id)}/photos/${enc(groupId)}/ref`, {
    method: "POST",
    body,
  });

export const photoKeys = {
  config: ["photos", "config"] as const,
  staged: (ids: string[]) =>
    ["photos", "staged", [...ids].sort().join(",")] as const,
};

/** 화면 안내·검사에 쓰는 값. 실패하면(옛 서버 등) 사진 도구를 그리지 않는다 — 사진 없이도 종전대로 진행.
 *  ① 은 칸을 펼치거나 묶음이 있을 때만 묻는다(접힌 채로는 요청 0건) */
export function usePhotoConfig(enabled = true) {
  return useQuery({
    queryKey: photoKeys.config,
    queryFn: getPhotoConfig,
    staleTime: Infinity,
    retry: false,
    enabled,
  });
}

/** 보관함에 남아 있는지 (72시간 정리·다른 탭) — 들고 있는 id 가 있을 때만 묻는다 */
export function useStagedCheck(ids: string[], enabled = true) {
  return useQuery({
    queryKey: photoKeys.staged(ids),
    queryFn: () => listStaged(ids),
    enabled: enabled && ids.length > 0,
    staleTime: 60_000,
    retry: false,
  });
}

/** 초안·버전 응답의 `photos` — 계약은 RunPhotosOut 과 같은 모양이라 했지만, 묶음 목록만 와도 읽는다 */
export function photoGroupsOf(value: unknown): PhotoGroupOut[] {
  if (!value) return [];
  if (Array.isArray(value))
    return value.filter(
      (g): g is PhotoGroupOut => !!g && typeof g === "object" && "grid" in g,
    );
  if (
    typeof value === "object" &&
    Array.isArray((value as RunPhotosOut).groups)
  )
    return (value as RunPhotosOut).groups;
  return [];
}
