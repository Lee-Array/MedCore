"use client";

import { useState } from "react";
import { Loader2, Sparkles, X } from "lucide-react";
import { loginUser, registerUser } from "@/lib/api";
import type { UserRecord } from "@/lib/types";

interface AuthModalProps {
  open: boolean;
  onClose: () => void;
  onSuccess: (user: UserRecord) => void;
}

export function AuthModal({ open, onClose, onSuccess }: AuthModalProps) {
  const [mode, setMode] = useState<"login" | "register">("login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [displayName, setDisplayName] = useState("");
  const [specialty, setSpecialty] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  if (!open) return null;

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError("");
    setLoading(true);
    try {
      const res =
        mode === "login"
          ? await loginUser({ email, password })
          : await registerUser({
              email,
              password,
              display_name: displayName,
              specialty,
            });
      onSuccess(res.user);
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : "操作失败，请重试");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4 backdrop-blur-[2px]">
      <div className="w-full max-w-md rounded-2xl border border-scira-border bg-white p-6 shadow-2xl dark:border-scira-darkBorder dark:bg-scira-darkCard">
        <div className="mb-5 flex items-center justify-between">
          <div className="flex items-center gap-2 text-lg font-medium text-scira-ink dark:text-white">
            <Sparkles className="h-4 w-4 text-scira-espresso dark:text-amber-300" />
            <span>{mode === "login" ? "登录 medcore" : "注册医生账号"}</span>
          </div>
          <button
            onClick={onClose}
            className="rounded-lg p-1 text-scira-muted hover:bg-scira-sidebar dark:text-stone-400"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {/* Mode Switch */}
        <div className="mb-5 grid grid-cols-2 rounded-full bg-scira-sidebar p-1 text-xs font-medium dark:bg-white/[0.06]">
          <button
            type="button"
            onClick={() => {
              setMode("login");
              setError("");
            }}
            className={`rounded-full py-1.5 transition ${
              mode === "login"
                ? "bg-white text-scira-ink shadow-sm dark:bg-scira-darkBg dark:text-white"
                : "text-scira-muted dark:text-stone-400"
            }`}
          >
            账号登录
          </button>
          <button
            type="button"
            onClick={() => {
              setMode("register");
              setError("");
            }}
            className={`rounded-full py-1.5 transition ${
              mode === "register"
                ? "bg-white text-scira-ink shadow-sm dark:bg-scira-darkBg dark:text-white"
                : "text-scira-muted dark:text-stone-400"
            }`}
          >
            新用户注册
          </button>
        </div>

        <form onSubmit={handleSubmit} className="space-y-3.5">
          <div>
            <label className="mb-1 block text-xs font-medium text-scira-muted dark:text-stone-400">
              邮箱
            </label>
            <input
              type="email"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="doctor@hospital.com"
              className="w-full rounded-xl border border-scira-border bg-scira-bg px-3.5 py-2 text-sm text-scira-ink focus:border-scira-espresso focus:outline-none dark:border-scira-darkBorder dark:bg-scira-darkBg dark:text-white"
            />
          </div>

          <div>
            <label className="mb-1 block text-xs font-medium text-scira-muted dark:text-stone-400">
              密码（至少 6 位）
            </label>
            <input
              type="password"
              required
              minLength={6}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="••••••"
              className="w-full rounded-xl border border-scira-border bg-scira-bg px-3.5 py-2 text-sm text-scira-ink focus:border-scira-espresso focus:outline-none dark:border-scira-darkBorder dark:bg-scira-darkBg dark:text-white"
            />
          </div>

          {mode === "register" && (
            <>
              <div>
                <label className="mb-1 block text-xs font-medium text-scira-muted dark:text-stone-400">
                  姓名 / 称呼
                </label>
                <input
                  type="text"
                  value={displayName}
                  onChange={(e) => setDisplayName(e.target.value)}
                  placeholder="例如：王医生"
                  className="w-full rounded-xl border border-scira-border bg-scira-bg px-3.5 py-2 text-sm text-scira-ink focus:border-scira-espresso focus:outline-none dark:border-scira-darkBorder dark:bg-scira-darkBg dark:text-white"
                />
              </div>

              <div>
                <label className="mb-1 block text-xs font-medium text-scira-muted dark:text-stone-400">
                  主攻临床科室（可选，自动写入个人长期记忆）
                </label>
                <input
                  type="text"
                  value={specialty}
                  onChange={(e) => setSpecialty(e.target.value)}
                  placeholder="例如：急诊医学 / ICU 重症 / 心内科"
                  className="w-full rounded-xl border border-scira-border bg-scira-bg px-3.5 py-2 text-sm text-scira-ink focus:border-scira-espresso focus:outline-none dark:border-scira-darkBorder dark:bg-scira-darkBg dark:text-white"
                />
              </div>
            </>
          )}

          {error && (
            <div className="rounded-xl bg-red-50 px-3 py-2 text-xs text-red-600 dark:bg-red-500/15 dark:text-red-300">
              {error}
            </div>
          )}

          <button
            type="submit"
            disabled={loading}
            className="mt-2 flex w-full items-center justify-center gap-2 rounded-full bg-scira-espresso py-2.5 text-sm font-medium text-white transition hover:bg-scira-espressoHover disabled:opacity-50"
          >
            {loading && <Loader2 className="h-4 w-4 animate-spin" />}
            {mode === "login" ? "登录" : "创建账号并进入"}
          </button>

          {mode === "register" && (
            <p className="text-center text-[11px] text-scira-muted dark:text-stone-500">
              首个注册账号将自动成为平台管理员，可在个人中心管理所有用户。
            </p>
          )}
        </form>
      </div>
    </div>
  );
}
