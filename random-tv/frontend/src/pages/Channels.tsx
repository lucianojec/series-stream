import { useEffect } from "react";
import { Link } from "react-router-dom";

import { ApiError, listChannels } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import { useAsync } from "../hooks/useAsync";
import { contentTypeLabels, countLabel, episodeLabel } from "../utils/format";

async function loadChannels() {
  try {
    return await listChannels();
  } catch (e) {
    if (e instanceof ApiError) throw e;
    throw new Error("Sem conexão com o servidor. Verifique a rede e tente novamente.");
  }
}

export function Channels() {
  const { user, logout } = useAuth();
  const { data, error, status, loading, reload } = useAsync(loadChannels);

  useEffect(() => {
    if (status === 401) logout();
  }, [status, logout]);

  return (
    <div className="channels">
      <header className="channels__top">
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

      <h1>O que você quer assistir?</h1>

      {loading && !data && <p>Carregando canais…</p>}

      {error && (
        <div className="channels__message">
          <p className="error">{error}</p>
          <button className="button" onClick={reload}>
            Tentar novamente
          </button>
        </div>
      )}

      {!error && data && data.length === 0 && (
        <div className="channels__message">
          <p>Nenhum canal disponível no momento.</p>
          <p className="muted">
            Um canal aparece aqui quando está habilitado e tem pelo menos um vídeo disponível.
          </p>
          <div className="actions">
            <button className="button" onClick={reload} disabled={loading}>
              Atualizar
            </button>
            {user?.role === "ADMIN" && (
              <Link className="button" to="/admin/series">
                Cadastrar canais
              </Link>
            )}
          </div>
        </div>
      )}

      {!error && data && data.length > 0 && (
        <div className="channels__grid">
          {data.map((channel) => (
            <Link key={channel.id} to={`/channels/${channel.id}`} className="card channel">
              <span className="channel__type">{contentTypeLabels[channel.content_type]}</span>
              <strong className="channel__name">{channel.name}</strong>
              <span className="muted">
                {countLabel(channel.content_type, channel.episode_count)}
              </span>
              <span className="channel__now">
                <span className="player__live">● AO VIVO</span>{" "}
                {episodeLabel(
                  channel.content_type,
                  channel.current_season,
                  channel.current_episode,
                  channel.current_title,
                )}
              </span>
            </Link>
          ))}
        </div>
      )}
    </div>
  );
}
