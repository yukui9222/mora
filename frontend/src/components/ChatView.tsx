import { FormEvent, KeyboardEvent, useEffect, useRef, useState } from 'react';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import {
  ArrowRight,
  ArrowUp,
  Briefcase,
  Building2,
  Check,
  Compass,
  Copy,
  FileText,
  Menu,
  Plane,
  X,
} from 'lucide-react';
import type { ChatTurn, PendingAction, SessionSummary, User } from '../types';
import { BrandMark } from './BrandMark';
import { PendingActionCard } from './PendingActionCard';

interface ChatViewProps {
  user: User;
  session: SessionSummary | null;
  messages: ChatTurn[];
  pendingAction: PendingAction | null;
  sending: boolean;
  optimisticUserMessage: string | null;
  decisionBusy: 'approve' | 'reject' | null;
  draftPrompt: string;
  onDraftConsumed: () => void;
  onSendMessage: (message: string) => void;
  onDecision: (decision: 'approve' | 'reject') => void;
  onOpenTrips: () => void;
  onOpenMobileMenu: () => void;
}

const QUICK_PROMPTS = [
  {
    icon: Plane,
    iconBg: 'bg-[#EFF6FF]',
    iconColor: 'text-[#2563EB]',
    title: '查询航班与改签选项',
    desc: '查看已购机票状态，或对比同路线其他班次',
    prompt: '请帮我查询一下我当前的航班预订信息。',
  },
  {
    icon: Building2,
    iconBg: 'bg-[#FEF3C7]',
    iconColor: 'text-[#B45309]',
    title: '查找酒店与实时房态',
    desc: '按城市、入住日期和预算筛选可订酒店',
    prompt: '帮我查一下杭州有哪些评价不错、性价比高的酒店？',
  },
  {
    icon: Compass,
    iconBg: 'bg-[#ECFDF5]',
    iconColor: 'text-[#047857]',
    title: '规划目的地游玩行程',
    desc: '获取当地景点推荐并一键加入行程清单',
    prompt: '我计划在杭州玩半天，帮我推荐几个值得一去的景点。',
  },
  {
    icon: FileText,
    iconBg: 'bg-[#EEF2FF]',
    iconColor: 'text-[#4338CA]',
    title: '退改签与行李政策',
    desc: '快速核对航班退改规则、托运与改签说明',
    prompt: '机票改签和退票政策是怎样的？一般需要提前多久办理？',
  },
];

const PROGRESS_HINTS = [
  '正在理解您的出行需求…',
  '正在为您核对实时行程与房态信息…',
  '正在整理回复方案，请稍候…',
];

function getGreeting(): string {
  const hour = new Date().getHours();
  if (hour < 11) return '早上好';
  if (hour < 14) return '中午好';
  if (hour < 18) return '下午好';
  return '晚上好';
}

function normalizeAssistantText(raw: string): string {
  if (!raw) return '';
  if (raw.includes('请在审批弹窗中确认或拒绝待执行操作')) {
    return raw.replace(
      '请在审批弹窗中确认或拒绝待执行操作；确认前不会执行。',
      '已为您整理好本次操作方案，请核对下方订单信息并确认。',
    );
  }
  return raw;
}

