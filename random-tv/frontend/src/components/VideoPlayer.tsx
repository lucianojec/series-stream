import { useCallback, useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";

import type { Airing } from "../hooks/useChannel";
import { episodeLabel, mediaUrl } from "../utils/format";

interface Props {
  airing: Airing;
  /** Ask the server what is on air; the parent swaps the player if it changed. */
  onRefresh: () => Promise<unknown>;
  onPlaybackError: () => void;
  /** Called after the video has been playing well for a while. */
  onStable: () => void;
}

const POLL_MS = 30_000;
const MAX_DRIFT_SECONDS = 15;
const STABLE_MS = 30_000;
const ENDED_FAST_RETRIES = 5;
const ENDED_FAST_MS = 2_000;
const ENDED_SLOW_MS = 10_000;

/** Plays one airing of a channel. The parent must use a new `key` for each airing. */
export function VideoPlayer({ airing, onRefresh, onPlaybackError, onStable }: Props) {
  const { program } = airing;
  const containerRef = useRef<HTMLDivElement>(null);
  const videoRef = useRef<HTMLVideoElement>(null);
  const stableTimer = useRef<number>();
  const [playing, setPlaying] = useState(false);
  const [muted, setMuted] = useState(false);
  const [volume, setVolume] = useState(1);
  const [needsGesture, setNeedsGesture] = useState(false);
  const [isFullscreen, setIsFullscreen] = useState(false);
  const [ended, setEnded] = useState(false);
  // The viewer paused: the video left the channel's clock until "Ir ao vivo".
  const [detached, setDetached] = useState(false);

  const livePosition = useCallback(
    () => airing.program.offset_seconds + (Date.now() - airing.fetchedAt) / 1000,
    [airing],
  );

  function play() {
    videoRef.current
      ?.play()
      .then(() => setNeedsGesture(false))
      .catch((e: unknown) => {
        // Only a blocked autoplay needs a click; real failures come through onError.
        if (e instanceof DOMException && e.name === "NotAllowedError") setNeedsGesture(true);
      });
  }

  const goLive = useCallback(() => {
    const video = videoRef.current;
    if (!video) return;
    setDetached(false);
    // Seek and play right away, while the click still counts as a gesture.
    video.currentTime = livePosition();
    play();
    void onRefresh();
  }, [livePosition, onRefresh]);

  // Same airing, fresher answer: correct the position if it drifted.
  useEffect(() => {
    const video = videoRef.current;
    if (!video || detached || video.ended || video.readyState < HTMLMediaElement.HAVE_METADATA) {
      return;
    }
    const live = livePosition();
    if (Math.abs(video.currentTime - live) > MAX_DRIFT_SECONDS) video.currentTime = live;
    // Runs per answer only: resuming after a pause must not jump by itself.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [airing]);

  // Follow changes made on the server (e.g. a skipped episode).
  useEffect(() => {
    if (detached || ended) return;
    const timer = window.setInterval(() => {
      if (!document.hidden) void onRefresh();
    }, POLL_MS);
    return () => window.clearInterval(timer);
  }, [detached, ended, onRefresh]);

  // Coming back to the tab: catch up with the channel, unless the viewer left it paused.
  useEffect(() => {
    const onVisible = () => {
      if (document.hidden) return;
      if (!detached) void onRefresh();
      else if (!videoRef.current?.paused) goLive();
    };
    document.addEventListener("visibilitychange", onVisible);
    return () => document.removeEventListener("visibilitychange", onVisible);
  }, [detached, goLive, onRefresh]);

  // The file may end a little before its slot: wait for the next program.
  useEffect(() => {
    if (!ended) return;
    let timer = 0;
    let attempts = 0;
    let active = true;
    const check = async () => {
      await onRefresh();
      if (!active) return;
      attempts++;
      timer = window.setTimeout(
        check,
        attempts < ENDED_FAST_RETRIES ? ENDED_FAST_MS : ENDED_SLOW_MS,
      );
    };
    void check();
    return () => {
      active = false;
      window.clearTimeout(timer);
    };
  }, [ended, onRefresh]);

  useEffect(() => {
    const onChange = () => setIsFullscreen(Boolean(document.fullscreenElement));
    document.addEventListener("fullscreenchange", onChange);
    return () => document.removeEventListener("fullscreenchange", onChange);
  }, []);

  useEffect(() => () => window.clearTimeout(stableTimer.current), []);

  function onMetadata() {
    if (videoRef.current) videoRef.current.currentTime = livePosition();
    play();
  }

  function onPlay() {
    setPlaying(true);
    window.clearTimeout(stableTimer.current);
    stableTimer.current = window.setTimeout(onStable, STABLE_MS);
  }

  function onPause() {
    setPlaying(false);
    window.clearTimeout(stableTimer.current);
  }

  function togglePlay() {
    const video = videoRef.current;
    if (!video) return;
    if (!video.paused) {
      setDetached(true);
      video.pause();
    } else if (detached) {
      play(); // from where it was paused; "Ir ao vivo" catches up
    } else {
      goLive();
    }
  }

  function toggleFullscreen() {
    // The whole screen, so that the overlays and the next program stay visible.
    const el = containerRef.current?.closest<HTMLElement>(".screen") ?? containerRef.current;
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

  const label = episodeLabel(program.content_type, program.season, program.episode, program.title);

  return (
    <div ref={containerRef} className="player">
      <video
        ref={videoRef}
        className="player__video"
        src={mediaUrl(program.video_url)}
        onLoadedMetadata={onMetadata}
        onPlay={onPlay}
        onPause={onPause}
        onEnded={() => setEnded(true)}
        onError={onPlaybackError}
        playsInline
      />

      <div className="player__info">
        <Link to="/" className="player__back">
          ← Canais
        </Link>
        {detached ? (
          <button className="player__golive" onClick={goLive}>
            ● Ir ao vivo
          </button>
        ) : (
          <span className="player__live">● AO VIVO</span>
        )}
        <span className="player__label">
          <strong>{program.channel_name}</strong> · {label}
        </span>
      </div>

      {ended && <div className="player__notice">Aguardando o próximo programa…</div>}

      {needsGesture && (
        <button className="player__gesture" onClick={goLive} aria-label="Reproduzir">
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
