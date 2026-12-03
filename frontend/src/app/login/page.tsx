"use client";

import React, { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { useTheme } from "next-themes";
import { m } from "framer-motion";
import {
  AlertCircle,
  CloudLightning,
  Download,
  Eye,
  EyeOff,
  Loader2,
  Lock,
  Mail,
  Moon,
  Radar,
  Sparkles,
  Sun,
} from "lucide-react";
import { ApiError } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { MOTION_TRANSITION_BASE } from "@/lib/motion";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";

const VALUE_HIGHLIGHTS = [
  {
    icon: Radar,
    title: "Real-Time Signal Discovery",
    description: "Scheduled and on-demand crawling across LinkedIn, Quora, and Reddit threads.",
  },
  {
    icon: Sparkles,
    title: "AI Intent & Cloud Qualification",
    description: "Hot, Warm, and Cold scoring with AWS, GCP, and Azure need classification.",
  },
  {
    icon: Download,
    title: "Structured Triage & Export",
    description: "Persistent filtering, review notes, status workflows, and CSV/Excel exports.",
  },
];

export default function LoginPage() {
  const { login, isAuthenticated, isLoading } = useAuth();
  const router = useRouter();
  const { resolvedTheme, setTheme } = useTheme();

  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [mounted, setMounted] = useState(false);

  useEffect(() => {
    setMounted(true);
  }, []);

  useEffect(() => {
    if (!isLoading && isAuthenticated) {
      router.replace("/");
    }
  }, [isAuthenticated, isLoading, router]);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrorMessage(null);

    const trimmedEmail = email.trim();
    if (!trimmedEmail || !trimmedEmail.includes("@")) {
      setErrorMessage("Please enter a valid admin email address.");
      return;
    }
    if (!password) {
      setErrorMessage("Please enter your password.");
      return;
    }

    setSubmitting(true);
    try {
      await login(trimmedEmail, password);
    } catch (err) {
      if (err instanceof ApiError) {
        setErrorMessage(err.message);
      } else {
        setErrorMessage("Unable to connect to the CloudCredit API server.");
      }
    } finally {
      setSubmitting(false);
    }
  };

  const scrollFieldIntoView = (el: HTMLElement) => {
    try {
      const reduced = window.matchMedia?.("(prefers-reduced-motion: reduce)")?.matches;
      el.scrollIntoView({ block: "nearest", behavior: reduced ? "auto" : "smooth" });
    } catch {
      el.scrollIntoView();
    }
  };

  return (
    <div className="relative grid min-h-dvh w-full overflow-x-clip bg-background lg:grid-cols-2">
      {/* Left Desktop Brand Panel ("Teal Ink") */}
      <aside className="relative hidden overflow-hidden bg-gradient-to-br from-[#062E2B] via-[#0B3D39] to-[#0A1020] p-10 text-white lg:flex lg:flex-col lg:justify-between xl:p-14">
        {/* Subtle geometric radial grid + glow */}
        <div
          aria-hidden="true"
          className="pointer-events-none absolute inset-0 opacity-30"
          style={{
            backgroundImage:
              "radial-gradient(circle at 1px 1px, rgba(45, 212, 191, 0.28) 1px, transparent 0)",
            backgroundSize: "24px 24px",
          }}
        />
        <div
          aria-hidden="true"
          className="pointer-events-none absolute -left-24 top-1/4 h-96 w-96 rounded-full bg-teal-400/15 blur-3xl"
        />
        <div
          aria-hidden="true"
          className="pointer-events-none absolute -bottom-24 right-0 h-80 w-80 rounded-full bg-violet-500/15 blur-3xl"
        />

        <div className="relative z-10 flex items-center gap-3">
          <span className="inline-flex h-10 w-10 items-center justify-center rounded-xl border border-teal-300/25 bg-teal-400/15 text-teal-200 shadow-lg shadow-black/20">
            <CloudLightning className="h-5 w-5" aria-hidden="true" />
          </span>
          <div>
            <p className="text-sm font-semibold tracking-tight text-white">CloudCredit</p>
            <p className="text-[11px] font-medium uppercase tracking-wider text-teal-200/80">
              Lead Intelligence
            </p>
          </div>
        </div>

        <div className="relative z-10 max-w-lg space-y-8">
          <div className="space-y-3">
            <span className="inline-flex items-center gap-1.5 rounded-full border border-teal-300/25 bg-teal-400/10 px-3 py-1 text-xs font-medium text-teal-100">
              <Sparkles className="h-3.5 w-3.5 text-teal-300" aria-hidden="true" />
              AI-Qualified Cloud Credit Pipeline
            </span>
            <h2 className="text-3xl font-semibold leading-tight tracking-tight text-white xl:text-4xl">
              Discover high-intent startup buyers seeking cloud credits.
            </h2>
            <p className="text-sm leading-relaxed text-slate-200/85">
              Consolidate live buyer inquiries across founder communities, qualify cloud need
              automatically, and route prioritized leads for fast follow-up.
            </p>
          </div>

          <div className="space-y-4">
            {VALUE_HIGHLIGHTS.map((item) => {
              const Icon = item.icon;
              return (
                <div
                  key={item.title}
                  className="flex items-start gap-3.5 rounded-xl border border-white/10 bg-white/[0.04] p-3.5 backdrop-blur-sm"
                >
                  <span className="inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-teal-400/15 text-teal-200">
                    <Icon className="h-4 w-4" aria-hidden="true" />
                  </span>
                  <div>
                    <p className="text-sm font-semibold text-white">{item.title}</p>
                    <p className="mt-0.5 text-xs leading-relaxed text-slate-300">
                      {item.description}
                    </p>
                  </div>
                </div>
              );
            })}
          </div>
        </div>

        <div className="relative z-10 flex items-center justify-between border-t border-white/10 pt-5 text-xs text-teal-100/75">
          <span>AWS Activate • Google Cloud • Microsoft for Startups</span>
          <span className="font-mono text-[11px] text-teal-200/80">Teal Ink Console</span>
        </div>
      </aside>

      {/* Right Sign-In Column */}
      <div className="safe-pt safe-pb safe-px relative flex min-h-dvh flex-col items-center justify-center overflow-y-auto scroll-pb-24 py-10 sm:py-12">
        <div
          aria-hidden="true"
          className="pointer-events-none absolute inset-0 overflow-hidden lg:hidden"
        >
          <div className="absolute left-1/2 top-0 h-[360px] w-[min(640px,100vw)] -translate-x-1/2 rounded-full bg-primary/10 blur-3xl dark:bg-teal-400/10" />
        </div>

        <div className="safe-pt safe-px absolute right-3 top-3 z-10 sm:right-5 sm:top-5">
          <Button
            type="button"
            variant="outline"
            size="icon"
            aria-label="Toggle theme"
            onClick={() => setTheme(resolvedTheme === "dark" ? "light" : "dark")}
          >
            {mounted && resolvedTheme === "dark" ? (
              <Sun className="h-4 w-4" />
            ) : (
              <Moon className="h-4 w-4" />
            )}
          </Button>
        </div>

        <m.div
          initial={{ opacity: 0.96, y: 8 }}
          animate={{ opacity: 1, y: 0 }}
          transition={MOTION_TRANSITION_BASE}
          className="relative my-auto w-full max-w-md pt-10 lg:pt-0"
        >
          <div className="mb-6 flex flex-col items-center text-center lg:items-start lg:text-left">
            <div className="flex h-12 w-12 items-center justify-center rounded-xl bg-gradient-to-br from-[#0F766E] to-[#0D9488] text-white shadow-lg shadow-teal-900/15 lg:hidden">
              <CloudLightning className="h-6 w-6" aria-hidden="true" />
            </div>
            <h1 className="mt-4 text-2xl font-semibold tracking-tight text-foreground lg:mt-0">
              CloudCredit Lead Intelligence
            </h1>
            <p className="mt-1.5 text-sm text-muted-foreground">
              Sign in to discover, score, and export cloud credit leads
            </p>
          </div>

          <Card className="border-0 bg-transparent p-0 shadow-none sm:border sm:border-border/80 sm:bg-card sm:p-7 sm:shadow-xl">
            <form onSubmit={handleSubmit} className="space-y-4" noValidate>
              {errorMessage && (
                <div
                  role="alert"
                  className="flex items-start gap-2.5 rounded-[10px] border border-rose-500/35 bg-rose-500/10 p-3 text-sm text-rose-700 dark:text-rose-300"
                >
                  <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
                  <span>{errorMessage}</span>
                </div>
              )}

              <div>
                <label
                  htmlFor="login-email"
                  className="mb-1.5 block text-xs font-semibold uppercase tracking-wider text-muted-foreground"
                >
                  Admin Email
                </label>
                <div className="relative">
                  <Mail
                    className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground"
                    aria-hidden="true"
                  />
                  <Input
                    id="login-email"
                    type="email"
                    inputMode="email"
                    autoComplete="email"
                    autoCapitalize="none"
                    autoCorrect="off"
                    spellCheck={false}
                    placeholder="admin@cloudcredit.io"
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    onFocus={(e) => scrollFieldIntoView(e.currentTarget)}
                    className="h-11 min-h-[44px] pl-9"
                    required
                  />
                </div>
              </div>

              <div>
                <label
                  htmlFor="login-password"
                  className="mb-1.5 block text-xs font-semibold uppercase tracking-wider text-muted-foreground"
                >
                  Password
                </label>
                <div className="relative">
                  <Lock
                    className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground"
                    aria-hidden="true"
                  />
                  <Input
                    id="login-password"
                    type={showPassword ? "text" : "password"}
                    autoComplete="current-password"
                    placeholder="Enter your password"
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    onFocus={(e) => scrollFieldIntoView(e.currentTarget)}
                    className="h-11 min-h-[44px] pl-9 pr-12"
                    required
                  />
                  <button
                    type="button"
                    aria-label={showPassword ? "Hide password" : "Show password"}
                    onClick={() => setShowPassword((prev) => !prev)}
                    className="absolute right-0 top-1/2 inline-flex h-[44px] w-[44px] -translate-y-1/2 items-center justify-center rounded-r-[10px] text-muted-foreground transition-colors hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                  >
                    {showPassword ? (
                      <EyeOff className="h-4 w-4" />
                    ) : (
                      <Eye className="h-4 w-4" />
                    )}
                  </button>
                </div>
              </div>

              <Button type="submit" className="h-11 min-h-[44px] w-full font-semibold" disabled={submitting}>
                {submitting ? (
                  <>
                    <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
                    Signing in...
                  </>
                ) : (
                  "Sign in to Workspace"
                )}
              </Button>
            </form>
          </Card>

          <p className="mt-6 text-center text-xs text-muted-foreground lg:hidden">
            AWS Activate • Google Cloud • Microsoft for Startups Lead Intelligence
          </p>
        </m.div>
      </div>
    </div>
  );
}
