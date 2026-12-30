/** 저장하지 않고 화면을 떠난 목차 — 이 창을 닫지 않는 동안 보관했다가 다시 열면 이어 고친다. */
import type { Outline } from "./api";
import type { Draft } from "./model";

export const keptOutlines = new Map<string, { base: Outline; edited: Draft }>();
