"use client";

import { FormEvent, useCallback, useEffect, useState } from "react";
import { KeyRound, Shield, Trash2, UserCheck, UserPlus, UserX, X } from "lucide-react";
import { useTranslations } from "next-intl";
import {
  AppAccessError,
  changeOwnPassword,
  createAuthUser,
  deleteAuthUser,
  listAuthUsers,
  updateAuthUser,
  type AppAccessUserRecord,
} from "@/lib/appAccess";

export function AccountManagerModal({
  currentUsername,
  onClose,
}: {
  currentUsername: string;
  onClose: () => void;
}) {
  const t = useTranslations("appAccess.accounts");
  const [users, setUsers] = useState<AppAccessUserRecord[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [newUsername, setNewUsername] = useState("");
  const [newDisplayName, setNewDisplayName] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [newRole, setNewRole] = useState<"member" | "admin">("member");
  const [creating, setCreating] = useState(false);

  const [resetTarget, setResetTarget] = useState<string | null>(null);
  const [resetPassword, setResetPassword] = useState("");

  const refresh = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      setUsers(await listAuthUsers());
    } catch (err) {
      setError(err instanceof AppAccessError ? err.message : t("loadFailed"));
    } finally {
      setLoading(false);
    }
  }, [t]);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  const handleCreate = async (event: FormEvent) => {
    event.preventDefault();
    setCreating(true);
    setError(null);
    setNotice(null);
    try {
      await createAuthUser({
        username: newUsername.trim(),
        display_name: newDisplayName.trim() || undefined,
        password: newPassword,
        role: newRole,
      });
      setNewUsername("");
      setNewDisplayName("");
      setNewPassword("");
      setNewRole("member");
      setNotice(t("created"));
      await refresh();
    } catch (err) {
      setError(err instanceof AppAccessError ? err.message : t("createFailed"));
    } finally {
      setCreating(false);
    }
  };

  const handleToggleDisabled = async (user: AppAccessUserRecord) => {
    setError(null);
    setNotice(null);
    try {
      await updateAuthUser(user.username, { disabled: !user.disabled });
      await refresh();
    } catch (err) {
      setError(err instanceof AppAccessError ? err.message : t("updateFailed"));
    }
  };

  const handleResetPassword = async (username: string) => {
    if (!resetPassword) return;
    setError(null);
    setNotice(null);
    try {
      await updateAuthUser(username, { password: resetPassword });
      setResetTarget(null);
      setResetPassword("");
      setNotice(t("passwordReset"));
      await refresh();
    } catch (err) {
      setError(err instanceof AppAccessError ? err.message : t("updateFailed"));
    }
  };

  const handleDelete = async (username: string) => {
    setError(null);
    setNotice(null);
    try {
      await deleteAuthUser(username);
      setNotice(t("deleted"));
      await refresh();
    } catch (err) {
      setError(err instanceof AppAccessError ? err.message : t("deleteFailed"));
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4 backdrop-blur-sm">
      <div className="w-full max-w-2xl rounded-2xl border border-glass-border bg-elevated shadow-2xl overflow-hidden">
        <div className="flex items-center justify-between border-b border-glass-border px-5 py-4">
          <div className="flex items-center gap-2">
            <Shield className="w-4 h-4 text-primary" />
            <h2 className="text-base font-semibold text-foreground">{t("title")}</h2>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg p-1.5 text-text-muted hover:bg-hover-bg hover:text-foreground transition-colors"
            aria-label={t("close")}
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <div className="max-h-[75vh] overflow-y-auto p-5 space-y-5">
          {error ? (
            <div role="alert" className="rounded-xl border border-status-failed-border bg-status-failed-bg px-3 py-2 text-xs text-status-failed-fg">
              {error}
            </div>
          ) : null}
          {notice ? (
            <div className="rounded-xl border border-status-completed-border bg-status-completed-bg px-3 py-2 text-xs text-status-completed-fg">
              {notice}
            </div>
          ) : null}

          <form onSubmit={handleCreate} className="rounded-xl border border-border-subtle bg-surface-inset p-4 space-y-3">
            <div className="flex items-center gap-1.5 text-xs font-semibold text-foreground">
              <UserPlus className="w-3.5 h-3.5 text-primary" />
              {t("createTitle")}
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <input
                type="text"
                required
                value={newUsername}
                onChange={e => setNewUsername(e.target.value)}
                placeholder={t("usernamePlaceholder")}
                className="rounded-lg border border-border bg-surface px-3 py-2 text-xs text-foreground outline-none focus:border-primary"
              />
              <input
                type="text"
                value={newDisplayName}
                onChange={e => setNewDisplayName(e.target.value)}
                placeholder={t("displayNamePlaceholder")}
                className="rounded-lg border border-border bg-surface px-3 py-2 text-xs text-foreground outline-none focus:border-primary"
              />
              <input
                type="password"
                required
                minLength={8}
                value={newPassword}
                onChange={e => setNewPassword(e.target.value)}
                placeholder={t("passwordPlaceholder")}
                className="rounded-lg border border-border bg-surface px-3 py-2 text-xs text-foreground outline-none focus:border-primary"
              />
              <div className="flex gap-2">
                <select
                  value={newRole}
                  onChange={e => setNewRole(e.target.value === "admin" ? "admin" : "member")}
                  className="flex-1 rounded-lg border border-border bg-surface px-3 py-2 text-xs text-foreground outline-none focus:border-primary"
                >
                  <option value="member">{t("roleMember")}</option>
                  <option value="admin">{t("roleAdmin")}</option>
                </select>
                <button
                  type="submit"
                  disabled={creating || !newUsername.trim() || newPassword.length < 8}
                  className="rounded-lg bg-primary px-3.5 py-2 text-xs font-semibold text-on-accent hover:bg-primary-hover disabled:opacity-50 transition-colors"
                >
                  {creating ? t("creating") : t("createBtn")}
                </button>
              </div>
            </div>
          </form>

          <div className="space-y-2">
            <div className="text-xs font-mono uppercase tracking-wider text-text-muted">
              {t("listTitle")} ({users.length})
            </div>
            {loading ? (
              <p className="text-xs text-text-muted">{t("loading")}</p>
            ) : users.length === 0 ? (
              <p className="text-xs text-text-muted">{t("empty")}</p>
            ) : (
              <ul className="space-y-2">
                {users.map((u) => (
                  <li key={u.username} className="rounded-xl border border-border-subtle bg-surface/60 px-3.5 py-3 space-y-2">
                    <div className="flex flex-wrap items-center gap-2">
                      <div className="min-w-0 flex-1">
                        <div className="flex items-center gap-2">
                          <span className="text-sm font-medium text-foreground truncate">{u.display_name}</span>
                          <span className="font-mono text-[0.625rem] text-text-muted">@{u.username}</span>
                          <span className={`rounded px-1.5 py-0.5 font-mono text-[0.5625rem] uppercase ${
                            u.role === "admin"
                              ? "bg-primary/15 text-primary border border-primary/30"
                              : "bg-elevated text-text-muted border border-border-subtle"
                          }`}>
                            {u.role === "admin" ? t("roleAdmin") : t("roleMember")}
                          </span>
                          <span className={`rounded px-1.5 py-0.5 font-mono text-[0.5625rem] ${
                            u.disabled
                              ? "bg-status-failed-bg text-status-failed-fg border border-status-failed-border"
                              : "bg-status-completed-bg text-status-completed-fg border border-status-completed-border"
                          }`}>
                            {u.disabled ? t("statusDisabled") : t("statusActive")}
                          </span>
                        </div>
                      </div>
                      <div className="flex items-center gap-1.5 shrink-0">
                        <button
                          type="button"
                          onClick={() => {
                            setResetTarget(resetTarget === u.username ? null : u.username);
                            setResetPassword("");
                          }}
                          className="inline-flex items-center gap-1 rounded-md border border-border px-2 py-1 text-[0.6875rem] text-text-secondary hover:border-primary hover:text-primary transition-colors"
                          title={t("resetPassword")}
                        >
                          <KeyRound className="w-3 h-3" />
                          {t("resetPassword")}
                        </button>
                        <button
                          type="button"
                          onClick={() => void handleToggleDisabled(u)}
                          className="inline-flex items-center gap-1 rounded-md border border-border px-2 py-1 text-[0.6875rem] text-text-secondary hover:border-foreground/40 hover:text-foreground transition-colors"
                        >
                          {u.disabled ? <UserCheck className="w-3 h-3" /> : <UserX className="w-3 h-3" />}
                          {u.disabled ? t("enable") : t("disable")}
                        </button>
                        {u.username !== currentUsername && (
                          <button
                            type="button"
                            onClick={() => void handleDelete(u.username)}
                            className="inline-flex items-center gap-1 rounded-md border border-status-failed-border px-2 py-1 text-[0.6875rem] text-status-failed-fg hover:bg-status-failed-bg transition-colors"
                            title={t("delete")}
                          >
                            <Trash2 className="w-3 h-3" />
                          </button>
                        )}
                      </div>
                    </div>

                    {resetTarget === u.username && (
                      <div className="flex items-center gap-2 pt-1">
                        <input
                          type="password"
                          minLength={8}
                          value={resetPassword}
                          onChange={e => setResetPassword(e.target.value)}
                          placeholder={t("newPasswordPlaceholder")}
                          className="flex-1 rounded-lg border border-border bg-surface px-3 py-1.5 text-xs text-foreground outline-none focus:border-primary"
                        />
                        <button
                          type="button"
                          disabled={resetPassword.length < 8}
                          onClick={() => void handleResetPassword(u.username)}
                          className="rounded-lg bg-primary px-3 py-1.5 text-xs font-medium text-on-accent disabled:opacity-50"
                        >
                          {t("confirm")}
                        </button>
                      </div>
                    )}
                  </li>
                ))}
              </ul>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}

export function ChangePasswordModal({ onClose }: { onClose: () => void }) {
  const t = useTranslations("appAccess.passwordModal");
  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState(false);

  const handleSubmit = async (event: FormEvent) => {
    event.preventDefault();
    setSaving(true);
    setError(null);
    try {
      await changeOwnPassword(currentPassword, newPassword);
      setDone(true);
      setCurrentPassword("");
      setNewPassword("");
    } catch (err) {
      setError(err instanceof AppAccessError ? err.message : t("failed"));
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4 backdrop-blur-sm">
      <div className="w-full max-w-sm rounded-2xl border border-glass-border bg-elevated shadow-2xl overflow-hidden">
        <div className="flex items-center justify-between border-b border-glass-border px-5 py-4">
          <div className="flex items-center gap-2">
            <KeyRound className="w-4 h-4 text-primary" />
            <h2 className="text-base font-semibold text-foreground">{t("title")}</h2>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg p-1.5 text-text-muted hover:bg-hover-bg hover:text-foreground transition-colors"
            aria-label={t("close")}
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <form onSubmit={handleSubmit} className="p-5 space-y-3">
          {error ? (
            <div role="alert" className="rounded-xl border border-status-failed-border bg-status-failed-bg px-3 py-2 text-xs text-status-failed-fg">
              {error}
            </div>
          ) : null}
          {done ? (
            <div className="rounded-xl border border-status-completed-border bg-status-completed-bg px-3 py-2 text-xs text-status-completed-fg">
              {t("success")}
            </div>
          ) : null}
          <input
            type="password"
            required
            value={currentPassword}
            onChange={e => setCurrentPassword(e.target.value)}
            placeholder={t("currentPlaceholder")}
            className="w-full rounded-lg border border-border bg-surface px-3 py-2.5 text-xs text-foreground outline-none focus:border-primary"
          />
          <input
            type="password"
            required
            minLength={8}
            value={newPassword}
            onChange={e => setNewPassword(e.target.value)}
            placeholder={t("newPlaceholder")}
            className="w-full rounded-lg border border-border bg-surface px-3 py-2.5 text-xs text-foreground outline-none focus:border-primary"
          />
          <button
            type="submit"
            disabled={saving || !currentPassword || newPassword.length < 8}
            className="w-full rounded-xl bg-primary px-4 py-2.5 text-xs font-semibold text-on-accent hover:bg-primary-hover disabled:opacity-50 transition-colors"
          >
            {saving ? t("saving") : t("save")}
          </button>
        </form>
      </div>
    </div>
  );
}
