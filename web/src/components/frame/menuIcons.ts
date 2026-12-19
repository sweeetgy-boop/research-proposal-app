import {
  CircleHelp,
  ClipboardCheck,
  Database,
  FilePlus2,
  FolderOpen,
  LayoutGrid,
  Library,
  Megaphone,
  MessageSquareWarning,
  PenLine,
  ScrollText,
  TrendingUp,
  type LucideIcon,
} from "lucide-react";
import type { MenuSlot } from "@/app/feature";

/** 메뉴 자리의 기본 아이콘 — 기능이 `menu.icon` 을 주면 그것을 쓴다 */
export const SLOT_ICONS: Record<MenuSlot, LucideIcon> = {
  new: FilePlus2,
  projects: FolderOpen,
  review: ClipboardCheck,
  refine: PenLine,
  patents: ScrollText,
  trends: TrendingUp,
  promo: Megaphone,
  guide: CircleHelp,
  sources: Database,
  feedback: MessageSquareWarning,
};

/** 묶음 머리글 아이콘 */
export const GROUP_ICONS: Record<string, LucideIcon> = {
  workspace: LayoutGrid,
  info: Library,
};
