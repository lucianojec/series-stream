import { useEffect, useState, type FormEvent } from "react";
import { Link, useParams } from "react-router-dom";

import {
  getSeries,
  scanSeries,
  updateEpisode,
  updateSeries,
  type ScanResult,
} from "../../api/admin";
import { ChannelStatus } from "../../components/ChannelStatus";
import { FolderInput } from "../../components/FolderInput";
import { ScanReport } from "../../components/ScanReport";
import { useAsync } from "../../hooks/useAsync";
import type { ContentType } from "../../types";
import { contentTypeLabels, formatDateTime, formatDuration } from "../../utils/format";

export function SeriesDetail() {
  const { id } = useParams();
  const seriesId = Number(id);
  const { data, error, reload } = useAsync(() => getSeries(seriesId), [seriesId]);
  const [name, setName] = useState("");
  const [contentType, setContentType] = useState<ContentType>("series");
  const [folder, setFolder] = useState("");
  const [busy, setBusy] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);
  const [result, setResult] = useState<ScanResult | null>(null);

  // Fill the form with the saved values, without undoing edits when only the list reloads.
  const saved = data ? `${data.name}|${data.content_type}|${data.folder_path}` : null;
  useEffect(() => {
    if (!data) return;
    setName(data.name);
    setContentType(data.content_type);
    setFolder(data.folder_path);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [saved]);

  async function act(action: () => Promise<void>) {
    setBusy(true);
    setActionError(null);
    try {
      await action();
    } catch (e) {
      setActionError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
      reload();
    }
  }

  async function scan() {
    setResult(null);
    setResult(await scanSeries(seriesId));
  }

  function onSave(event: FormEvent) {
    event.preventDefault();
    void act(async () => {
      const rescan = folder !== data?.folder_path || contentType !== data?.content_type;
      await updateSeries(seriesId, { name, content_type: contentType, folder_path: folder });
      if (rescan) await scan();
    });
  }

  if (!data) return error ? <p className="error">{error}</p> : <p>Carregando…</p>;

  const isSeries = data.content_type === "series";
  const seasons = [...new Set(data.episodes.map((e) => e.season_number))].sort((a, b) => a - b);

  return (
    <div>
      <p>
        <Link to="/admin/series">← Canais</Link>
      </p>
      <div className="row-between">
        <h1>{data.name}</h1>
        <button onClick={() => void act(scan)} disabled={busy}>
          {busy ? "Aguarde…" : "Escanear pasta"}
        </button>
      </div>
      <p className="muted">
        {contentTypeLabels[data.content_type]} · {data.available_count} de {data.episode_count}{" "}
        vídeos disponíveis · último scan: {formatDateTime(data.last_scan_at)}
      </p>
      <p>
        <ChannelStatus status={data.status} enabled={data.enabled} />
      </p>

      <form className="card form" onSubmit={onSave}>
        <label className="field">
          Nome de exibição
          <input
            value={name}
            onChange={(e) => setName(e.target.value)}
            maxLength={255}
            required
          />
        </label>
        <label className="field">
          Tipo
          <select
            value={contentType}
            onChange={(e) => setContentType(e.target.value as ContentType)}
          >
            <option value="series">Série</option>
            <option value="documentary">Coleção de documentários</option>
          </select>
        </label>
        <FolderInput value={folder} onChange={setFolder} />
        <div>
          <button type="submit" disabled={busy}>
            Salvar
          </button>
        </div>
      </form>

      {actionError && <p className="error">{actionError}</p>}
      {result && <ScanReport result={result} title="Resultado do scan" />}

      {!result && data.last_scan_warnings.length > 0 && (
        <div className="card report">
          <strong>Avisos do último scan</strong>
          <ul className="warning">
            {data.last_scan_warnings.map((warning, i) => (
              <li key={i}>{warning}</li>
            ))}
          </ul>
        </div>
      )}

      {seasons.map((season) => (
        <section key={season}>
          <h3>{isSeries ? `Temporada ${season}` : "Vídeos"}</h3>
          <table className="table">
            <thead>
              <tr>
                <th>{isSeries ? "Ep." : "Nº"}</th>
                <th>Título</th>
                <th>Duração</th>
                <th>Resolução</th>
                <th>Codecs</th>
                <th>Arquivo</th>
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
                    <td title={e.file_path}>
                      {e.available ? (
                        "Disponível"
                      ) : (
                        <span className="warning">Indisponível</span>
                      )}
                    </td>
                    <td>
                      <input
                        type="checkbox"
                        checked={e.enabled}
                        disabled={busy}
                        aria-label={`Habilitar ${e.title ?? e.episode_number}`}
                        onChange={(ev) => {
                          const value = ev.target.checked;
                          void act(async () => {
                            await updateEpisode(e.id, { enabled: value });
                          });
                        }}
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
