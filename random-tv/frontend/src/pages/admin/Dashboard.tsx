import { Link } from "react-router-dom";

import { getDashboard, type ProgramSummary } from "../../api/admin";
import { ChannelStatus } from "../../components/ChannelStatus";
import { useAsync } from "../../hooks/useAsync";
import type { ContentType } from "../../types";
import { contentTypeLabels, countLabel, episodeLabel, formatTime } from "../../utils/format";

function Program({ program, type }: { program: ProgramSummary | null; type: ContentType }) {
  if (!program) return <span className="muted">Sem programação.</span>;
  return (
    <span>
      {episodeLabel(type, program.season, program.episode, program.title)}{" "}
      <span className="muted">
        {formatTime(program.started_at)} – {formatTime(program.ends_at)}
      </span>
    </span>
  );
}

export function Dashboard() {
  const { data, error, loading, reload } = useAsync(getDashboard);

  if (error) return <p className="error">{error}</p>;
  if (!data) return <p>Carregando…</p>;

  return (
    <div>
      <div className="row-between">
        <h1>Dashboard</h1>
        <button onClick={reload} disabled={loading}>
          Atualizar
        </button>
      </div>
      <div className="cards">
        <div className="card stat">
          <h3>Canais</h3>
          <p className="big">{data.series_count}</p>
        </div>
        <div className="card stat">
          <h3>Episódios e vídeos</h3>
          <p className="big">{data.episode_count}</p>
        </div>
        <div className="card stat">
          <h3>Horas na biblioteca</h3>
          <p className="big">{data.library_hours}h</p>
        </div>
      </div>

      <h3>Canais agora</h3>
      {data.channels.length === 0 && (
        <p className="muted">
          Nenhum canal. <Link to="/admin/series">Cadastre o primeiro.</Link>
        </p>
      )}
      <div className="cards cards--wide">
        {data.channels.map((channel) => (
          <div key={channel.id} className="card stat">
            <div className="row-between">
              <strong>{channel.name}</strong>
              <ChannelStatus status={channel.status} enabled={channel.enabled} />
            </div>
            <p className="muted">
              {contentTypeLabels[channel.content_type]} ·{" "}
              {countLabel(channel.content_type, channel.available_count)}
            </p>
            <h3>Agora</h3>
            <Program program={channel.current} type={channel.content_type} />
            <h3 className="spaced">A seguir</h3>
            <Program program={channel.next} type={channel.content_type} />
            <p>
              <Link to={`/admin/schedule?channel=${channel.id}`}>Ver programação</Link>
            </p>
          </div>
        ))}
      </div>
    </div>
  );
}
