import { useState } from "react";

import { getSchedule, skipCurrent } from "../../api/admin";
import { useAsync } from "../../hooks/useAsync";
import { formatTime } from "../../utils/format";

export function Schedule() {
  const { data, error, loading, reload } = useAsync(() => getSchedule(50));
  const [skipping, setSkipping] = useState(false);

  async function onSkip() {
    setSkipping(true);
    try {
      await skipCurrent();
      reload();
    } finally {
      setSkipping(false);
    }
  }

  if (loading) return <p>Carregando…</p>;
  if (error) return <p className="error">{error}</p>;

  const [now, ...rest] = data ?? [];

  return (
    <div>
      <div className="row-between">
        <h1>Programação</h1>
        <button className="danger" onClick={onSkip} disabled={skipping || !now}>
          {skipping ? "Pulando…" : "PULAR EPISÓDIO"}
        </button>
      </div>

      {now && (
        <div className="card now">
          <span className="player__live">● AGORA</span>
          <div>
            <strong>{now.series}</strong> — T{now.season} E{now.episode}
            {now.title ? ` · ${now.title}` : ""}
          </div>
          <div className="muted">
            {formatTime(now.start_time)} – {formatTime(now.end_time)}
          </div>
        </div>
      )}

      <h3>A seguir</h3>
      <table className="table">
        <thead>
          <tr>
            <th>Início</th>
            <th>Fim</th>
            <th>Série</th>
            <th>Episódio</th>
          </tr>
        </thead>
        <tbody>
          {rest.map((item) => (
            <tr key={item.id}>
              <td>{formatTime(item.start_time)}</td>
              <td>{formatTime(item.end_time)}</td>
              <td>{item.series}</td>
              <td>
                T{item.season} E{item.episode}
                {item.title ? ` · ${item.title}` : ""}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
