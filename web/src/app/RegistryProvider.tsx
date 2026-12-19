import type { ReactNode } from "react";
import { RegistryContext } from "./registryContext";
import type { Registry } from "./registry";

/** 다른 registry 로 바꿔 끼운다 — 시험에서 `buildRegistry([가짜 기능])` 을 넣어 "기능이 생기면 메뉴가 보인다" 를 본다 */
export function RegistryProvider({ registry, children }: { registry: Registry; children: ReactNode }) {
  return <RegistryContext.Provider value={registry}>{children}</RegistryContext.Provider>;
}
