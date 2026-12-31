import * as React from "react";
import type { MakeIssue } from "./api";

/** 고치는 화면이 지금 보고 있는 호 — 칸마다 넘기지 않게 */
interface Ctx {
  issue: MakeIssue;
  busy: boolean;
  dirty: boolean;
}
export const Here = React.createContext<Ctx | null>(null);

export type SetList<T> = (change: (rows: T[]) => T[]) => void;
export const swap =
  <T extends { id: string }>(id: string, next: T) =>
  (rows: T[]) =>
    rows.map((r) => (r.id === id ? next : r));
