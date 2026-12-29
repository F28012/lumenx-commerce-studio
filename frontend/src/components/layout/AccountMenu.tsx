"use client";

import { useEffect, useRef, useState } from "react";
import { ChevronUp, KeyRound, LogOut, Shield } from "lucide-react";
import { useTranslations } from "next-intl";
import {
  getCurrentAppAccessSession,
  logoutAppAccess,
  subscribeAppAccessSession,
  type AppAccessSession,
} from "@/lib/appAccess";
import { AccountManagerModal, ChangePasswordModal } from "./AccountManagerModal";

export default function AccountMenu() {
  const t = useTranslations("appAccess.menu");
  const [session, setSession] = useState<AppAccessSession | null>(() => getCurrentAppAccessSession());
  const [open, setOpen] = useState(false);
  const [showAccounts, setShowAccounts] = useState(false);
  const [showPassword, setShowPassword] = useState(false);
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => subscribeAppAccessSession(setSession), []);

  useEffect(() => {
    if (!open) return;
    const onClick = (e: MouseEvent) => {
      if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", onClick);
    return () => document.removeEventListener("mousedown", onClick);
  }, [open]);

  if (!session?.auth_required || !session.authenticated || !session.user) {
    return null;
  }

  const user = session.user;
  const isAdmin = user.role === "admin";
  const isRealAccount = user.username !== "token";
  const initial = (user.display_name || user.username).slice(0, 1).toUpperCase();

  return (
    <>
      <div ref={ref} className="relative mb-2">
        <button
          type="button"
          onClick={() => setOpen(prev => !prev)}
          className="flex w-full items-center gap-2.5 rounded-lg border border-glass-border bg-surface-inset px-2.5 py-2 text-left transition-colors hover:border-primary/40 hover:bg-hover-bg"
        >
          <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-primary/20 font-mono text-xs font-semibold text-primary">
            {initial}
          </span>
          <div className="min-w-0 flex-1">
            <div className="truncate text-xs font-medium text-foreground">{user.display_name}</div>
            <div className="font-mono text-[0.5625rem] uppercase tracking-wider text-text-muted">
              {isAdmin ? t("roleAdmin") : t("roleMember")}
            </div>
          </div>
          <ChevronUp className={`w-3.5 h-3.5 text-text-muted transition-transform ${open ? "" : "rotate-180"}`} />
        </button>

        {open && (
          <div className="absolute bottom-full left-0 right-0 z-40 mb-1.5 rounded-xl border border-glass-border bg-elevated p-1 shadow-2xl">
            {isAdmin && (
              <button
                type="button"
                onClick={() => { setOpen(false); setShowAccounts(true); }}
                className="flex w-full items-center gap-2 rounded-lg px-2.5 py-2 text-xs text-foreground hover:bg-hover-bg transition-colors"
              >
                <Shield className="w-3.5 h-3.5 text-primary" />
                {t("manageAccounts")}
              </button>
            )}
            {isRealAccount && (
              <button
                type="button"
                onClick={() => { setOpen(false); setShowPassword(true); }}
                className="flex w-full items-center gap-2 rounded-lg px-2.5 py-2 text-xs text-foreground hover:bg-hover-bg transition-colors"
              >
                <KeyRound className="w-3.5 h-3.5 text-text-muted" />
                {t("changePassword")}
              </button>
            )}
            <button
              type="button"
              onClick={() => { setOpen(false); void logoutAppAccess(); }}
              className="flex w-full items-center gap-2 rounded-lg px-2.5 py-2 text-xs text-status-failed-fg hover:bg-status-failed-bg transition-colors"
            >
              <LogOut className="w-3.5 h-3.5" />
              {t("signOut")}
            </button>
          </div>
        )}
      </div>

      {showAccounts && (
        <AccountManagerModal currentUsername={user.username} onClose={() => setShowAccounts(false)} />
      )}
      {showPassword && (
        <ChangePasswordModal onClose={() => setShowPassword(false)} />
      )}
    </>
  );
}
