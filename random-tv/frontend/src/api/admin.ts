import type { ChannelNow, Role } from "../types";
import { apiRequest, jsonInit } from "./client";

export interface ProgramSummary {
  episode_id: number;
  series: string;
  season: number;
  episode: number;
  title: string | null;
  started_at: string;
  ends_at: string;
}

export interface Dashboard {
  current: ProgramSummary | null;
  next: ProgramSummary | null;
  series_count: number;
  episode_count: number;
  library_hours: number;
}

export interface SeriesAdmin {
  id: number;
  name: string;
  slug: string;
  enabled: boolean;
  weight: number;
  season_count: number;
  episode_count: number;
}

export interface EpisodeAdmin {
  id: number;
  season_number: number;
  episode_number: number;
  title: string | null;
  enabled: boolean;
  duration_seconds: number | null;
  width: number | null;
  height: number | null;
  video_codec: string | null;
  audio_codec: string | null;
}

export interface SeriesDetail {
  id: number;
  name: string;
  slug: string;
  enabled: boolean;
  weight: number;
  episodes: EpisodeAdmin[];
}

export interface ScheduleItemAdmin {
  id: number;
  episode_id: number;
  series: string;
  season: number;
  episode: number;
  title: string | null;
  start_time: string;
  end_time: string;
  status: string;
}

export interface ScanResult {
  files_scanned: number;
  series_created: number;
  seasons_created: number;
  episodes_created: number;
  episodes_updated: number;
  errors: string[];
}

export interface UserAdmin {
  id: number;
  username: string;
  role: Role;
  active: boolean;
}

export interface Settings {
  media_root: string;
  media_url_prefix: string;
  access_token_expire_minutes: number;
  schedule_horizon_hours: number;
  series_count: number;
  episode_count: number;
  scheduled_items: number;
}

export const getDashboard = () => apiRequest<Dashboard>("/admin/dashboard");

export const listSeries = () => apiRequest<SeriesAdmin[]>("/admin/series");
export const getSeries = (id: number) => apiRequest<SeriesDetail>(`/admin/series/${id}`);
export const updateSeries = (id: number, body: { enabled?: boolean; weight?: number }) =>
  apiRequest<SeriesAdmin>(`/admin/series/${id}`, jsonInit("PATCH", body));
export const updateEpisode = (id: number, body: { enabled?: boolean; title?: string }) =>
  apiRequest<{ ok: boolean }>(`/admin/episodes/${id}`, jsonInit("PATCH", body));

export const scanLibrary = () => apiRequest<ScanResult>("/admin/library/scan", { method: "POST" });

export const getSchedule = (limit = 50) =>
  apiRequest<ScheduleItemAdmin[]>(`/admin/schedule?limit=${limit}`);
export const skipCurrent = () => apiRequest<ChannelNow>("/admin/channel/skip", { method: "POST" });

export const listUsers = () => apiRequest<UserAdmin[]>("/admin/users");
export const createUser = (body: { username: string; password: string; role: Role }) =>
  apiRequest<UserAdmin>("/admin/users", jsonInit("POST", body));
export const updateUser = (
  id: number,
  body: { password?: string; role?: Role; active?: boolean },
) => apiRequest<UserAdmin>(`/admin/users/${id}`, jsonInit("PATCH", body));
export const deleteUser = (id: number) =>
  apiRequest<void>(`/admin/users/${id}`, { method: "DELETE" });

export const getSettings = () => apiRequest<Settings>("/admin/settings");
