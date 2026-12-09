import { useCallback, useEffect, useState } from 'react';
import { api } from './api';
import type {
  ChatTurn,
  PendingAction,
  SessionSummary,
  TripsPayload,
  User,
} from './types';
import { AuthPage } from './components/AuthPage';
import { ChatView } from './components/ChatView';
import { Sidebar, type WorkspaceTab } from './components/Sidebar';
import { TripsView } from './components/TripsView';
import { BrandMark } from './components/BrandMark';

export default function App() {
  const [authReady, setAuthReady] = useState(false);
  const [user, setUser] = useState<User | null>(null);
  const [activeTab, setActiveTab] = useState<WorkspaceTab>('chat');
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);

  const [sessions, setSessions] = useState<SessionSummary[]>([]);
  const [activeSessionId, setActiveSessionId] = useState<string | null>(null);
  const [messages, setMessages] = useState<ChatTurn[]>([]);
  const [pendingAction, setPendingAction] = useState<PendingAction | null>(null);

  const [sending, setSending] = useState(false);
  const [optimisticMessage, setOptimisticMessage] = useState<string | null>(null);
  const [decisionBusy, setDecisionBusy] = useState<'approve' | 'reject' | null>(null);
  const [draftPrompt, setDraftPrompt] = useState('');

  const [trips, setTrips] = useState<TripsPayload | null>(null);
  const [tripsLoading, setTripsLoading] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);

  const showNotice = useCallback((text: string) => {
    setNotice(text);
    window.setTimeout(() => {
      setNotice((current) => (current === text ? null : current));
    }, 3600);
  }, []);

  const refreshTrips = useCallback(async () => {
    setTripsLoading(true);
    try {
      const data = await api.getTrips();
      setTrips(data);
    } catch {
      // Non-blocking
    } finally {
      setTripsLoading(false);
    }
  }, []);

  const loadSessionDetail = useCallback(async (sessionId: string) => {
    try {
      const detail = await api.getSession(sessionId);
      setActiveSessionId(detail.session.session_id);
      setMessages(detail.messages || []);
      setPendingAction(detail.pending_action || null);
    } catch (err) {
      showNotice(err instanceof Error ? err.message : '加载对话失败');
    }
  }, [showNotice]);

  const bootstrapUserWorkspace = useCallback(async () => {
    const [sessionsRes] = await Promise.all([api.listSessions(), refreshTrips()]);
    const existing = sessionsRes.sessions || [];
    if (existing.length > 0) {
      setSessions(existing);
      await loadSessionDetail(existing[0].session_id);
    } else {
      const created = await api.createSession();
      setSessions([created.session]);
      setActiveSessionId(created.session.session_id);
      setMessages([]);
      setPendingAction(null);
    }
  }, [loadSessionDetail, refreshTrips]);

  useEffect(() => {
    let active = true;
    api
      .getMe()
      .then(async (res) => {
        if (!active) return;
        if (res.authenticated && res.user) {
          setUser(res.user);
          await bootstrapUserWorkspace();
        }
      })
      .catch(() => {
        // Unauthenticated fallback
      })
      .finally(() => {
        if (active) setAuthReady(true);
      });
    return () => {
      active = false;
    };
  }, [bootstrapUserWorkspace]);

  async function handleAuthenticated(loggedInUser: User) {
    setUser(loggedInUser);
    setActiveTab('chat');
    await bootstrapUserWorkspace();
  }

  async function handleLogout() {
    try {
      await api.logout();
    } finally {
      setUser(null);
      setSessions([]);
      setActiveSessionId(null);
      setMessages([]);
      setPendingAction(null);
      setTrips(null);
      setMobileMenuOpen(false);
    }
  }

  async function handleNewSession() {
    try {
      const created = await api.createSession();
      setSessions((prev) => [created.session, ...prev]);
      setActiveSessionId(created.session.session_id);
      setMessages([]);
      setPendingAction(null);
      setActiveTab('chat');
    } catch (err) {
      showNotice(err instanceof Error ? err.message : '新建对话失败');
    }
  }

  async function handleSelectSession(sessionId: string) {
    setActiveTab('chat');
    await loadSessionDetail(sessionId);
  }

  async function handleDeleteSession(sessionId: string) {
    try {
      await api.deleteSession(sessionId);
      const remaining = sessions.filter((s) => s.session_id !== sessionId);
      setSessions(remaining);
      if (activeSessionId === sessionId) {
        if (remaining.length > 0) {
          await loadSessionDetail(remaining[0].session_id);
        } else {
          const created = await api.createSession();
          setSessions([created.session]);
          setActiveSessionId(created.session.session_id);
          setMessages([]);
          setPendingAction(null);
        }
      }
    } catch (err) {
      showNotice(err instanceof Error ? err.message : '删除对话失败');
    }
  }

  async function handleArchiveSession(sessionId: string) {
    try {
      const res = await api.archiveSession(sessionId);
      setSessions((prev) =>
        prev.map((item) => (item.session_id === sessionId ? res.session : item)),
      );
      showNotice('对话已归档并同步至长期记忆。');
    } catch (err) {
      showNotice(err instanceof Error ? err.message : '归档失败，请稍后重试。');
    }
  }

  function upsertSessionSummary(updated: SessionSummary) {
    setSessions((prev) => {
      const others = prev.filter((item) => item.session_id !== updated.session_id);
      return [updated, ...others];
    });
  }

  async function handleSendMessage(text: string) {
    let targetSessionId = activeSessionId;
    if (!targetSessionId) {
      const created = await api.createSession();
      targetSessionId = created.session.session_id;
      setSessions((prev) => [created.session, ...prev]);
      setActiveSessionId(targetSessionId);
    }

    setSending(true);
    setOptimisticMessage(text);
    try {
      const res = await api.sendMessage(targetSessionId, text);
      setMessages(res.messages || []);
      setPendingAction(res.pending_action || null);
      upsertSessionSummary(res.session);
    } catch (err) {
      showNotice(err instanceof Error ? err.message : '消息发送失败，请稍后重试。');
    } finally {
      setSending(false);
      setOptimisticMessage(null);
    }
  }

  async function handleDecision(decision: 'approve' | 'reject') {
    if (!activeSessionId) return;
    setDecisionBusy(decision);
    try {
      const res = await api.submitDecision(activeSessionId, decision);
      setMessages(res.messages || []);
      setPendingAction(res.pending_action || null);
      upsertSessionSummary(res.session);
      if (decision === 'approve') {
        await refreshTrips();
        showNotice('订单操作已生效，「我的行程」已同步更新。');
      }
    } catch (err) {
      showNotice(err instanceof Error ? err.message : '确认操作处理失败，请稍后重试。');
    } finally {
      setDecisionBusy(null);
    }
  }

  function handleAskAssistantFromTrips(prompt: string) {
    setDraftPrompt(prompt);
    setActiveTab('chat');
  }

  if (!authReady) {
    return (
      <div className="h-screen flex items-center justify-center bg-[#F8F9FB]">
        <div className="flex items-center gap-3 text-[#525D6F]">
          <BrandMark size={28} />
          <span className="text-[15px] font-medium">正在加载 MORA…</span>
        </div>
      </div>
    );
  }

  if (!user) {
    return <AuthPage onAuthenticated={handleAuthenticated} />;
  }

  const activeSessionSummary =
    sessions.find((s) => s.session_id === activeSessionId) || null;

  return (
    <div className="h-screen w-screen overflow-hidden flex bg-white text-[#111827]">
      <Sidebar
        user={user}
        activeTab={activeTab}
        onSelectTab={(tab) => {
          setActiveTab(tab);
          if (tab === 'trips') {
            refreshTrips();
          }
        }}
        sessions={sessions}
        activeSessionId={activeSessionId}
        tripsCount={trips?.summary.total ?? 0}
        onNewSession={handleNewSession}
        onSelectSession={handleSelectSession}
        onDeleteSession={handleDeleteSession}
        onArchiveSession={handleArchiveSession}
        onLogout={handleLogout}
        mobileOpen={mobileMenuOpen}
        onCloseMobile={() => setMobileMenuOpen(false)}
      />

      <main className="flex-1 min-w-0 h-full relative">
        {activeTab === 'chat' ? (
          <ChatView
            user={user}
            session={activeSessionSummary}
            messages={messages}
            pendingAction={pendingAction}
            sending={sending}
            optimisticUserMessage={optimisticMessage}
            decisionBusy={decisionBusy}
            draftPrompt={draftPrompt}
            onDraftConsumed={() => setDraftPrompt('')}
            onSendMessage={handleSendMessage}
            onDecision={handleDecision}
            onOpenTrips={() => {
              setActiveTab('trips');
              refreshTrips();
            }}
            onOpenMobileMenu={() => setMobileMenuOpen(true)}
          />
        ) : (
          <TripsView
            user={user}
            trips={trips}
            loading={tripsLoading}
            onRefresh={refreshTrips}
            onAskAssistant={handleAskAssistantFromTrips}
            onOpenMobileMenu={() => setMobileMenuOpen(true)}
          />
        )}

        {notice && (
          <div
            role="status"
            className="animate-fade-up fixed bottom-5 right-5 z-50 max-w-sm px-4 py-3 rounded-xl bg-[#111827] text-white text-[13px] shadow-lg"
          >
            {notice}
          </div>
        )}
      </main>
    </div>
  );
}
