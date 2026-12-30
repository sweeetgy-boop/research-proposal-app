import * as React from "react";
import type { Item } from "./api";

/** 고른 소식과 지금 고칠 수 없는지 — 칸마다 넘기지 않게 */
export const Picked = React.createContext<{ items: Item[]; off: boolean }>({ items: [], off: false });
