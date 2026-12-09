import { FormEvent, useEffect, useState } from 'react';
import { ArrowRight, Loader2 } from 'lucide-react';
import { api } from '../api';
import type { User } from '../types';
import { BrandMark } from './BrandMark';

interface AuthPageProps {
  onAuthenticated: (user: User) => void;
}

export function AuthPage({ onAuthenticated }: AuthPageProps) {
  const [mode, setMode] = useState<'login' | 'register'>('login');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [displayName, setDisplayName] = useState('');
  const [passengerId, setPassengerId] = useState('');
  const [error, setError] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [demoLoadingId, setDemoLoadingId] = useState<string | null>(null);
  const [demoAccounts, setDemoAccounts] = useState<User[]>([]);

  useEffect(() => {
    let active = true;
    api
      .getDemoAccounts()
      .then((res) => {
        if (active) setDemoAccounts(res.accounts || []);
      })
      .catch(() => {
        // Ignore silently if unavailable
      });
    return () => {
      active = false;
    };
  }, []);

  async function handleSubmit(event: FormEvent) {
    event.preventDefault();
    setError('');
    setSubmitting(true);
    try {
      if (mode === 'login') {
        const res = await api.login(email, password);
        onAuthenticated(res.user);
      } else {
        const res = await api.register({
          email,
          display_name: displayName,
          password,
          passenger_id: passengerId.trim() || undefined,
        });
        onAuthenticated(res.user);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : '操作失败，请稍后重试。');
    } finally {
      setSubmitting(false);
    }
  }

  async function handleDemoLogin(account: User) {
    setError('');
    setDemoLoadingId(account.user_id);
    try {
      const res = await api.demoLogin(account.user_id);
      onAuthenticated(res.user);
    } catch (err) {
      setError(err instanceof Error ? err.message : '体验登录失败，请稍后重试。');
    } finally {
      setDemoLoadingId(null);
    }
  }

  return (
    <div
      className="relative min-h-screen overflow-hidden flex flex-col justify-between px-4 py-8 sm:px-8"
      style={{
        background:
          'radial-gradient(920px 420px at 50% -80px, rgba(37, 99, 235, 0.09) 0%, rgba(239, 246, 255, 0.55) 42%, #F8FAFC 100%)',
      }}
    >
      {/* Subtle architectural route curves in background */}
      <svg
        className="pointer-events-none select-none absolute inset-x-0 top-0 w-full h-[380px] opacity-60"
        viewBox="0 0 1440 380"
        fill="none"
        preserveAspectRatio="none"
        aria-hidden="true"
      >
        <path
          d="M-80 280C240 120 560 90 880 180C1120 248 1300 200 1520 70"
          stroke="#2563EB"
          strokeOpacity="0.08"
          strokeWidth="1.5"
          strokeDasharray="5 7"
        />
        <path
          d="M-40 160C340 270 720 60 1120 140C1290 174 1410 145 1520 110"
          stroke="#0EA5E9"
          strokeOpacity="0.07"
          strokeWidth="1.2"
        />
      </svg>

      <header className="relative z-10 w-full max-w-[960px] mx-auto flex items-center justify-between">
        <div className="flex items-center gap-2.5">
          <BrandMark size={30} />
          <span className="text-[20px] font-bold tracking-[-0.03em] text-[#0F172A]">
            MORA
          </span>
        </div>
        <span className="text-[13px] text-[#475569]">智能旅行服务平台</span>
      </header>

      <main className="relative z-10 w-full max-w-[440px] mx-auto my-8">
        <div className="mb-7 text-center">
          <h1 className="text-[30px] sm:text-[34px] font-semibold tracking-[-0.03em] leading-[1.2] text-[#0F172A]">
            {mode === 'login' ? '欢迎回到 MORA' : '创建旅客账号'}
          </h1>
          <p className="mt-2.5 text-[15px] text-[#475569]">
            {mode === 'login'
              ? '管理您的航班、酒店与行程预订，随时与智能助手对话。'
              : '注册后即可保存个人对话记录并同步专属旅行安排。'}
          </p>
        </div>

        <section className="surface-card rounded-2xl p-6 sm:p-7">
          {/* Connected segmented mode switch */}
          <div
            role="tablist"
            aria-label="登录或注册"
            className="grid grid-cols-2 p-1 rounded-xl bg-[#F1F5F9] mb-6"
          >
            <button
              type="button"
              role="tab"
              aria-selected={mode === 'login'}
              onClick={() => {
                setMode('login');
                setError('');
              }}
              className={`interactive-surface h-9 rounded-lg text-[13px] font-medium cursor-pointer ${
                mode === 'login'
                  ? 'bg-white text-[#0F172A] shadow-[0_1px_2px_rgba(15,23,42,0.06)]'
                  : 'text-[#475569] hover:text-[#0F172A]'
              }`}
            >
              账号登录
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={mode === 'register'}
              onClick={() => {
                setMode('register');
                setError('');
              }}
              className={`interactive-surface h-9 rounded-lg text-[13px] font-medium cursor-pointer ${
                mode === 'register'
                  ? 'bg-white text-[#0F172A] shadow-[0_1px_2px_rgba(15,23,42,0.06)]'
                  : 'text-[#475569] hover:text-[#0F172A]'
              }`}
            >
              注册新账号
            </button>
          </div>

          <form onSubmit={handleSubmit} className="space-y-4">
            {mode === 'register' && (
              <div>
                <label
                  htmlFor="auth-name"
                  className="block text-[13px] font-medium text-[#0F172A] mb-1.5"
                >
                  姓名或昵称
                </label>
                <input
                  id="auth-name"
                  type="text"
                  required
                  value={displayName}
                  onChange={(e) => setDisplayName(e.target.value)}
                  placeholder="例如：张明远"
                  autoComplete="name"
                  className="interactive-surface w-full h-11 px-3.5 rounded-xl border border-[#CBD5E1] bg-white text-[15px] text-[#0F172A] placeholder:text-[#94A3B8] focus:outline-none focus:border-[#2563EB] focus:ring-3 focus:ring-[#2563EB]/10"
                />
              </div>
            )}

            <div>
              <label
                htmlFor="auth-email"
                className="block text-[13px] font-medium text-[#0F172A] mb-1.5"
              >
                邮箱地址
              </label>
              <input
                id="auth-email"
                type="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="name@example.com"
                autoComplete="email"
                className="interactive-surface w-full h-11 px-3.5 rounded-xl border border-[#CBD5E1] bg-white text-[15px] text-[#0F172A] placeholder:text-[#94A3B8] focus:outline-none focus:border-[#2563EB] focus:ring-3 focus:ring-[#2563EB]/10"
              />
            </div>

            <div>
              <label
                htmlFor="auth-password"
                className="block text-[13px] font-medium text-[#0F172A] mb-1.5"
              >
                密码
              </label>
              <input
                id="auth-password"
                type="password"
                required
                minLength={6}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder={mode === 'login' ? '请输入密码' : '至少 6 位字符'}
                autoComplete={mode === 'login' ? 'current-password' : 'new-password'}
                className="interactive-surface w-full h-11 px-3.5 rounded-xl border border-[#CBD5E1] bg-white text-[15px] text-[#0F172A] placeholder:text-[#94A3B8] focus:outline-none focus:border-[#2563EB] focus:ring-3 focus:ring-[#2563EB]/10"
              />
            </div>

            {mode === 'register' && (
              <div>
                <label
                  htmlFor="auth-passenger"
                  className="block text-[13px] font-medium text-[#0F172A] mb-1.5"
                >
                  绑定常旅客编号（选填）
                </label>
                <input
                  id="auth-passenger"
                  type="text"
                  value={passengerId}
                  onChange={(e) => setPassengerId(e.target.value)}
                  placeholder="留空自动分配，或填写如 5102 899977"
                  className="interactive-surface tabular w-full h-11 px-3.5 rounded-xl border border-[#CBD5E1] bg-white text-[15px] text-[#0F172A] placeholder:text-[#94A3B8] focus:outline-none focus:border-[#2563EB] focus:ring-3 focus:ring-[#2563EB]/10"
                />
              </div>
            )}

            {error && (
              <p
                role="alert"
                className="text-[13px] text-[#BE123C] bg-[#FFF1F2] px-3.5 py-2.5 rounded-xl"
              >
                {error}
              </p>
            )}

            <button
              type="submit"
              disabled={submitting || demoLoadingId !== null}
              className="interactive-surface w-full h-11 rounded-xl bg-[#2563EB] hover:bg-[#1D4ED8] disabled:opacity-60 text-white text-[15px] font-medium flex items-center justify-center gap-2 cursor-pointer disabled:cursor-not-allowed"
            >
              {submitting ? (
                <>
                  <Loader2 className="w-4 h-4 animate-spin" />
                  <span>{mode === 'login' ? '正在登录…' : '正在创建账号…'}</span>
                </>
              ) : (
                <span>{mode === 'login' ? '登录' : '注册并进入'}</span>
              )}
            </button>
          </form>

          {demoAccounts.length > 0 && (
            <div className="mt-7 pt-6 border-t border-[#E6ECF4]">
              <h2 className="text-[13px] font-semibold text-[#0F172A] mb-3">
                快捷体验旅客账号
              </h2>
              <div className="divide-y divide-[#F1F5F9]">
                {demoAccounts.map((account) => {
                  const isBusy = demoLoadingId === account.user_id;
                  return (
                    <button
                      key={account.user_id}
                      type="button"
                      disabled={submitting || demoLoadingId !== null}
                      onClick={() => handleDemoLogin(account)}
                      className="interactive-surface w-full py-3 px-2.5 -mx-2.5 rounded-xl flex items-center justify-between gap-3 text-left hover:bg-[#F8FAFC] disabled:opacity-60 cursor-pointer disabled:cursor-not-allowed"
                    >
                      <div className="flex items-center gap-3 min-w-0">
                        <span
                          className="w-9 h-9 rounded-full shrink-0 flex items-center justify-center text-white text-[13px] font-semibold"
                          style={{ backgroundColor: account.avatar_color }}
                        >
                          {account.display_name.slice(0, 1)}
                        </span>
                        <div className="min-w-0">
                          <div className="flex items-center gap-2 text-[15px] font-medium text-[#0F172A]">
                            <span>{account.display_name}</span>
                            <span className="text-[13px] font-normal text-[#64748B]">
                              {account.membership_tier}
                            </span>
                          </div>
                          <p className="text-[13px] text-[#475569] truncate">
                            {account.demo_summary}
                          </p>
                        </div>
                      </div>
                      <span className="shrink-0 text-[#94A3B8]">
                        {isBusy ? (
                          <Loader2 className="w-4 h-4 animate-spin text-[#2563EB]" />
                        ) : (
                          <ArrowRight className="w-4 h-4" />
                        )}
                      </span>
                    </button>
                  );
                })}
              </div>
            </div>
          )}
        </section>
      </main>

      <footer className="relative z-10 w-full max-w-[960px] mx-auto text-center text-[13px] text-[#64748B]">
        MORA 智能旅行助手 · 预订与变更均在您核对确认后执行
      </footer>
    </div>
  );
}
