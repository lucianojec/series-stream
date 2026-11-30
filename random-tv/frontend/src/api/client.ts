import type { Channel, ChannelNow, User } from "../types";

const TOKEN_KEY = "randomtv_token";

export function getToken(): string | null {
  return localStorage.getItem(TOKEN_KEY);
}

export function setToken(token: string): void {
  localStorage.setItem(TOKEN_KEY, token);
}

export function clearToken(): void {
  localStorage.removeItem(TOKEN_KEY);
}

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  const token = getToken();
  if (token) headers.set("Authorization", `Bearer ${token}`);

  const response = await fetch(`/api${path}`, { ...init, headers });

  if (response.status === 401) {
    clearToken();
    throw new ApiError(401, "Sessão expirada. Faça login novamente.");
  }
  if (!response.ok) {
    let detail = response.statusText;
    try {
      const body = await response.json();
      if (typeof body?.detail === "string") detail = body.detail;
      else if (response.status === 422) detail = "Dados inválidos.";
    } catch {
      // ignore parse errors
    }
    throw new ApiError(response.status, detail);
  }
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

export const apiRequest = request;

export function jsonInit(method: string, body: unknown): RequestInit {
  return { method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) };
}

export async function login(username: string, password: string): Promise<void> {
  const body = new URLSearchParams({ username, password });
  const response = await fetch("/api/auth/login", { method: "POST", body });
  if (!response.ok) {
    throw new ApiError(response.status, "Usuário ou senha inválidos.");
  }
  const data = (await response.json()) as { access_token: string };
  setToken(data.access_token);
}

export function getMe(): Promise<User> {
  return request<User>("/auth/me");
}

export function listChannels(): Promise<Channel[]> {
  return request<Channel[]>("/channels");
}

export function getChannelNow(channelId: number): Promise<ChannelNow> {
  return request<ChannelNow>(`/channels/${channelId}/now`);
}
