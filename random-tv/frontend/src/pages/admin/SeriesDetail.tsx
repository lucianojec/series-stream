import { useParams } from "react-router-dom";

import { getSeries, updateEpisode } from "../../api/admin";
import { useAsync } from "../../hooks/useAsync";
import { formatDuration } from "../../utils/format";

export function SeriesDetail() {
  const { id } = useParams();
  const seriesId = Number(id);
  const { data, error, loading, reload } = useAsync(() => getSeries(seriesId), [seriesId]);

  async function toggleEpisode(episodeId: number, enabled: boolean) {
    await updateEpisode(episodeId, { enabled });
    reload();
  }

  if (loading) return <p>Carregando…</p>;
  if (error) return <p className="error">{error}</p>;
  if (!data) return null;

  const seasons = [...new Set(data.episodes.map((e) => e.season_number))].sort((a, b) => a - b);

  return (
    <div>
      <h1>{data.name}</h1>
      <p className="muted">
        {data.slug} · {data.enabled ? "habilitada" : "desabilitada"}
      </p>

      {seasons.map((season) => (
        <section key={season}>
          <h3>Temporada {season}</h3>
          <table className="table">
            <thead>
              <tr>
                <th>Ep.</th>
                <th>Título</th>
                <th>Duração</th>
                <th>Resolução</th>
                <th>Codecs</th>
                <th>Habilitado</th>
              </tr>
            </thead>
            <tbody>
              {data.episodes
                .filter((e) => e.season_number === season)
                .map((e) => (
                  <tr key={e.id}>
                    <td>{e.episode_number}</td>
                    <td>{e.title ?? "—"}</td>
                    <td>{formatDuration(e.duration_seconds)}</td>
                    <td>{e.width && e.height ? `${e.width}×${e.height}` : "—"}</td>
                    <td>
                      {e.video_codec ?? "?"} / {e.audio_codec ?? "?"}
                    </td>
                    <td>
                      <input
                        type="checkbox"
                        checked={e.enabled}
                        onChange={(ev) => toggleEpisode(e.id, ev.target.checked)}
                      />
                    </td>
                  </tr>
                ))}
            </tbody>
          </table>
        </section>
      ))}
    </div>
  );
}
