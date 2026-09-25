import { Link } from "react-router-dom";

import { VideoPlayer } from "../components/VideoPlayer";
import { useAuth } from "../auth/AuthContext";
import { useChannel } from "../hooks/useChannel";

export function Player() {
  const { program, error, loading, reload } = useChannel();
  const { user, logout } = useAuth();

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

      {!loading && error && (
        <div className="center-screen column">
          <p className="error">{error}</p>
          <button onClick={() => void reload()}>Tentar novamente</button>
        </div>
      )}

      {!loading && !error && program && (
        <VideoPlayer
          key={`${program.episode_id}-${program.started_at}`}
          program={program}
          onEnded={() => void reload()}
        />
      )}
    </div>
  );
}
