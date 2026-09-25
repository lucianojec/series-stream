import { getDashboard, type ProgramSummary } from "../../api/admin";
import { useAsync } from "../../hooks/useAsync";
import { formatTime } from "../../utils/format";

function Program({ program }: { program: ProgramSummary | null }) {
  if (!program) return <p className="muted">Sem programação.</p>;
  return (
    <div>
      <strong>{program.series}</strong>
      <div className="muted">
        T{program.season} E{program.episode}
        {program.title ? ` · ${program.title}` : ""}
      </div>
      <div className="muted">
        {formatTime(program.started_at)} – {formatTime(program.ends_at)}
      </div>
    </div>
  );
}

export function Dashboard() {
  const { data, error, loading } = useAsync(getDashboard);

  if (loading) return <p>Carregando…</p>;
  if (error) return <p className="error">{error}</p>;
  if (!data) return null;

  return (
    <div>
      <h1>Dashboard</h1>
      <div className="cards">
        <div className="card stat">
          <h3>Agora</h3>
          <Program program={data.current} />
        </div>
        <div className="card stat">
          <h3>A seguir</h3>
          <Program program={data.next} />
        </div>
        <div className="card stat">
          <h3>Séries</h3>
          <p className="big">{data.series_count}</p>
        </div>
        <div className="card stat">
          <h3>Episódios</h3>
          <p className="big">{data.episode_count}</p>
        </div>
        <div className="card stat">
          <h3>Horas na biblioteca</h3>
          <p className="big">{data.library_hours}h</p>
        </div>
      </div>
    </div>
  );
}
