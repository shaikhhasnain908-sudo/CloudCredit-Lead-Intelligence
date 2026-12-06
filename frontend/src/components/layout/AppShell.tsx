"use client";

import React, { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useTheme } from "next-themes";
import { AnimatePresence, m } from "framer-motion";
import {
  ChevronLeft,
  ChevronRight,
  CloudLightning,
  LayoutDashboard,
  LogOut,
  Menu,
  Monitor,
  Moon,
  Search,
  Settings,
  Sun,
  Users,
  X,
} from "lucide-react";
import { MOTION_TRANSITION_FAST } from "@/lib/motion";
import { useAuth } from "@/lib/auth";
import { cn } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { Input } from "@/components/ui/input";
import { Sheet, SheetContent, SheetTitle } from "@/components/ui/sheet";
import { Skeleton } from "@/components/ui/skeleton";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";

const SIDEBAR_STORAGE_KEY = "cloudcredit_sidebar_collapsed";

const NAV_ITEMS = [
  { href: "/", label: "Dashboard", shortLabel: "Dashboard", icon: LayoutDashboard },
  { href: "/leads", label: "Leads", shortLabel: "Leads", icon: Users },
  { href: "/settings", label: "Crawler Settings", shortLabel: "Settings", icon: Settings },
] as const;

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const { user, isLoading, logout } = useAuth();
  const { theme, resolvedTheme, setTheme } = useTheme();

  const [desktopCollapsed, setDesktopCollapsed] = useState(false);
  const [tabletExpanded, setTabletExpanded] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);
  const [mobileSearchOpen, setMobileSearchOpen] = useState(false);
  const [globalQuery, setGlobalQuery] = useState("");
  const [mounted, setMounted] = useState(false);
  const mobileSearchRef = useRef<HTMLInputElement>(null);
  const desktopSearchRef = useRef<HTMLInputElement>(null);
  const [isAppleOS, setIsAppleOS] = useState(false);

  useEffect(() => {
    setMounted(true);
    if (typeof navigator !== "undefined") {
      setIsAppleOS(/Mac|iPhone|iPad|iPod/i.test(navigator.platform || navigator.userAgent));
    }
    try {
      const saved = window.localStorage.getItem(SIDEBAR_STORAGE_KEY);
      if (saved === "true") {
        setDesktopCollapsed(true);
      }
    } catch {
      // ignore storage failures
    }
  }, []);

  // Platform-safe search shortcut: Ctrl+K on Windows/Linux, Cmd+K on macOS/iPadOS
  useEffect(() => {
    if (pathname === "/login" || !user) return;
    const onKeyDown = (e: KeyboardEvent) => {
      const modifier = isAppleOS ? e.metaKey && !e.ctrlKey : e.ctrlKey && !e.metaKey;
      if (!modifier || e.altKey || e.shiftKey || e.key.toLowerCase() !== "k") return;
      e.preventDefault();
      if (typeof window !== "undefined" && window.innerWidth < 768) {
        setMobileSearchOpen(true);
      } else {
        desktopSearchRef.current?.focus();
        desktopSearchRef.current?.select();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [isAppleOS, pathname, user]);

  // Automatically close off-canvas mobile drawer & mobile search bar on route change
  useEffect(() => {
    setMobileOpen(false);
    setMobileSearchOpen(false);
  }, [pathname]);

  useEffect(() => {
    if (mobileSearchOpen) {
      mobileSearchRef.current?.focus();
    }
  }, [mobileSearchOpen]);

  const toggleDesktopCollapsed = (next: boolean) => {
    setDesktopCollapsed(next);
    try {
      window.localStorage.setItem(SIDEBAR_STORAGE_KEY, String(next));
    } catch {
      // ignore storage failures
    }
  };

  if (pathname === "/login") {
    return <>{children}</>;
  }

  if (isLoading || !user) {
    return (
      <div className="flex min-h-dvh items-center justify-center bg-background p-6">
        <div className="w-full max-w-md space-y-4">
          <Skeleton className="h-8 w-48" />
          <Skeleton className="h-32 w-full rounded-xl" />
          <Skeleton className="h-32 w-full rounded-xl" />
        </div>
      </div>
    );
  }

  const handleGlobalSearch = (e: React.FormEvent) => {
    e.preventDefault();
    const trimmed = globalQuery.trim();
    setMobileSearchOpen(false);
    router.push(trimmed ? `/leads?q=${encodeURIComponent(trimmed)}` : "/leads");
  };

  const currentSectionLabel =
    NAV_ITEMS.find((item) =>
      item.href === "/" ? pathname === "/" : pathname.startsWith(item.href)
    )?.label || "Dashboard";

  const renderSidebarNav = () => (
    <nav aria-label="Primary navigation" className="flex-1 space-y-1 px-2.5 py-4">
      {NAV_ITEMS.map((item) => {
        const isActive =
          item.href === "/" ? pathname === "/" : pathname.startsWith(item.href);
        const Icon = item.icon;

        return (
          <Tooltip key={item.href}>
            <TooltipTrigger asChild>
              <Link
                href={item.href}
                aria-current={isActive ? "page" : undefined}
                aria-label={item.label}
                className={cn(
                  "group relative flex min-h-[44px] items-center gap-3 rounded-[10px] px-3 py-2 text-sm font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring lg:min-h-[38px]",
                  isActive
                    ? "bg-[var(--brand-primary-soft)] font-semibold text-primary dark:bg-white/[0.07] dark:text-white dark:shadow-[inset_0_0_0_1px_rgba(45,212,191,0.22)]"
                    : "text-muted-foreground hover:bg-muted/80 hover:text-foreground dark:hover:bg-white/[0.05]",
                  !tabletExpanded && "md:justify-center md:px-2",
                  desktopCollapsed ? "lg:justify-center lg:px-2" : "lg:justify-start lg:px-3"
                )}
              >
                {isActive && (
                  <span
                    aria-hidden="true"
                    className="absolute left-0 top-1/2 h-5 w-1 -translate-y-1/2 rounded-r-full bg-primary dark:bg-teal-400"
                  />
                )}
                <Icon className="h-4 w-4 shrink-0" aria-hidden="true" />
                <span
                  className={cn(
                    "truncate",
                    tabletExpanded ? "md:inline" : "md:hidden",
                    desktopCollapsed ? "lg:hidden" : "lg:inline"
                  )}
                >
                  {item.label}
                </span>
              </Link>
            </TooltipTrigger>
            <TooltipContent
              side="right"
              className={cn(
                tabletExpanded ? "md:hidden" : "md:block",
                desktopCollapsed ? "lg:block" : "lg:hidden"
              )}
            >
              {item.label}
            </TooltipContent>
          </Tooltip>
        );
      })}
    </nav>
  );

  return (
    <div className="flex min-h-dvh bg-background text-foreground">
      <a
        href="#main-content"
        className="sr-only focus:not-sr-only focus:fixed focus:left-3 focus:top-3 focus:z-[70] focus:rounded-lg focus:bg-primary focus:px-4 focus:py-2.5 focus:text-sm focus:font-medium focus:text-primary-foreground focus:shadow-lg focus:outline-none"
      >
        Skip to main content
      </a>
      {/* Tablet (icon-only collapsed by default, expandable) + Desktop (full collapsible, state remembered) */}
      <aside
        aria-label="Sidebar navigation"
        className={cn(
          "hidden shrink-0 border-r border-border bg-card/85 backdrop-blur-md transition-[width] duration-200 dark:border-white/[0.08] dark:bg-[#0C0F16]/95 md:flex md:flex-col",
          tabletExpanded ? "md:w-60" : "md:w-[68px]",
          desktopCollapsed ? "lg:w-[68px]" : "lg:w-60"
        )}
      >
        <div className="flex h-14 items-center justify-between border-b border-border px-3">
          <Link
            href="/"
            aria-label="CloudCredit Dashboard"
            className={cn(
              "flex items-center gap-2.5 font-semibold tracking-tight text-foreground",
              !tabletExpanded && "md:mx-auto",
              desktopCollapsed ? "lg:mx-auto" : "lg:mx-0"
            )}
          >
            <span className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-[10px] bg-gradient-to-br from-[#0F766E] to-[#0D9488] text-white shadow-sm">
              <CloudLightning className="h-4 w-4" aria-hidden="true" />
            </span>
            <span
              className={cn(
                "truncate text-sm font-semibold",
                tabletExpanded ? "md:inline" : "md:hidden",
                desktopCollapsed ? "lg:hidden" : "lg:inline"
              )}
            >
              CloudCredit
            </span>
          </Link>

          {/* Tablet collapse button when expanded */}
          {tabletExpanded && (
            <Button
              type="button"
              variant="ghost"
              size="icon"
              aria-label="Collapse tablet sidebar"
              onClick={() => setTabletExpanded(false)}
              className="text-muted-foreground lg:hidden"
            >
              <ChevronLeft className="h-4 w-4" />
            </Button>
          )}

          {/* Desktop collapse button when expanded */}
          {!desktopCollapsed && (
            <Button
              type="button"
              variant="ghost"
              size="icon"
              aria-label="Collapse sidebar"
              onClick={() => toggleDesktopCollapsed(true)}
              className="hidden h-7 w-7 text-muted-foreground lg:inline-flex"
            >
              <ChevronLeft className="h-4 w-4" />
            </Button>
          )}
        </div>

        {renderSidebarNav()}

        {/* Sidebar bottom user workspace strip */}
        <div
          className={cn(
            "mt-auto border-t border-border/80 p-3",
            !tabletExpanded && "md:hidden",
            desktopCollapsed ? "lg:hidden" : "lg:block"
          )}
        >
          <div className="flex items-center gap-2.5 rounded-[10px] bg-muted/60 px-2.5 py-2 dark:border dark:border-white/[0.07] dark:bg-white/[0.04]">
            <span className="inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-[var(--brand-primary-soft)] text-xs font-semibold text-primary dark:bg-teal-500/20 dark:text-teal-300">
              {user.email.slice(0, 1).toUpperCase()}
            </span>
            <div className="min-w-0 flex-1">
              <p className="truncate text-xs font-semibold text-foreground">{user.email}</p>
              <p className="text-[10px] font-medium uppercase tracking-wider text-muted-foreground">
                {user.role} Workspace
              </p>
            </div>
          </div>
        </div>

        {/* Tablet expand button when collapsed */}
        {!tabletExpanded && (
          <div className="border-t border-border p-2.5 lg:hidden">
            <Button
              type="button"
              variant="ghost"
              size="icon"
              aria-label="Expand tablet sidebar"
              onClick={() => setTabletExpanded(true)}
              className="w-full text-muted-foreground"
            >
              <ChevronRight className="h-4 w-4" />
            </Button>
          </div>
        )}

        {/* Desktop expand button when collapsed */}
        {desktopCollapsed && (
          <div className="hidden border-t border-border p-2.5 lg:block">
            <Button
              type="button"
              variant="ghost"
              size="icon"
              aria-label="Expand sidebar"
              onClick={() => toggleDesktopCollapsed(false)}
              className="w-full text-muted-foreground"
            >
              <ChevronRight className="h-4 w-4" />
            </Button>
          </div>
        )}
      </aside>

      {/* Mobile off-canvas drawer (<768px) */}
      <Sheet open={mobileOpen} onOpenChange={setMobileOpen}>
        <SheetContent side="left" className="w-72 p-0 md:hidden">
          <div className="flex h-14 items-center gap-2.5 border-b border-border px-4">
            <span className="inline-flex h-8 w-8 items-center justify-center rounded-[10px] bg-gradient-to-br from-[#0F766E] to-[#0D9488] text-white">
              <CloudLightning className="h-4 w-4" aria-hidden="true" />
            </span>
            <SheetTitle className="text-sm font-semibold">CloudCredit</SheetTitle>
          </div>
          <nav aria-label="Mobile drawer navigation" className="flex-1 space-y-1.5 p-3">
            {NAV_ITEMS.map((item) => {
              const isActive =
                item.href === "/" ? pathname === "/" : pathname.startsWith(item.href);
              const Icon = item.icon;
              return (
                <Link
                  key={item.href}
                  href={item.href}
                  onClick={() => setMobileOpen(false)}
                  aria-current={isActive ? "page" : undefined}
                  className={cn(
                    "relative flex min-h-[44px] items-center gap-3 rounded-[10px] px-3.5 py-2.5 text-sm font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
                    isActive
                      ? "bg-[var(--brand-primary-soft)] font-semibold text-primary dark:bg-white/[0.07] dark:text-white dark:shadow-[inset_0_0_0_1px_rgba(45,212,191,0.22)]"
                      : "text-muted-foreground hover:bg-muted/80 hover:text-foreground dark:hover:bg-white/[0.05]"
                  )}
                >
                  <Icon className="h-4 w-4 shrink-0" aria-hidden="true" />
                  <span>{item.label}</span>
                </Link>
              );
            })}
          </nav>
        </SheetContent>
      </Sheet>

      <div className="flex min-w-0 flex-1 flex-col">
        {/* Sticky Top Bar */}
        <header className="sticky top-0 z-30 border-b border-border bg-card/90 backdrop-blur-md safe-pt safe-px dark:border-white/[0.08] dark:bg-[#0B0E14]/90 lg:px-6">
          {mobileSearchOpen ? (
            <form
              onSubmit={handleGlobalSearch}
              className="flex h-14 items-center gap-2 md:hidden"
            >
              <div className="relative flex-1">
                <Search
                  className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground"
                  aria-hidden="true"
                />
                <Input
                  ref={mobileSearchRef}
                  type="search"
                  aria-label="Global lead search"
                  placeholder="Search leads, companies, keywords..."
                  value={globalQuery}
                  onChange={(e) => setGlobalQuery(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === "Escape") setMobileSearchOpen(false);
                  }}
                  className="bg-background pl-9"
                />
              </div>
              <Button
                type="button"
                variant="ghost"
                size="icon"
                aria-label="Close search"
                onClick={() => setMobileSearchOpen(false)}
              >
                <X className="h-4 w-4" />
              </Button>
            </form>
          ) : (
            <div className="flex min-h-[3.5rem] items-center justify-between gap-2 py-1 sm:gap-3">
              <div className="flex min-w-0 flex-1 items-center gap-2 sm:gap-3">
                <Button
                  type="button"
                  variant="ghost"
                  size="icon"
                  aria-label="Open navigation menu"
                  onClick={() => setMobileOpen(true)}
                  className="shrink-0 md:hidden"
                >
                  <Menu className="h-5 w-5" />
                </Button>

                {/* Mobile logo */}
                <Link
                  href="/"
                  aria-label="CloudCredit Dashboard"
                  className="flex min-w-0 items-center gap-2 font-semibold tracking-tight text-foreground md:hidden"
                >
                  <span className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-[10px] bg-gradient-to-br from-[#0F766E] to-[#0D9488] text-white shadow-sm">
                    <CloudLightning className="h-4 w-4" aria-hidden="true" />
                  </span>
                  <span className="truncate text-sm font-semibold">CloudCredit</span>
                </Link>

                <span className="hidden items-center gap-2 whitespace-nowrap rounded-full border border-border/80 bg-muted/60 px-2.5 py-1 text-xs font-medium text-muted-foreground dark:border-white/[0.09] dark:bg-white/[0.04] dark:text-slate-300 xl:inline-flex">
                  <span className="h-1.5 w-1.5 rounded-full bg-primary dark:bg-teal-400" aria-hidden="true" />
                  {currentSectionLabel}
                </span>

                {/* Tablet & Desktop inline global search */}
                <form
                  onSubmit={handleGlobalSearch}
                  className="relative hidden w-full max-w-md md:block"
                >
                  <Search
                    className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground"
                    aria-hidden="true"
                  />
                  <Input
                    ref={desktopSearchRef}
                    type="search"
                    aria-label="Global lead search"
                    aria-keyshortcuts={isAppleOS ? "Meta+K" : "Control+K"}
                    placeholder="Search leads, companies, keywords..."
                    value={globalQuery}
                    onChange={(e) => setGlobalQuery(e.target.value)}
                    className="bg-background/80 pl-9 pr-14 dark:bg-[#141823]"
                  />
                  {mounted && (
                    <kbd
                      aria-hidden="true"
                      className="pointer-events-none absolute right-2.5 top-1/2 -translate-y-1/2 rounded border border-border bg-muted px-1.5 py-0.5 font-mono text-[10px] font-medium text-muted-foreground dark:border-white/[0.1] dark:bg-white/[0.05] dark:text-slate-400"
                    >
                      {isAppleOS ? "⌘K" : "Ctrl K"}
                    </kbd>
                  )}
                </form>
              </div>

              <div className="flex shrink-0 items-center gap-1 sm:gap-2">
                {/* Mobile search icon trigger */}
                <Button
                  type="button"
                  variant="ghost"
                  size="icon"
                  aria-label="Open global search"
                  onClick={() => setMobileSearchOpen(true)}
                  className="md:hidden"
                >
                  <Search className="h-4 w-4" />
                </Button>

                <DropdownMenu>
                  <DropdownMenuTrigger asChild>
                    <Button
                      type="button"
                      variant="ghost"
                      size="icon"
                      aria-label="Toggle color theme"
                    >
                      <AnimatePresence mode="wait" initial={false}>
                        {mounted && resolvedTheme === "dark" ? (
                          <m.span
                            key="moon"
                            initial={{ opacity: 0, rotate: -25, scale: 0.85 }}
                            animate={{ opacity: 1, rotate: 0, scale: 1 }}
                            exit={{ opacity: 0, rotate: 25, scale: 0.85 }}
                            transition={MOTION_TRANSITION_FAST}
                            className="inline-flex"
                          >
                            <Moon className="h-4 w-4" />
                          </m.span>
                        ) : (
                          <m.span
                            key="sun"
                            initial={{ opacity: 0, rotate: 25, scale: 0.85 }}
                            animate={{ opacity: 1, rotate: 0, scale: 1 }}
                            exit={{ opacity: 0, rotate: -25, scale: 0.85 }}
                            transition={MOTION_TRANSITION_FAST}
                            className="inline-flex"
                          >
                            <Sun className="h-4 w-4" />
                          </m.span>
                        )}
                      </AnimatePresence>
                    </Button>
                  </DropdownMenuTrigger>
                  <DropdownMenuContent align="end">
                    <DropdownMenuItem onClick={() => setTheme("light")}>
                      <Sun className="h-4 w-4" />
                      <span>Light</span>
                      {theme === "light" && (
                        <span className="ml-auto text-xs text-primary dark:text-teal-300">
                          • <span className="sr-only">(active)</span>
                        </span>
                      )}
                    </DropdownMenuItem>
                    <DropdownMenuItem onClick={() => setTheme("dark")}>
                      <Moon className="h-4 w-4" />
                      <span>Dark</span>
                      {theme === "dark" && (
                        <span className="ml-auto text-xs text-primary dark:text-teal-300">
                          • <span className="sr-only">(active)</span>
                        </span>
                      )}
                    </DropdownMenuItem>
                    <DropdownMenuItem onClick={() => setTheme("system")}>
                      <Monitor className="h-4 w-4" />
                      <span>System</span>
                      {theme === "system" && (
                        <span className="ml-auto text-xs text-primary dark:text-teal-300">
                          • <span className="sr-only">(active)</span>
                        </span>
                      )}
                    </DropdownMenuItem>
                  </DropdownMenuContent>
                </DropdownMenu>

                <DropdownMenu>
                  <DropdownMenuTrigger asChild>
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      className="min-w-[44px] gap-2 rounded-full px-2 sm:pr-3 md:min-w-0"
                    >
                      <span
                        aria-hidden="true"
                        className="inline-flex h-6 w-6 items-center justify-center rounded-full bg-[var(--brand-primary-soft)] text-xs font-semibold text-primary dark:text-teal-300"
                      >
                        {user.email.slice(0, 1).toUpperCase()}
                      </span>
                      <span className="hidden max-w-[140px] truncate text-xs font-medium sm:inline">
                        {user.email}
                      </span>
                      <span className="sr-only"> User menu</span>
                    </Button>
                  </DropdownMenuTrigger>
                  <DropdownMenuContent align="end" className="w-56">
                    <div className="px-2.5 py-2">
                      <p className="truncate text-xs font-semibold text-foreground">
                        {user.email}
                      </p>
                      <p className="text-[11px] uppercase tracking-wider text-muted-foreground">
                        {user.role}
                      </p>
                    </div>
                    <DropdownMenuSeparator />
                    <DropdownMenuItem
                      onClick={logout}
                      className="min-h-[44px] text-rose-600 focus:text-rose-600 dark:text-rose-400 md:min-h-0"
                    >
                      <LogOut className="h-4 w-4" />
                      <span>Log out</span>
                    </DropdownMenuItem>
                  </DropdownMenuContent>
                </DropdownMenu>
              </div>
            </div>
          )}
        </header>

        <main
          id="main-content"
          tabIndex={-1}
          className="mx-auto w-full max-w-[1440px] flex-1 p-3 pb-[calc(5.25rem+env(safe-area-inset-bottom))] outline-none sm:p-4 sm:pb-[calc(5.25rem+env(safe-area-inset-bottom))] md:p-6 md:pb-6"
        >
          {children}
        </main>
      </div>

      {/* Mobile Bottom Tab Bar (<768px) */}
      <nav
        aria-label="Mobile bottom navigation"
        className="fixed inset-x-0 bottom-0 z-30 grid grid-cols-3 border-t border-border/80 bg-card/95 backdrop-blur-md safe-pb md:hidden"
      >
        {NAV_ITEMS.map((item) => {
          const isActive =
            item.href === "/" ? pathname === "/" : pathname.startsWith(item.href);
          const Icon = item.icon;
          return (
            <Link
              key={item.href}
              href={item.href}
              aria-current={isActive ? "page" : undefined}
              className={cn(
                "relative flex min-h-[52px] flex-col items-center justify-center gap-1 px-2 py-1.5 text-[11px] font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-ring",
                isActive
                  ? "font-semibold text-primary dark:text-teal-300"
                  : "text-muted-foreground hover:text-foreground"
              )}
            >
              {isActive && (
                <span
                  aria-hidden="true"
                  className="absolute top-0 h-0.5 w-8 rounded-full bg-primary"
                />
              )}
              <Icon className="h-4 w-4 shrink-0" aria-hidden="true" />
              <span className="truncate">{item.shortLabel}</span>
            </Link>
          );
        })}
      </nav>
    </div>
  );
}
