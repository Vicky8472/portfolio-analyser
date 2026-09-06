import type { ScoringConfig } from '../types';

const BASE_URL = import.meta.env.VITE_API_URL || 'http://localhost:8000';

async function request<T>(path: string, options?: RequestInit): Promise<T> {
  const token = localStorage.getItem('ds_token');
  const res = await fetch(`${BASE_URL}${path}`, {
    ...options,
    headers: {
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...options?.headers,
    },
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Request failed' }));
    throw new Error(err.detail || 'Request failed');
  }
  return res.json();
}

export const api = {
  analyzeGitHub: (username: string) =>
    request('/api/analyze/github', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ username }),
    }),

  /** targetRole / jobDescription are optional. Without them the backend will
   *  not report any keyword as objectively "missing" — there is no standard to
   *  be missing against. */
  analyzeResume: (file: File, opts?: { targetRole?: string; jobDescription?: string }) => {
    const form = new FormData();
    form.append('file', file);
    if (opts?.targetRole?.trim()) form.append('targetRole', opts.targetRole.trim());
    if (opts?.jobDescription?.trim()) form.append('jobDescription', opts.jobDescription.trim());
    return request('/api/analyze/resume', { method: 'POST', body: form });
  },

  analyzePortfolio: (url: string) =>
    request('/api/analyze/portfolio', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ url }),
    }),

  downloadReport: async (payload: { github?: unknown; resume?: unknown; portfolio?: unknown }) => {
    const token = localStorage.getItem('ds_token');
    const res = await fetch(`${BASE_URL}/api/report`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
      },
      body: JSON.stringify(payload),
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: 'Report generation failed' }));
      throw new Error(err.detail || 'Report generation failed');
    }
    return res.blob();
  },

  /** Module weights live in the backend (services/scoring.py) so the dashboard
   *  and the PDF report cannot drift apart. */
  scoringConfig: () => request<ScoringConfig>('/api/config/scoring'),

  health: () => request('/health'),
};
