import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useParams } from "react-router-dom";

import { useAuth } from "../auth/AuthContext";
import { VideoPlayer } from "../components/VideoPlayer";
import { useChannel } from "../hooks/useChannel";

const PLAYBACK_ERROR =
  "Não foi possível reproduzir este vídeo. Ele pode ter sido removido ou estar em um formato " +
  "que o navegador não suporta.";

export function Player() {
  const { channelId } = useParams();
  // A new channel starts from a clean player.
  return <ChannelPlayer key={channelId} channelId={Number(channelId)} />;
}

function ChannelPlayer({ channelId }: { channelId: number }) {
  const { airing, error, unauthorized, loading, refresh } = useChannel(channelId);
  const { user, logout } = useAuth();
  const [playbackError, setPlaybackError] = useState(false);
  // Changing it loads the video again even if the program is the same.
  const [attempt, setAttempt] = useState(0);
  const failures = useRef(0);

  useEffect(() => {
    if (unauthorized) logout();
  }, [unauthorized, logout]);

  const onPlaybackError = useCallback(() => {
    failures.current++;
    if (failures.current > 1) {
      // Already refreshed once: no more automatic attempts.
      setPlaybackError(true);
      return;
    }
    // The file may be gone; asking again makes the server check it and move on.
    void refresh().then(() => setAttempt((n) => n + 1));
  }, [refresh]);

  const onStable = useCallback(() => {
    failures.current = 0;
  }, []);

  async function retry() {
    failures.current = 0;
    await refresh();
    setAttempt((n) => n + 1);
    setPlaybackError(false);
  }

  const message = playbackError && airing ? PLAYBACK_ERROR : airing ? null : error;

  return (
    <div className="screen">
      <header className="topbar">
        <span className="brand small">
          random<span>tv</span>
        </span>
        <div className="topbar__right">
          {user?.role === "ADMIN" && <Link to="/admin">Admin</Link>}
          <span className="muted">{user?.username}</span>
          <button className="link" onClick={logout}>
            Sair
          </button>
        </div>
      </header>

      {loading && <div className="center-screen">Carregando programação…</div>}

      {!loading && message && (
        <div className="center-screen column">
          <p className="error">{message}</p>
          <div className="actions">
            <button onClick={() => void retry()}>Tentar novamente</button>
            <Link className="button" to="/">
              Voltar aos canais
            </Link>
          </div>
        </div>
      )}

      {!loading && !message && airing && (
        <VideoPlayer
          key={`${airing.program.episode_id}-${airing.program.started_at}-${attempt}`}
          airing={airing}
          onRefresh={refresh}
          onPlaybackError={onPlaybackError}
          onStable={onStable}
        />
      )}
    </div>
  );
}
