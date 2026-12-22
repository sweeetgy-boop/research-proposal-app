/** 과제 폴더 API (ADR 0092) — `/v1/projects…`. 응답 모양은 `@/app/feature` 의 `ProjectRef`·`DocRef` 와 같다. */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { request } from "@/api/client";
import { keys } from "@/api/hooks";
import type { ProjectRef } from "@/app/feature";
import type { FolderDoc } from "./model";

const V = "/v1";
const enc = encodeURIComponent;

export interface StageDef {
  key: string;
  label: string;
}
export interface ProjectList {
  projects: ProjectRef[];
  stages: StageDef[];
  /** 과제에 달리지 않은 잠긴 문서(ADR 0108) — 제목·종류 이름만, 지울 수만 있다 */
  locked_docs?: FolderDoc[];
}
export interface ProjectOut {
  project: ProjectRef;
  stages: StageDef[];
}
/** 보낸 칸만 바뀐다. 날짜에 null 을 보내면 지운다 */
export interface ProjectPatch {
  title?: string;
  started_on?: string | null;
  due_on?: string | null;
}

export const listProjects = () => request<ProjectList>(`${V}/projects`);
export const getProject = (id: string) => request<ProjectOut>(`${V}/projects/${enc(id)}`);
export const createProject = (title: string) => request<ProjectOut>(`${V}/projects`, { method: "POST", body: { title } });
export const patchProject = (id: string, patch: ProjectPatch) =>
  request<ProjectOut>(`${V}/projects/${enc(id)}`, { method: "PATCH", body: patch });
export const deleteProject = (id: string) => request<void>(`${V}/projects/${enc(id)}`, { method: "DELETE" });
/** 작업 문서 지우기 — 과제 폴더는 잠긴 문서에만 쓴다(열 수 없어 기능 화면에서 지울 길이 없다) */
export const deleteDoc = (id: string) => request<void>(`${V}/docs/${enc(id)}`, { method: "DELETE" });

/** 캐시 키 — 제안서 목록 키(`keys.runs` = ["runs"]) 아래에 둔다. 제안서를 만들면 앱이 그 키를 무효로 하므로
 *  (`useSubmitRun`) 과제 목록·과제 폴더·메뉴의 건수도 함께 새로 읽는다 — 새 제안서의 과제가 바로 보인다. */
export const projectKeys = {
  all: [...keys.runs, "projects"] as const,
  one: (id: string) => [...keys.runs, "project", id] as const,
};

/** 화면에 들어올 때마다 새로 읽는다 — 제안서 화면에서 바뀐 제목·상태가 과제에 바로 보이게 */
const FRESH = { staleTime: 0, refetchOnMount: "always" } as const;

export function useProjects() {
  return useQuery({ queryKey: projectKeys.all, queryFn: listProjects, ...FRESH });
}

export function useProject(id: string) {
  return useQuery({ queryKey: projectKeys.one(id), queryFn: () => getProject(id), enabled: id !== "", ...FRESH });
}

export function useCreateProject() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (title: string) => createProject(title),
    onSuccess: (out) => {
      qc.setQueryData(projectKeys.one(out.project.id), out);
      void qc.invalidateQueries({ queryKey: projectKeys.all });
    },
  });
}

export function usePatchProject(id: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (patch: ProjectPatch) => patchProject(id, patch),
    onSuccess: (out) => {
      qc.setQueryData(projectKeys.one(id), out);
      void qc.invalidateQueries({ queryKey: projectKeys.all });
    },
  });
}

export function useDeleteProject(id: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => deleteProject(id),
    onSuccess: () => {
      qc.removeQueries({ queryKey: projectKeys.one(id) });
      void qc.invalidateQueries({ queryKey: projectKeys.all });
    },
  });
}

/** 잠긴 문서 지우기 — 끝나면 과제 목록·과제 폴더를 새로 읽는다 */
export function useDeleteDoc() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (docId: string) => deleteDoc(docId),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: projectKeys.all });
      void qc.invalidateQueries({ queryKey: [...keys.runs, "project"] });
    },
  });
}
