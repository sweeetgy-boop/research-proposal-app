import * as React from "react";
import { ChevronDown, LogIn, LogOut, UserRound } from "lucide-react";
import { Link, useLocation } from "react-router";
import type { MenuActionContext } from "@/app/feature";
import { useGroupCollapsed } from "@/app/menuCollapse";
import { HOME_LABEL, type MenuGroupView, type MenuItemView } from "@/app/registry";
import { useMenu, useServerFeaturesState } from "@/app/useFeatures";
import { useLoggedIn, useSessionLabel } from "@/auth/useSession";
import { useLoginDialog } from "@/features/auth/loginContext";
import { useRequireLogin } from "@/features/auth/useRequireLogin";
import { ThemeToggle } from "@/components/ThemeToggle";
import { cn } from "@/lib/utils";
import { APP_NAME } from "./crumbs";
import { GROUP_ICONS, SLOT_ICONS } from "./menuIcons";

const GUEST_LABEL = "공용 계정";

function itemClass(active: boolean) {
  return cn(
    "flex min-h-9 w-full items-center gap-2.5 rounded-lg px-3 text-left text-sm font-medium transition-colors",
    active ? "bg-primary-soft text-primary-soft-foreground" : "text-muted-foreground hover:bg-accent hover:text-foreground",
  );
}

/** 지금 화면이면 "page", 그 아래 화면(제안서 안 등)이면 "true" */
function currentOf(pathname: string, to: string, active: boolean): "page" | "true" | undefined {
  if (pathname === to) return "page";
  return active ? "true" : undefined;
}

/** 항목 오른쪽 건수 — 로그인 뒤에만 그린다(로그인 전에는 API 를 부르지 않는다). 서버 기능 스위치를 받는 동안에도
 *  그리지 않는다 — 꺼진 기능의 API 를 응답 전에 부르지 않게(스위치가 오면 그 자리의 메뉴가 바뀔 수 있다). */
function Count({ useCount }: { useCount: () => number | null }) {
  const { loading } = useServerFeaturesState();
  return loading ? null : <CountValue useCount={useCount} />;
}

function CountValue({ useCount }: { useCount: () => number | null }) {
  const count = useCount();
  if (count === null) return null;
  return (
    <span className="text-xs tabular-nums" aria-label={`${count}건`}>
      {count}
    </span>
  );
}

interface ItemProps {
  item: MenuItemView;
  pathname: string;
  loggedIn: boolean;
  onNavigate?: () => void;
  action: MenuActionContext;
}

/** 메뉴 항목 하나 — 주소 이동(링크) 또는 동작(단추) */
function MenuItem({ item, pathname, loggedIn, onNavigate, action }: ItemProps) {
  const Icon = item.icon ?? SLOT_ICONS[item.slot];
  const body = (
    <>
      <Icon className="size-4 shrink-0" aria-hidden="true" />
      <span className="min-w-0 flex-1 truncate">{item.label}</span>
      {item.useCount && loggedIn && <Count useCount={item.useCount} />}
    </>
  );
  if (item.to === undefined) {
    return (
      <button
        type="button"
        className={itemClass(false)}
        onClick={() => {
          onNavigate?.();
          item.onSelect?.(action);
        }}
      >
        {body}
      </button>
    );
  }
  const active = item.isActive(pathname);
  return (
    <Link to={item.to} onClick={onNavigate} className={itemClass(active)} aria-current={currentOf(pathname, item.to, active)}>
      {body}
    </Link>
  );
}

/** 메뉴 묶음 — 머리글 글자는 이동(작업실 홈·연구동향보고서 목록), 옆 단추는 접기·펴기 */
function MenuGroup({ group, ...rest }: { group: MenuGroupView } & Omit<ItemProps, "item">) {
  const { pathname, onNavigate } = rest;
  const [collapsed, toggle] = useGroupCollapsed(group.id);
  const listId = React.useId();
  const Icon = GROUP_ICONS[group.id];
  const inside = group.items.some((it) => it.isActive(pathname));
  const here = pathname === group.to;
  return (
    <div data-menu-group={group.id}>
      <div className="flex items-center gap-1">
        <Link
          to={group.to}
          onClick={onNavigate}
          aria-current={currentOf(pathname, group.to, inside)}
          className={cn(
            "flex min-h-10 min-w-0 flex-1 items-center gap-2.5 rounded-lg px-3 text-sm font-semibold transition-colors",
            here ? "bg-primary-soft text-primary-soft-foreground" : inside ? "text-foreground hover:bg-accent" : "text-muted-foreground hover:bg-accent hover:text-foreground",
          )}
        >
          {Icon && <Icon className="size-4 shrink-0" aria-hidden="true" />}
          <span className="min-w-0 flex-1 truncate">{group.label}</span>
        </Link>
        <button
          type="button"
          onClick={toggle}
          aria-expanded={!collapsed}
          aria-controls={listId}
          aria-label={`${group.label} 메뉴 ${collapsed ? "펴기" : "접기"}`}
          className="inline-flex size-9 shrink-0 items-center justify-center rounded-lg text-muted-foreground hover:bg-accent hover:text-foreground"
        >
          <ChevronDown className={cn("size-4 transition-transform", collapsed && "-rotate-90")} aria-hidden="true" />
        </button>
      </div>
      <ul id={listId} hidden={collapsed} aria-label={`${group.label} 메뉴`} className="ml-5 mt-1 space-y-1 border-l pl-2">
        {group.items.map((item) => (
          <li key={item.slot}>
            <MenuItem item={item} {...rest} />
          </li>
        ))}
      </ul>
    </div>
  );
}

