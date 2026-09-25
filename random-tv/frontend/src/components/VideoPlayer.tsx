import { useEffect, useRef, useState } from "react";

import type { ChannelNow } from "../types";

interface Props {
  program: ChannelNow;
  onEnded: () => void;
}

export function VideoPlayer({ program, onEnded }: Props) {
  const containerRef = useRef<HTMLDivElement>(null);
  const videoRef = useRef<HTMLVideoElement>(null);
  const [playing, setPlaying] = useState(false);
  const [muted, setMuted] = useState(false);
  const [volume, setVolume] = useState(1);
  const [needsGesture, setNeedsGesture] = useState(false);
  const [isFullscreen, setIsFullscreen] = useState(false);

  // Seek to the channel offset, then try to autoplay.
  useEffect(() => {
    const video = videoRef.current;
    if (!video) return;
    const onMeta = () => {
      video.currentTime = program.offset_seconds;
      video
        .play()
        .then(() => setNeedsGesture(false))
        .catch(() => setNeedsGesture(true));
    };
    video.addEventListener("loadedmetadata", onMeta);
    video.load();
    return () => video.removeEventListener("loadedmetadata", onMeta);
  }, [program]);

  useEffect(() => {
    const onChange = () => setIsFullscreen(Boolean(document.fullscreenElement));
    document.addEventListener("fullscreenchange", onChange);
    return () => document.removeEventListener("fullscreenchange", onChange);
  }, []);

  function togglePlay() {
    const video = videoRef.current;
    if (!video) return;
    if (video.paused) {
      video.play().then(() => setNeedsGesture(false)).catch(() => undefined);
    } else {
      video.pause();
    }
  }

  function toggleFullscreen() {
    const el = containerRef.current;
    if (!el) return;
    if (document.fullscreenElement) {
      void document.exitFullscreen();
    } else {
      void el.requestFullscreen().catch(() => undefined);
    }
  }

  function changeVolume(value: number) {
    setVolume(value);
    setMuted(value === 0);
    const video = videoRef.current;
    if (video) {
      video.volume = value;
      video.muted = value === 0;
    }
  }

  function toggleMute() {
    const video = videoRef.current;
    if (!video) return;
    const next = !muted;
    video.muted = next;
    setMuted(next);
  }

  const label =
    `${program.series} · T${program.season} E${program.episode}` +
    (program.title ? ` · ${program.title}` : "");

  return (
    <div ref={containerRef} className="player">
      <video
        ref={videoRef}
        className="player__video"
        src={program.video_url}
        onPlay={() => setPlaying(true)}
        onPause={() => setPlaying(false)}
        onEnded={onEnded}
        playsInline
      />

      <div className="player__info">
        <span className="player__live">● AO VIVO</span>
        <span className="player__label">{label}</span>
      </div>

      {needsGesture && (
        <button className="player__gesture" onClick={togglePlay} aria-label="Reproduzir">
          ▶
        </button>
      )}

      <div className="player__controls">
        <button onClick={togglePlay} aria-label={playing ? "Pausar" : "Reproduzir"}>
          {playing ? "❚❚" : "▶"}
        </button>
        <button onClick={toggleMute} aria-label={muted ? "Ativar som" : "Silenciar"}>
          {muted || volume === 0 ? "🔇" : "🔊"}
        </button>
        <input
          type="range"
          min={0}
          max={1}
          step={0.05}
          value={muted ? 0 : volume}
          onChange={(e) => changeVolume(Number(e.target.value))}
          aria-label="Volume"
        />
        <div className="player__spacer" />
        <button onClick={toggleFullscreen} aria-label="Tela cheia">
          {isFullscreen ? "🡼" : "⛶"}
        </button>
      </div>
    </div>
  );
}
