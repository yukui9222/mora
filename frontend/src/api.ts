import type { SessionDetail, SessionSummary, TripsPayload, User } from './types';

async function request<T>(url: string, options: RequestInit = {}): Promise<T> {
  const res = await fetch(url, {
    credentials: 'same-origin',
    headers: {
      'Content-Type': 'application/json',
      ...(options.headers || {}),
    },
    ...options,
  });

  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const message =
      (typeof data?.detail === 'string' && data.detail) ||
      (typeof data?.error === 'string' && data.error) ||
      `请求失败 (${res.status})`;
    throw new Error(message);
  }
  return data as T;
}

export const api = {
  getMe: () => request<{ authenticated: boolean; user: User | null }>('/api/auth/me'),

  getDemoAccounts: () => request<{ accounts: User[] }>('/api/auth/demo-accounts'),

  login: (email: string, password: string) =>
    request<{ user: User }>('/api/auth/login', {
      method: 'POST',
      body: JSON.stringify({ email, password }),
    }),

  demoLogin: (userId: string) =>
    request<{ user: User }>('/api/auth/demo-login', {
      method: 'POST',
      body: JSON.stringify({ user_id: userId }),
    }),

  register: (payload: {
    email: string;
    display_name: string;
    password: string;
    passenger_id?: string;
  }) =>
    request<{ user: User }>('/api/auth/register', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  logout: () =>
    request<{ ok: boolean }>('/api/auth/logout', {
      method: 'POST',
    }),

  listSessions: () => request<{ sessions: SessionSummary[] }>('/api/sessions'),

  createSession: (title?: string) =>
    request<SessionDetail>('/api/sessions', {
      method: 'POST',
      body: JSON.stringify(title ? { title } : {}),
    }),

  getSession: (sessionId: string) =>
    request<SessionDetail>(`/api/sessions/${encodeURIComponent(sessionId)}`),

  deleteSession: (sessionId: string) =>
    request<{ deleted: boolean }>(`/api/sessions/${encodeURIComponent(sessionId)}`, {
      method: 'DELETE',
    }),

  archiveSession: (sessionId: string) =>
    request<{ archived: boolean; session: SessionSummary }>(
      `/api/sessions/${encodeURIComponent(sessionId)}/archive`,
      { method: 'POST' },
    ),

  sendMessage: (sessionId: string, message: string) =>
    request<SessionDetail & { response: string }>(
      `/api/sessions/${encodeURIComponent(sessionId)}/chat`,
      {
        method: 'POST',
        body: JSON.stringify({ message }),
      },
    ),

  submitDecision: (sessionId: string, decision: 'approve' | 'reject') =>
    request<SessionDetail & { response: string }>(
      `/api/sessions/${encodeURIComponent(sessionId)}/decision`,
      {
        method: 'POST',
        body: JSON.stringify({ decision }),
      },
    ),

  getTrips: () => request<TripsPayload>('/api/trips'),
};
