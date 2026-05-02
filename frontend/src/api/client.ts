// Tiny typed fetch client. Uses Vite's dev proxy so /api hits the backend.

import type {
  AppConfig,
  ProspectListItem,
  ThreadDetail,
  ThreadListItem,
} from "./types";

async function request<T>(
  path: string,
  init: RequestInit = {},
): Promise<T> {
  const resp = await fetch(path, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...(init.headers || {}),
    },
  });
  if (!resp.ok) {
    const text = await resp.text();
    throw new Error(`${resp.status} ${resp.statusText}: ${text}`);
  }
  if (resp.status === 204) return undefined as T;
  return (await resp.json()) as T;
}

// ---- prospects ----

export const listProspects = () =>
  request<ProspectListItem[]>("/api/prospects");

export const createProspect = (body: {
  email: string;
  name?: string;
  company?: string;
  notes?: string;
}) =>
  request<{ id: string; email: string; name: string | null; company: string | null; notes: string | null }>(
    "/api/prospects",
    { method: "POST", body: JSON.stringify(body) },
  );

export const fireOutreach = (prospectId: string) =>
  request<{ thread_id: string }>(
    `/api/prospects/${prospectId}/outreach`,
    { method: "POST" },
  );

// ---- threads ----

export const listThreads = () => request<ThreadListItem[]>("/api/threads");

export const getThread = (id: string) =>
  request<ThreadDetail>(`/api/threads/${id}`);

export const sendCustomReply = (threadId: string, body: string, subject?: string) =>
  request<{ id: string; resend_message_id: string }>(
    `/api/threads/${threadId}/custom-reply`,
    { method: "POST", body: JSON.stringify({ body, subject }) },
  );

// ---- oauth ----

export const getGmailStatus = () =>
  request<{ connected: boolean; inbox_email: string | null }>("/oauth/status");

export const disconnectGmail = () =>
  request<{ disconnected: boolean }>("/oauth/disconnect", { method: "DELETE" });

// ---- config ----

export const getConfig = () => request<AppConfig>("/api/config");
export const putConfig = (cfg: AppConfig) =>
  request<AppConfig>("/api/config", { method: "PUT", body: JSON.stringify(cfg) });
