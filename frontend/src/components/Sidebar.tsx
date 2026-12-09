import {
  Archive,
  Briefcase,
  LogOut,
  MessageSquare,
  Plus,
  Trash2,
  X,
} from 'lucide-react';
import type { SessionSummary, User } from '../types';
import { BrandMark } from './BrandMark';

export type WorkspaceTab = 'chat' | 'trips';

interface SidebarProps {
  user: User;
  activeTab: WorkspaceTab;
  onSelectTab: (tab: WorkspaceTab) => void;
  sessions: SessionSummary[];
  activeSessionId: string | null;
  tripsCount: number;
  onNewSession: () => void;
  onSelectSession: (sessionId: string) => void;
  onDeleteSession: (sessionId: string) => void;
  onArchiveSession: (sessionId: string) => void;
  onLogout: () => void;
  mobileOpen: boolean;
  onCloseMobile: () => void;
}

function formatRelativeTime(iso: string): string {
  if (!iso) return '';
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return '';
  const now = new Date();
  const diffMs = now.getTime() - date.getTime();
  const diffMin = Math.floor(diffMs / 60000);
  if (diffMin < 1) return '刚刚';
  if (diffMin < 60) return `${diffMin} 分钟前`;
  const diffHours = Math.floor(diffMin / 60);
  if (diffHours < 24 && now.getDate() === date.getDate()) {
    return date.toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit' });
  }
  return `${date.getMonth() + 1}月${date.getDate()}日`;
}