export function ChatView({
  user,
  session,
  messages,
  pendingAction,
  sending,
  optimisticUserMessage,
  decisionBusy,
  draftPrompt,
  onDraftConsumed,
  onSendMessage,
  onDecision,
  onOpenTrips,
  onOpenMobileMenu,
}: ChatViewProps) {
  const [input, setInput] = useState('');
  const [progressStep, setProgressStep] = useState(0);
  const [copiedIndex, setCopiedIndex] = useState<number | null>(null);
  const bottomRef = useRef<HTMLDivElement | null>(null);
  const textareaRef = useRef<HTMLTextAreaElement | null>(null);

  useEffect(() => {
    if (draftPrompt) {
      setInput(draftPrompt);
      onDraftConsumed();
      requestAnimationFrame(() => {
        textareaRef.current?.focus();
      });
    }
  }, [draftPrompt, onDraftConsumed]);

  useEffect(() => {
    if (!sending) {
      setProgressStep(0);
      return;
    }
    const timer = window.setInterval(() => {
      setProgressStep((prev) => (prev + 1) % PROGRESS_HINTS.length);
    }, 2600);
    return () => window.clearInterval(timer);
  }, [sending]);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth', block: 'end' });
  }, [messages.length, optimisticUserMessage, pendingAction, sending]);

  useEffect(() => {
    const el = textareaRef.current;
    if (!el) return;
    el.style.height = 'auto';
    el.style.height = `${Math.min(el.scrollHeight, 168)}px`;
  }, [input]);

  const hasPending = Boolean(pendingAction && pendingAction.items.length > 0);
  const isEmpty = messages.length === 0 && !optimisticUserMessage;

  function submitCurrentInput() {
    const trimmed = input.trim();
    if (!trimmed || sending || hasPending) return;
    setInput('');
    onSendMessage(trimmed);
  }

  function handleFormSubmit(event: FormEvent) {
    event.preventDefault();
    submitCurrentInput();
  }

  function handleKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === 'Enter' && !event.shiftKey) {
      event.preventDefault();
      submitCurrentInput();
    }
  }

  async function handleCopyReply(index: number, text: string) {
    try {
      await navigator.clipboard.writeText(text);
      setCopiedIndex(index);
      window.setTimeout(() => {
        setCopiedIndex((curr) => (curr === index ? null : curr));
      }, 1600);
    } catch {
      // Ignore clipboard failures
    }
  }

  return (
    <div className="h-full flex flex-col bg-white">
      {/* Compact single-line header */}
      <header className="h-16 px-4 sm:px-8 border-b border-[#E6ECF4] flex items-center justify-between gap-4 shrink-0 bg-white">
        <div className="flex items-center gap-3 min-w-0">
          <button
            type="button"
            onClick={onOpenMobileMenu}
            aria-label="打开导航菜单"
            className="lg:hidden p-2 -ml-2 rounded-lg text-[#475569] hover:bg-[#F1F5F9] cursor-pointer"
          >
            <Menu className="w-5 h-5" />
          </button>
          <h2 className="text-[18px] font-semibold tracking-[-0.02em] text-[#0F172A] truncate">
            {session?.title || '旅行助手'}
          </h2>
        </div>

        <button
          type="button"
          onClick={onOpenTrips}
          className="interactive-surface h-9 px-3.5 rounded-lg text-[13px] font-medium text-[#2563EB] bg-[#EFF6FF] hover:bg-[#DBEAFE] flex items-center gap-1.5 shrink-0 cursor-pointer"
        >
          <Briefcase className="w-4 h-4" />
          <span>我的行程</span>
        </button>
      </header>

      {/* Main scrollable conversation area */}
      <div className="flex-1 overflow-y-auto px-4 sm:px-8">
        <div className="w-full max-w-[780px] mx-auto py-8">
          {isEmpty ? (
            <div className="pt-8 sm:pt-14 pb-6">
              <div className="mb-10">
                <h1 className="text-[30px] sm:text-[34px] font-semibold tracking-[-0.03em] leading-[1.2] text-[#0F172A]">
                  {getGreeting()}，{user.display_name}
                </h1>
                <p className="mt-2.5 text-[15px] text-[#475569]">
                  告诉我您的出行计划，我可以为您查询航班、核对酒店房态、办理改签预订或规划当地行程。
                </p>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3.5">
                {QUICK_PROMPTS.map((item) => {
                  const Icon = item.icon;
                  return (
                    <button
                      key={item.title}
                      type="button"
                      disabled={sending}
                      onClick={() => onSendMessage(item.prompt)}
                      className="interactive-surface surface-card group text-left p-4 rounded-2xl hover:border-[#BFDBFE] hover:-translate-y-0.5 cursor-pointer disabled:opacity-60"
                    >
                      <div className="flex items-start gap-3.5">
                        <span
                          className={`w-10 h-10 rounded-xl ${item.iconBg} ${item.iconColor} shrink-0 flex items-center justify-center`}
                        >
                          <Icon className="w-4 h-4" />
                        </span>
                        <div className="min-w-0">
                          <div className="text-[15px] font-semibold text-[#0F172A]">
                            {item.title}
                          </div>
                          <p className="mt-1 text-[13px] text-[#475569] leading-[1.5]">
                            {item.desc}
                          </p>
                        </div>
                      </div>
                    </button>
                  );
                })}
              </div>
            </div>
          ) : (
            <div className="space-y-7 pb-6">
              {messages.map((turn, index) => {
                const displayReply = normalizeAssistantText(turn.ai_response);
                const isApprovedTurn =
                  turn.kind === 'decision' && turn.decision === 'approve';
                const isCopied = copiedIndex === index;

                return (
                  <div
                    key={`${turn.timestamp}-${index}`}
                    className="space-y-5 animate-fade-up"
                  >
                    {/* User turn or decision receipt */}
                    {turn.kind === 'decision' ? (
                      <div className="flex justify-end">
                        <div className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-[#F8FAFC] border border-[#E6ECF4] text-[13px] font-medium text-[#475569]">
                          {turn.decision === 'approve' ? (
                            <Check className="w-3.5 h-3.5 text-[#047857]" />
                          ) : (
                            <X className="w-3.5 h-3.5 text-[#BE123C]" />
                          )}
                          <span>{turn.user_message}</span>
                        </div>
                      </div>
                    ) : (
                      <div className="flex justify-end">
                        <div className="max-w-[82%] px-4 py-3 rounded-2xl rounded-br-md bg-[#F1F5F9] text-[#0F172A] text-[15px] leading-[1.6] whitespace-pre-wrap break-words">
                          {turn.user_message}
                        </div>
                      </div>
                    )}

                    {/* Assistant turn */}
                    {displayReply && (
                      <div className="group flex items-start gap-3.5">
                        <div className="mt-0.5 shrink-0">
                          <BrandMark size={26} />
                        </div>
                        <div className="min-w-0 flex-1">
                          <div className="mora-prose">
                            <ReactMarkdown remarkPlugins={[remarkGfm]}>
                              {displayReply}
                            </ReactMarkdown>
                          </div>

                          <div className="mt-2.5 flex flex-wrap items-center gap-4">
                            <button
                              type="button"
                              onClick={() => handleCopyReply(index, displayReply)}
                              className="interactive-surface text-[13px] text-[#64748B] hover:text-[#0F172A] flex items-center gap-1 cursor-pointer"
                            >
                              {isCopied ? (
                                <>
                                  <Check className="w-3.5 h-3.5 text-[#047857]" />
                                  <span className="text-[#047857]">已复制</span>
                                </>
                              ) : (
                                <>
                                  <Copy className="w-3.5 h-3.5" />
                                  <span>复制</span>
                                </>
                              )}
                            </button>

                            {isApprovedTurn && (
                              <button
                                type="button"
                                onClick={onOpenTrips}
                                className="interactive-surface text-[13px] font-medium text-[#2563EB] hover:text-[#1D4ED8] flex items-center gap-1 cursor-pointer"
                              >
                                <span>前往我的行程查看</span>
                                <ArrowRight className="w-3.5 h-3.5" />
                              </button>
                            )}
                          </div>
                        </div>
                      </div>
                    )}
                  </div>
                );
              })}

              {/* Optimistic pending user message */}
              {optimisticUserMessage && (
                <div className="space-y-5 animate-fade-up">
                  <div className="flex justify-end">
                    <div className="max-w-[82%] px-4 py-3 rounded-2xl rounded-br-md bg-[#F1F5F9] text-[#0F172A] text-[15px] leading-[1.6] whitespace-pre-wrap break-words">
                      {optimisticUserMessage}
                    </div>
                  </div>
                </div>
              )}

              {/* Calm customer-facing progress feedback */}
              {sending && (
                <div className="flex items-center gap-3.5 animate-fade-up">
                  <div className="shrink-0">
                    <BrandMark size={26} />
                  </div>
                  <div className="text-[15px] text-[#475569] animate-pulse-soft">
                    {PROGRESS_HINTS[progressStep]}
                  </div>
                </div>
              )}

              {/* Inline HITL Order Confirmation Card */}
              {hasPending && pendingAction && !sending && (
                <div className="pl-0 sm:pl-10">
                  <PendingActionCard
                    pendingAction={pendingAction}
                    submitting={decisionBusy}
                    onDecision={onDecision}
                  />
                </div>
              )}
            </div>
          )}
          <div ref={bottomRef} />
        </div>
      </div>

      {/* Elevated floating composer */}
      <div className="px-4 sm:px-8 pt-2 pb-5 bg-white shrink-0">
        <form
          onSubmit={handleFormSubmit}
          className="w-full max-w-[780px] mx-auto"
        >
          <div
            className={`interactive-surface composer-shell flex items-end gap-2.5 rounded-2xl px-4 py-2.5 ${
              hasPending ? 'opacity-70 bg-[#F8FAFC]' : ''
            }`}
          >
            <textarea
              ref={textareaRef}
              rows={1}
              value={input}
              disabled={sending || hasPending}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={handleKeyDown}
              placeholder={
                hasPending
                  ? '请先在上方核对并确认待执行的订单操作…'
                  : '输入您的问题，例如“帮我订 12 月杭州的舒适酒店”…'
              }
              className="flex-1 resize-none bg-transparent py-1.5 text-[15px] leading-[1.55] text-[#0F172A] placeholder:text-[#94A3B8] focus:outline-none disabled:cursor-not-allowed"
            />
            <button
              type="submit"
              disabled={!input.trim() || sending || hasPending}
              aria-label="发送消息"
              className="interactive-surface w-9 h-9 rounded-xl bg-[#2563EB] hover:bg-[#1D4ED8] disabled:bg-[#CBD5E1] text-white flex items-center justify-center shrink-0 cursor-pointer disabled:cursor-not-allowed"
            >
              <ArrowUp className="w-4 h-4" />
            </button>
          </div>
          <p className="mt-2.5 text-center text-[13px] text-[#64748B]">
            涉及预订、改签或退订的操作，MORA 会在执行前请您核对并确认。
          </p>
        </form>
      </div>
    </div>
  );
}
