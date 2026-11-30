"use client";

import { useCallback, useEffect, useState } from "react";
import { Brain, Plus, Shield, Trash2, UserCheck, Users, UserX } from "lucide-react";
import {
  createMemory,
  deleteMemory,
  fetchAdminUsers,
  fetchMemories,
  toggleAdminUser,
  updateMe,
} from "@/lib/api";
import type { MemoryRecord, UserAdminSummary, UserRecord } from "@/lib/types";

interface MemoryAndUsersViewProps {
  user: UserRecord | null;
  onOpenAuth: () => void;
  onUserUpdated: (user: UserRecord) => void;
  onDataChanged: () => void;
}

const CATEGORY_LABELS: Record<string, string> = {
  specialty: "科室方向",
  clinical_focus: "临床关注",
  preference: "检索偏好",
  fact: "个人背景",
};

export function MemoryAndUsersView({
  user,
  onOpenAuth,
  onUserUpdated,
  onDataChanged,
}: MemoryAndUsersViewProps) {
  const [memories, setMemories] = useState<MemoryRecord[]>([]);
  const [newMemory, setNewMemory] = useState("");
  const [category, setCategory] = useState("preference");
  const [displayName, setDisplayName] = useState(user?.display_name || "");
  const [specialty, setSpecialty] = useState(user?.specialty || "");
  const [profileNotice, setProfileNotice] = useState("");
  const [adminUsers, setAdminUsers] = useState<UserAdminSummary[]>([]);

  useEffect(() => {
    setDisplayName(user?.display_name || "");
    setSpecialty(user?.specialty || "");
  }, [user]);

  const loadData = useCallback(async () => {
    if (!user) return;
    const mems = await fetchMemories();
    setMemories(mems);
    if (user.role === "admin") {
      try {
        const list = await fetchAdminUsers();
        setAdminUsers(list);
      } catch {
        // ignore
      }
    }
  }, [user]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const handleAddMemory = async () => {
    const clean = newMemory.trim();
    if (!clean) return;
    await createMemory(clean, category);
    setNewMemory("");
    await loadData();
    onDataChanged();
  };

  const handleDeleteMemory = async (id: string) => {
    await deleteMemory(id);
    await loadData();
    onDataChanged();
  };

  const handleSaveProfile = async () => {
    const updated = await updateMe({ display_name: displayName, specialty });
    onUserUpdated(updated);
    setProfileNotice("个人资料已更新");
    setTimeout(() => setProfileNotice(""), 2500);
  };

  const handleToggleUser = async (target: UserAdminSummary) => {
    await toggleAdminUser(target.id, !target.is_active);
    await loadData();
  };

  if (!user) {
    return (
      <div className="flex h-screen flex-1 flex-col items-center justify-center bg-scira-bg px-6 text-center dark:bg-scira-darkBg">
        <div className="max-w-sm rounded-2xl border border-scira-border bg-white p-8 shadow-sm dark:border-scira-darkBorder dark:bg-scira-darkCard">
          <Brain className="mx-auto mb-3 h-8 w-8 text-scira-espresso dark:text-amber-300" />
          <h2 className="text-base font-semibold text-scira-ink dark:text-white">
            登录后开启专属医生记忆与会话隔离
          </h2>
          <p className="mt-2 text-xs leading-relaxed text-scira-muted dark:text-stone-400">
            每个账号拥有独立的长期记忆、历史多轮会话、个人文献收藏，彻底隔离不串号。
          </p>
          <button
            onClick={onOpenAuth}
            className="mt-5 w-full rounded-full bg-scira-espresso py-2 text-xs font-medium text-white transition hover:bg-scira-espressoHover"
          >
            立即登录 / 注册
          </button>
        </div>
      </div>
    );
  }

  return (
    <div className="flex h-screen min-w-0 flex-1 flex-col bg-scira-bg dark:bg-scira-darkBg">
      <header className="flex h-12 items-center justify-between border-b border-scira-border/70 px-6 dark:border-scira-darkBorder">
        <div className="flex items-center gap-2">
          <Brain className="h-4 w-4 text-scira-espresso dark:text-amber-300" />
          <h1 className="text-sm font-medium text-scira-ink dark:text-white">
            个人长期记忆与账号管理
          </h1>
          <span className="rounded-full bg-scira-sidebar px-2 py-0.5 font-mono text-[11px] text-scira-muted dark:bg-white/[0.08] dark:text-stone-300">
            {user.email}
          </span>
        </div>
      </header>

      <div className="flex-1 overflow-y-auto px-6 py-6">
        <div className="mx-auto max-w-4xl space-y-6">
          {/* Profile Card */}
          <section className="rounded-2xl border border-scira-border bg-white p-5 dark:border-scira-darkBorder dark:bg-scira-darkCard">
            <div className="mb-3 flex items-center justify-between">
              <h2 className="text-sm font-semibold text-scira-ink dark:text-white">医生资料</h2>
              {user.role === "admin" && (
                <span className="inline-flex items-center gap-1 rounded-full bg-scira-amberBg px-2.5 py-0.5 text-[11px] font-medium text-scira-amberText dark:bg-amber-500/20 dark:text-amber-300">
                  <Shield className="h-3 w-3" />
                  平台管理员
                </span>
              )}
            </div>
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <input
                value={displayName}
                onChange={(e) => setDisplayName(e.target.value)}
                placeholder="姓名 / 称呼"
                className="rounded-xl border border-scira-border bg-scira-bg px-3.5 py-2 text-xs text-scira-ink focus:outline-none dark:border-scira-darkBorder dark:bg-scira-darkBg dark:text-white"
              />
              <input
                value={specialty}
                onChange={(e) => setSpecialty(e.target.value)}
                placeholder="主攻科室（如：急诊/ICU）"
                className="rounded-xl border border-scira-border bg-scira-bg px-3.5 py-2 text-xs text-scira-ink focus:outline-none dark:border-scira-darkBorder dark:bg-scira-darkBg dark:text-white"
              />
            </div>
            <div className="mt-3 flex items-center gap-3">
              <button
                onClick={() => void handleSaveProfile()}
                className="rounded-full bg-scira-espresso px-4 py-1.5 text-xs font-medium text-white hover:bg-scira-espressoHover"
              >
                保存资料
              </button>
              {profileNotice && (
                <span className="text-xs text-emerald-600 dark:text-emerald-400">
                  {profileNotice}
                </span>
              )}
            </div>
          </section>

          {/* Long-Term Memory Section */}
          <section className="rounded-2xl border border-scira-border bg-white p-5 dark:border-scira-darkBorder dark:bg-scira-darkCard">
            <div className="mb-1 flex items-center justify-between">
              <h2 className="text-sm font-semibold text-scira-ink dark:text-white">
                我的长期记忆 ({memories.length})
              </h2>
              <span className="text-[11px] text-scira-muted dark:text-stone-400">
                仅对你本人生效 · 对话中提到个人偏好也会自动沉淀
              </span>
            </div>

            <div className="mt-3 flex flex-wrap gap-2">
              <select
                value={category}
                onChange={(e) => setCategory(e.target.value)}
                className="rounded-full border border-scira-border bg-scira-bg px-3 py-1.5 text-xs text-scira-ink dark:border-scira-darkBorder dark:bg-scira-darkBg dark:text-white"
              >
                <option value="preference">检索偏好</option>
                <option value="specialty">科室方向</option>
                <option value="clinical_focus">临床关注</option>
                <option value="fact">个人背景</option>
              </select>
              <input
                value={newMemory}
                onChange={(e) => setNewMemory(e.target.value)}
                onKeyDown={(e) => e.key === "Enter" && void handleAddMemory()}
                placeholder="添加一条记忆，例如：优先展示近3年 NEJM/Lancet/ICM 的多中心 RCT..."
                className="min-w-[240px] flex-1 rounded-full border border-scira-border bg-scira-bg px-3.5 py-1.5 text-xs text-scira-ink focus:outline-none dark:border-scira-darkBorder dark:bg-scira-darkBg dark:text-white"
              />
              <button
                onClick={() => void handleAddMemory()}
                disabled={!newMemory.trim()}
                className="inline-flex items-center gap-1 rounded-full bg-scira-ink px-3.5 py-1.5 text-xs font-medium text-white disabled:opacity-40 dark:bg-white dark:text-scira-ink"
              >
                <Plus className="h-3.5 w-3.5" />
                添加记忆
              </button>
            </div>

            <div className="mt-4 space-y-2">
              {memories.length === 0 ? (
                <div className="rounded-xl border border-dashed border-scira-border py-8 text-center text-xs text-scira-muted dark:border-scira-darkBorder">
                  暂无长期记忆，你可以在上方手动添加，或在对话中说「我平时主要看脓毒症」自动沉淀。
                </div>
              ) : (
                memories.map((m) => (
                  <div
                    key={m.id}
                    className="flex items-center justify-between gap-3 rounded-xl border border-scira-border/80 bg-scira-bg px-3.5 py-2.5 dark:border-scira-darkBorder dark:bg-scira-darkBg"
                  >
                    <div className="flex flex-wrap items-center gap-2 text-xs">
                      <span className="rounded-full bg-scira-amberBg px-2 py-0.5 text-[10px] font-medium text-scira-amberText dark:bg-amber-500/20 dark:text-amber-300">
                        {CATEGORY_LABELS[m.category] || m.category}
                      </span>
                      <span className="text-scira-ink dark:text-stone-200">{m.content}</span>
                      <span className="text-[10px] text-scira-muted">
                        ({m.source === "auto" ? "对话自动记住" : "手动设置"})
                      </span>
                    </div>
                    <button
                      onClick={() => void handleDeleteMemory(m.id)}
                      className="rounded p-1 text-scira-muted hover:text-red-500"
                      title="删除记忆"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  </div>
                ))
              )}
            </div>
          </section>

          {/* Admin User Management Panel */}
          {user.role === "admin" && (
            <section className="rounded-2xl border border-scira-border bg-white p-5 dark:border-scira-darkBorder dark:bg-scira-darkCard">
              <div className="mb-3 flex items-center gap-2">
                <Users className="h-4 w-4 text-scira-espresso dark:text-amber-300" />
                <h2 className="text-sm font-semibold text-scira-ink dark:text-white">
                  平台用户管理 ({adminUsers.length})
                </h2>
              </div>
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead>
                    <tr className="border-b border-scira-border text-scira-muted dark:border-scira-darkBorder">
                      <th className="py-2 pr-3 font-medium">用户</th>
                      <th className="py-2 pr-3 font-medium">科室</th>
                      <th className="py-2 pr-3 font-medium">角色</th>
                      <th className="py-2 pr-3 font-medium">会话 / 记忆 / 收藏</th>
                      <th className="py-2 font-medium">状态</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-scira-border/60 dark:divide-scira-darkBorder">
                    {adminUsers.map((u) => (
                      <tr key={u.id}>
                        <td className="py-2.5 pr-3">
                          <div className="font-medium text-scira-ink dark:text-white">
                            {u.display_name}
                          </div>
                          <div className="font-mono text-[10px] text-scira-muted">{u.email}</div>
                        </td>
                        <td className="py-2.5 pr-3 text-scira-muted">{u.specialty || "-"}</td>
                        <td className="py-2.5 pr-3 font-mono text-[11px]">{u.role}</td>
                        <td className="py-2.5 pr-3 font-mono text-[11px] text-scira-muted">
                          {u.conversation_count} / {u.memory_count} / {u.bookmark_count}
                        </td>
                        <td className="py-2.5">
                          {u.id === user.id ? (
                            <span className="text-[11px] text-emerald-600">当前账号</span>
                          ) : (
                            <button
                              onClick={() => void handleToggleUser(u)}
                              className={`inline-flex items-center gap-1 rounded-full px-2.5 py-1 text-[11px] font-medium ${
                                u.is_active
                                  ? "bg-emerald-50 text-emerald-700 hover:bg-red-50 hover:text-red-600"
                                  : "bg-red-50 text-red-600 hover:bg-emerald-50 hover:text-emerald-700"
                              }`}
                            >
                              {u.is_active ? (
                                <>
                                  <UserCheck className="h-3 w-3" /> 正常 (点击禁用)
                                </>
                              ) : (
                                <>
                                  <UserX className="h-3 w-3" /> 已禁用 (点击启用)
                                </>
                              )}
                            </button>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>
          )}
        </div>
      </div>
    </div>
  );
}
