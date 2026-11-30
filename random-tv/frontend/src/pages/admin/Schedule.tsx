import { useState } from "react";
import { useSearchParams } from "react-router-dom";

import { getSchedule, listSeries, skipCurrent, type SeriesAdmin } from "../../api/admin";
import { useAsync } from "../../hooks/useAsync";
import { episodeLabel, formatTime } from "../../utils/format";

export function Schedule() {
  const { data: channels, error } = useAsync(listSeries);
  const [params, setParams] = useSearchParams();

  if (error) return <p className="error">{error}</p>;
  if (!channels) return <p>Carregando…</p>;

  const selected =
    channels.find((channel) => channel.id === Number(params.get("channel"))) ?? channels[0];

  return (
    <div>
      <h1>Programação</h1>
      {!selected && <p className="muted">Nenhum canal cadastrado.</p>}
      {selected && (
        <>
          <label className="field field--inline">
            Canal
            <select
              value={selected.id}
              onChange={(e) => setParams({ channel: e.target.value }, { replace: true })}
            >
              {channels.map((channel) => (
                <option key={channel.id} value={channel.id}>
                  {channel.name}
                  {channel.enabled ? "" : " (desabilitado)"}
                </option>
              ))}
            </select>
          </label>
          <ChannelSchedule key={selected.id} channel={selected} />
        </>
      )}
    </div>
  );
}

function ChannelSchedule({ channel }: { channel: SeriesAdmin }) {
  const { data, error, reload } = useAsync(() => getSchedule(channel.id, 50), [channel.id]);
  const [skipping, setSkipping] = useState(false);
  const [skipError, setSkipError] = useState<string | null>(null);

  async function onSkip() {
    setSkipping(true);
    setSkipError(null);
    try {
      await skipCurrent(channel.id);
    } catch (e) {
      setSkipError(e instanceof Error ? e.message : String(e));
    } finally {
      setSkipping(false);
      reload();
    }
  }

  if (error) return <p className="error">{error}</p>;
  if (!data) return <p>Carregando…</p>;

  const [now, ...rest] = data;
  if (!now) return <p className="muted">Nenhum vídeo disponível no momento.</p>;

  const label = (item: (typeof data)[number]) =>
    episodeLabel(channel.content_type, item.season, item.episode, item.title);

  return (
    <div>
      <div className="card now">
        <span className="player__live">● AGORA</span>
        <div>
          <strong>{channel.name}</strong> — {label(now)}
        </div>
        <div className="muted">
          {formatTime(now.start_time)} – {formatTime(now.end_time)}
        </div>
        <div>
          <button className="danger" onClick={onSkip} disabled={skipping}>
            {skipping ? "Pulando…" : "PULAR EPISÓDIO"}
          </button>
        </div>
        <div className="muted">
          Pula somente neste canal, para todos que o estão assistindo.
        </div>
        {skipError && <p className="error">{skipError}</p>}
      </div>

      <h3>A seguir</h3>
      <table className="table">
        <thead>
          <tr>
            <th>Início</th>
            <th>Fim</th>
            <th>{channel.content_type === "series" ? "Episódio" : "Vídeo"}</th>
          </tr>
        </thead>
        <tbody>
          {rest.map((item) => (
            <tr key={item.id}>
              <td>{formatTime(item.start_time)}</td>
              <td>{formatTime(item.end_time)}</td>
              <td>{label(item)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
