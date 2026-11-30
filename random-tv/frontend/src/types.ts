export type Role = "ADMIN" | "VIEWER";

export interface User {
  id: number;
  username: string;
  role: Role;
  active: boolean;
}

export type ContentType = "series" | "documentary";

/** A channel the user can choose to watch. */
export interface Channel {
  id: number;
  name: string;
  content_type: ContentType;
  episode_count: number;
  season_count: number;
  current_title: string | null;
  current_season: number;
  current_episode: number;
}

export interface ChannelNow {
  channel_id: number;
  channel_name: string;
  content_type: ContentType;
  episode_id: number;
  series: string;
  season: number;
  episode: number;
  title: string | null;
  video_url: string;
  started_at: string;
  ends_at: string;
  offset_seconds: number;
  duration_seconds: number | null;
}
