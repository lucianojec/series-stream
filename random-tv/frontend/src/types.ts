export type Role = "ADMIN" | "VIEWER";

export interface User {
  id: number;
  username: string;
  role: Role;
  active: boolean;
}

export interface ChannelNow {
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
