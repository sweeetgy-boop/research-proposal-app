import * as React from "react";
import { registry, type Registry } from "./registry";

/** 화면이 읽는 registry — 기본은 이 앱에 든 기능 전부. 시험은 `RegistryProvider` 로 가짜 기능을 넣는다 */
export const RegistryContext = React.createContext<Registry>(registry);