export function Sidebar({
  user,
  activeTab,
  onSelectTab,
  sessions,
  activeSessionId,
  tripsCount,
  onNewSession,
  onSelectSession,
  onDeleteSession,
  onArchiveSession,
  onLogout,
  mobileOpen,
  onCloseMobile,
}: SidebarProps) {
  const sidebarBody = (
    <div className="h-full flex flex-col bg-[#F8FAFC] border-r border-[#E6ECF4]">
      {/* Brand + mobile close */}
      <div className="h-16 px-4 flex items-center justify-between shrink-0">
        <div className="flex items-center gap-2.5">
          <BrandMark size={26} />
          <span className="text-[19px] font-bold tracking-[-0.03em] text-[#0F172A]">
            MORA
          </span>
        </div>
        <button
          type="button"
          onClick={onCloseMobile}
          aria-label="关闭导航栏"
          className="lg:hidden p-1.5 rounded-lg text-[#475569] hover:bg-[#E2E8F0] cursor-pointer"
        >
          <X className="w-5 h-5" />
        </button>
      </div>

      {/* Crisp lightweight new-chat button */}
      <div className="px-3 pb-3 shrink-0">
        <button
          type="button"
          onClick={() => {
            onNewSession();
            onCloseMobile();
          }}
          className="interactive-surface w-full h-10 px-3.5 rounded-xl bg-white border border-[#DBE3EF] hover:border-[#93C5FD] hover:bg-[#F8FAFC] text-[#0F172A] text-[15px] font-medium flex items-center justify-center gap-2 shadow-[0_1px_2px_rgba(15,23,42,0.04)] cursor-pointer"
        >
          <Plus className="w-4 h-4 text-[#2563EB]" />
          <span>发起新对话</span>
        </button>
      </div>

      {/* Primary navigation */}
      <nav aria-label="主导航" className="px-3 space-y-1 shrink-0">
        <button
          type="button"
          onClick={() => {
            onSelectTab('chat');
            onCloseMobile();
          }}
          className={`interactive-surface w-full h-10 px-3 rounded-xl flex items-center justify-between text-[15px] cursor-pointer ${
            activeTab === 'chat'
              ? 'bg-[#EFF6FF] text-[#1D4ED8] font-semibold'
              : 'text-[#475569] hover:bg-[#EEF2F7] hover:text-[#0F172A]'
          }`}
        >
          <span className="flex items-center gap-2.5">
            <MessageSquare className="w-4 h-4" />
            <span>旅行助手</span>
          </span>
        </button>

        <button
          type="button"
          onClick={() => {
            onSelectTab('trips');
            onCloseMobile();
          }}
          className={`interactive-surface w-full h-10 px-3 rounded-xl flex items-center justify-between text-[15px] cursor-pointer ${
            activeTab === 'trips'
              ? 'bg-[#EFF6FF] text-[#1D4ED8] font-semibold'
              : 'text-[#475569] hover:bg-[#EEF2F7] hover:text-[#0F172A]'
          }`}
        >
          <span className="flex items-center gap-2.5">
            <Briefcase className="w-4 h-4" />
            <span>我的行程</span>
          </span>
          <span
            className={`tabular text-[13px] font-medium ${
              activeTab === 'trips' ? 'text-[#2563EB]' : 'text-[#64748B]'
            }`}
          >
            {tripsCount}
          </span>
        </button>
      </nav>

      {/* Session history */}
      <div className="mt-5 px-4 pb-2 flex items-center justify-between shrink-0">
        <span className="text-[13px] font-medium text-[#64748B]">历史对话</span>
      </div>

      <div className="flex-1 overflow-y-auto px-3 pb-4 space-y-1">
        {sessions.length === 0 ? (
          <p className="px-3 py-4 text-[13px] text-[#64748B]">
            暂无历史对话，随时可以发起新咨询。
          </p>
        ) : (
          sessions.map((item) => {
            const isSelected = activeTab === 'chat' && item.session_id === activeSessionId;
            return (
              <div
                key={item.session_id}
                className={`group interactive-surface rounded-xl px-3 py-2.5 flex items-center justify-between gap-2 ${
                  isSelected
                    ? 'bg-white border border-[#E6ECF4] text-[#0F172A] shadow-[0_1px_2px_rgba(15,23,42,0.03)]'
                    : 'text-[#475569] hover:bg-[#EEF2F7] hover:text-[#0F172A]'
                }`}
              >
                <button
                  type="button"
                  onClick={() => {
                    onSelectSession(item.session_id);
                    onCloseMobile();
                  }}
                  className="min-w-0 flex-1 text-left cursor-pointer"
                >
                  <div className="text-[15px] font-medium truncate text-[#0F172A]">
                    {item.title}
                  </div>
                  <div className="mt-0.5 flex items-center gap-1.5 text-[13px] text-[#64748B] tabular">
                    <span>{formatRelativeTime(item.updated_at)}</span>
                    {item.has_pending_action && (
                      <span className="text-[#2563EB] font-medium">· 待确认</span>
                    )}
                    {item.archived && <span>· 已归档</span>}
                  </div>
                </button>

                <div className="flex items-center gap-0.5 opacity-0 group-hover:opacity-100 focus-within:opacity-100 transition-opacity duration-150 shrink-0">
                  {!item.archived && item.message_count > 0 && (
                    <button
                      type="button"
                      title="归档到长期记忆"
                      aria-label="归档该对话"
                      onClick={(e) => {
                        e.stopPropagation();
                        onArchiveSession(item.session_id);
                      }}
                      className="p-1.5 rounded-lg text-[#64748B] hover:bg-[#E2E8F0] hover:text-[#0F172A] cursor-pointer"
                    >
                      <Archive className="w-3.5 h-3.5" />
                    </button>
                  )}
                  <button
                    type="button"
                    title="删除对话"
                    aria-label="删除该对话"
                    onClick={(e) => {
                      e.stopPropagation();
                      onDeleteSession(item.session_id);
                    }}
                    className="p-1.5 rounded-lg text-[#64748B] hover:bg-[#FFF1F2] hover:text-[#BE123C] cursor-pointer"
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                  </button>
                </div>
              </div>
            );
          })
        )}
      </div>

      {/* Authenticated user footer */}
      <div className="p-3 border-t border-[#E6ECF4] shrink-0">
        <div className="px-2 py-2 flex items-center justify-between gap-2">
          <div className="flex items-center gap-2.5 min-w-0">
            <span
              className="w-9 h-9 rounded-full shrink-0 flex items-center justify-center text-white text-[13px] font-semibold"
              style={{ backgroundColor: user.avatar_color }}
            >
              {user.display_name.slice(0, 1)}
            </span>
            <div className="min-w-0">
              <div className="text-[15px] font-medium text-[#0F172A] truncate">
                {user.display_name}
              </div>
              <div className="text-[13px] text-[#64748B] tabular truncate">
                旅客号 {user.passenger_id}
              </div>
            </div>
          </div>

          <button
            type="button"
            onClick={onLogout}
            title="退出登录"
            aria-label="退出登录"
            className="interactive-surface p-2 rounded-lg text-[#64748B] hover:bg-[#E2E8F0] hover:text-[#0F172A] cursor-pointer shrink-0"
          >
            <LogOut className="w-4 h-4" />
          </button>
        </div>
      </div>
    </div>
  );

  return (
    <>
      {/* Desktop rail */}
      <aside className="hidden lg:block w-[272px] shrink-0 h-full">
        {sidebarBody}
      </aside>

      {/* Mobile slide-over drawer */}
      {mobileOpen && (
        <div className="lg:hidden fixed inset-0 z-50 flex">
          <div
            className="fixed inset-0 bg-[#0F172A]/25"
            onClick={onCloseMobile}
            aria-hidden="true"
          />
          <aside className="relative z-10 w-[288px] max-w-[85vw] h-full shadow-xl">
            {sidebarBody}
          </aside>
        </div>
      )}
    </>
  );
}