/** 왼쪽 사이드바 내용 — 넓은 화면은 고정 열, 좁은 화면은 접는 메뉴(MobileMenu) 안에서 같은 것을 그린다.
 *  메뉴는 기능 등록 틀(`app/registry`)이 준다 — 자리를 차지한 기능이 있을 때만 항목이 보이고, 항목이 없는 묶음은
 *  머리글도 없다. onNavigate: 메뉴를 누르면 부른다 (접는 메뉴 닫기). */
export function Sidebar({ onNavigate, navLabel = "주 메뉴" }: { onNavigate?: () => void; navLabel?: string }) {
  const { pathname } = useLocation();
  const loggedIn = useLoggedIn();
  const label = useSessionLabel();
  const dialog = useLoginDialog();
  const requireLogin = useRequireLogin();
  const menu = useMenu();
  const isGuest = label === GUEST_LABEL;
  const action = React.useMemo<MenuActionContext>(() => ({ requireLogin }), [requireLogin]);
  const shared = { pathname, loggedIn, onNavigate, action };

  return (
    <div className="flex h-full min-h-0 flex-col">
      <Link to="/" onClick={onNavigate} className="flex items-center gap-2.5 px-4 pb-4 pt-5" aria-label={`${APP_NAME} — ${HOME_LABEL}로`}>
        <span
          aria-hidden="true"
          className="grid size-9 shrink-0 place-items-center rounded-xl bg-primary text-lg font-bold text-primary-foreground"
        >
          R
        </span>
        <span className="text-base font-bold leading-tight tracking-tight">{APP_NAME}</span>
      </Link>

      <nav aria-label={navLabel} className="flex min-h-0 flex-1 flex-col gap-3 overflow-y-auto px-2 pb-2">
        {menu.groups.map((group) => (
          <MenuGroup key={group.id} group={group} {...shared} />
        ))}
        {menu.common.length > 0 && (
          <ul aria-label="공통 메뉴" className="mt-auto space-y-1 pt-2">
            {menu.common.map((item) => (
              <li key={item.slot}>
                <MenuItem item={item} {...shared} />
              </li>
            ))}
          </ul>
        )}
      </nav>

      <div className="mx-2 mb-2 rounded-xl border bg-muted/50 p-3 text-xs leading-relaxed text-muted-foreground">
        <p>제안서는 연구원 서버에 저장됩니다.</p>
        {isGuest && <p className="mt-1 font-medium text-foreground">공용 계정의 제안서는 함께 쓰는 사람에게 보입니다.</p>}
      </div>

      <div
        className="flex items-center gap-2 border-t px-3 py-3"
        role="group"
        aria-label={loggedIn ? `로그인 종류: ${label ?? "로그인됨"}` : "로그인 전"}
      >
        <span aria-hidden="true" className="grid size-9 shrink-0 place-items-center rounded-full bg-primary-soft text-primary-soft-foreground">
          <UserRound className="size-4" />
        </span>
        <div className="min-w-0 flex-1">
          {loggedIn ? (
            <>
              <p className="truncate text-sm font-semibold">
                {label ?? "로그인됨"}
              </p>
              <button
                type="button"
                onClick={() => {
                  onNavigate?.();
                  void dialog?.logoutTo("/");
                }}
                className="inline-flex min-h-6 items-center gap-1 text-xs text-muted-foreground underline-offset-2 hover:text-foreground hover:underline"
              >
                <LogOut className="size-3.5" aria-hidden="true" />
                로그아웃
              </button>
            </>
          ) : (
            <>
              <p className="text-sm font-semibold">로그인 전</p>
              <button
                type="button"
                onClick={() => {
                  onNavigate?.();
                  dialog?.open();
                }}
                className="inline-flex min-h-6 items-center gap-1 text-xs font-medium text-primary underline-offset-2 hover:underline"
              >
                <LogIn className="size-3.5" aria-hidden="true" />
                로그인
              </button>
            </>
          )}
        </div>
        <ThemeToggle />
      </div>
    </div>
  );
}
