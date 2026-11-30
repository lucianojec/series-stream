import type { ContentType } from "../types";

function parseUtc(iso: string): Date {
  // Backend returns naive UTC timestamps; treat them as UTC for display.
  const normalized = /[zZ]|[+-]\d\d:?\d\d$/.test(iso) ? iso : `${iso}Z`;
  return new Date(normalized);
}

export function formatTime(iso: string): string {
  return parseUtc(iso).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}

export function formatDateTime(iso: string | null): string {
  return iso ? parseUtc(iso).toLocaleString([], { dateStyle: "short", timeStyle: "short" }) : "—";
}

export function formatDuration(seconds: number | null): string {
  if (!seconds) return "—";
  const totalMinutes = Math.round(seconds / 60);
  const hours = Math.floor(totalMinutes / 60);
  const minutes = totalMinutes % 60;
  return hours > 0 ? `${hours}h${minutes.toString().padStart(2, "0")}` : `${minutes}min`;
}

export const contentTypeLabels: Record<ContentType, string> = {
  series: "Série",
  documentary: "Documentários",
};

/** "T1 E3 · Título" for a series; just the title for documentaries, which have no seasons. */
export function episodeLabel(
  contentType: ContentType,
  season: number,
  episode: number,
  title: string | null,
): string {
  if (contentType === "documentary") return title || `Vídeo ${episode}`;
  return `T${season} E${episode}` + (title ? ` · ${title}` : "");
}

export function countLabel(contentType: ContentType, count: number): string {
  const [one, many] = contentType === "series" ? ["episódio", "episódios"] : ["vídeo", "vídeos"];
  return `${count} ${count === 1 ? one : many}`;
}

/** The API returns the raw file path; escape spaces, "#", "?" and the like. */
export function mediaUrl(url: string): string {
  if (/^https?:\/\//.test(url)) return url;
  return url.split("/").map(encodeURIComponent).join("/");
}
