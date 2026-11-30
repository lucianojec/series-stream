import type { ChannelNow, ContentType, Role } from "../types";
import { apiRequest, jsonInit } from "./client";

export type ChannelStatus =
  | "ready"
  | "waiting_files"
  | "folder_missing"
  | "all_disabled"
  | "media_unavailable";

export interface ProgramSummary {
  episode_id: number;
  series: string;
  season: number;
  episode: number;
  title: string | null;
  started_at: string;
  ends_at: string;
}

export interface ChannelOverview {
  id: number;
  name: string;
  content_type: ContentType;
  enabled: boolean;
  status: ChannelStatus;
  available_count: number;
  current: ProgramSummary | null;
  next: ProgramSummary | null;
}

export interface Dashboard {
  channels: ChannelOverview[];
  series_count: number;
  episode_count: number;
  library_hours: number;
}

export interface SeriesAdmin {
  id: number;
  name: string;
  slug: string;
  content_type: ContentType;
  folder_path: string;
  enabled: boolean;
  status: ChannelStatus;
  weight: number;
  season_count: number;
  episode_count: number;
  available_count: number;
  last_scan_at: string | null;
  last_scan_warnings: string[];
}

export interface EpisodeAdmin {
  id: number;
  season_number: number;
  episode_number: number;
  title: string | null;
  file_path: string;
  enabled: boolean;
  available: boolean;
  duration_seconds: number | null;
  width: number | null;
  height: number | null;
  video_codec: string | null;
  audio_codec: string | null;
}

export interface SeriesDetail extends SeriesAdmin {
  episodes: EpisodeAdmin[];
}

export interface ScheduleItemAdmin {
  id: number;
  channel_id: number;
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
  episodes_restored: number;
  episodes_unavailable: number;
  errors: string[];
  warnings: string[];
}

export interface ChannelScanResult extends ScanResult {
  channel: SeriesAdmin;
}

export interface MediaFolders {
  media_root: string;
  folders: { path: string; video_count: number; channel: string | null }[];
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

export interface SeriesInput {
  name: string;
  content_type: ContentType;
  folder_path: string;
  enabled: boolean;
}

export const getDashboard = () => apiRequest<Dashboard>("/admin/dashboard");

export const listSeries = () => apiRequest<SeriesAdmin[]>("/admin/series");
export const getSeries = (id: number) => apiRequest<SeriesDetail>(`/admin/series/${id}`);
export const createSeries = (body: SeriesInput) =>
  apiRequest<SeriesAdmin>("/admin/series", jsonInit("POST", body));
export const updateSeries = (id: number, body: Partial<SeriesInput> & { weight?: number }) =>
  apiRequest<SeriesAdmin>(`/admin/series/${id}`, jsonInit("PATCH", body));
export const scanSeries = (id: number) =>
  apiRequest<ChannelScanResult>(`/admin/series/${id}/scan`, { method: "POST" });
export const updateEpisode = (id: number, body: { enabled?: boolean; title?: string }) =>
  apiRequest<{ ok: boolean }>(`/admin/episodes/${id}`, jsonInit("PATCH", body));

export const listMediaFolders = () => apiRequest<MediaFolders>("/admin/media/folders");
export const scanLibrary = () => apiRequest<ScanResult>("/admin/library/scan", { method: "POST" });

export const getSchedule = (channelId: number, limit = 50) =>
  apiRequest<ScheduleItemAdmin[]>(`/admin/schedule?channel_id=${channelId}&limit=${limit}`);
export const skipCurrent = (channelId: number) =>
  apiRequest<ChannelNow>(`/admin/channels/${channelId}/skip`, { method: "POST" });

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
