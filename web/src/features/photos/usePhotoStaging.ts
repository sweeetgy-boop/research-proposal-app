/** ①·③ 의 사진 묶음 상태 — 값은 idea.request.photos(sessionStorage). 서버는 세션에 저장하지 않는다(계약 5.1절).
 *  ② 에서 과제안을 골라 입력이 바뀌어도 남는다(입력을 바꾸는 곳은 모두 ...request 로 펼친다).
 *  사진이 아직 없는 새 묶음은 요청에 싣지 않는다(도메인 묶음은 사진 1장 이상 — 실으면 422) → 화면 목록은 idea.photoGroups,
 *  요청은 그중 사진이 있는 묶음만. 보관함에 남아 있는지는 GET /v1/photos?ids= 로 본다(72시간 정리·지워진 사진 표시). */
import * as React from "react";
import type { PhotoGroup } from "@/api/types-photos";
import {
  getIdea,
  updateIdea,
  useIdea,
  type IdeaState,
} from "@/features/idea/store";
import { deleteStaged, useStagedCheck } from "./api";

const ids = (gs: PhotoGroup[]) => gs.map((g) => g.id).join(",");

/** 화면 목록 — photoGroups 가 요청의 묶음과 어긋나면(다른 곳에서 요청을 바꿨으면) 요청 쪽을 믿는다 */
export function photoGroupsOf(
  state: Pick<IdeaState, "request" | "photoGroups">,
): PhotoGroup[] {
  const sent = state.request.photos ?? [];
  const all = state.photoGroups;
  if (all && ids(all.filter((g) => g.photos.length > 0)) === ids(sent)) {
    // 요청 쪽 값이 최신이다(같은 id 면 요청의 묶음으로)
    const byId = new Map(sent.map((g) => [g.id, g]));
    return all.map((g) => byId.get(g.id) ?? g);
  }
  return sent;
}

export function currentPhotos(): PhotoGroup[] {
  return photoGroupsOf(getIdea());
}

/** 묶음 목록을 바꾼다 — 갱신 함수는 지금 저장된 값에 적용한다(여러 장을 차례로 올려도 앞 장이 덮이지 않게) */
export function setPhotos(
  next: PhotoGroup[] | ((groups: PhotoGroup[]) => PhotoGroup[]),
): void {
  const value = typeof next === "function" ? next(currentPhotos()) : next;
  const now = getIdea();
  updateIdea({
    photoGroups: value,
    request: {
      ...now.request,
      photos: value.filter((g) => g.photos.length > 0),
    },
  });
}

export function usePhotoStaging() {
  const idea = useIdea();
  const groups = React.useMemo(() => photoGroupsOf(idea), [idea]);
  const photoIds = React.useMemo(
    () => groups.flatMap((g) => g.photos.map((p) => p.id)),
    [groups],
  );
  const check = useStagedCheck(photoIds);
  const missing = React.useMemo(
    () => new Set(check.data?.missing ?? []),
    [check.data],
  );
  const updateGroup = React.useCallback(
    (id: string, fn: (g: PhotoGroup) => PhotoGroup) =>
      setPhotos((gs) => gs.map((g) => (g.id === id ? fn(g) : g))),
    [],
  );
  return {
    groups,
    ids: photoIds,
    missing,
    checking: check.isFetching,
    recheck: check.refetch,
    updateGroup,
  };
}

/** 화면에서 뺀 보관함 사진은 지운다(개인정보가 찍혔을 수 있다) — 실패해도 72시간 뒤 서버가 정리한다 */
export function forgetStaged(photoId: string): void {
  void deleteStaged(photoId).catch(() => undefined);
}
