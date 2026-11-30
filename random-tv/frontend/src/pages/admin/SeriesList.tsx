import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";

import {
  createSeries,
  listSeries,
  scanSeries,
  updateSeries,
  type ChannelScanResult,
  type SeriesAdmin,
} from "../../api/admin";
import { ChannelStatus } from "../../components/ChannelStatus";
import { FolderInput } from "../../components/FolderInput";
import { ScanReport } from "../../components/ScanReport";
import { useAsync } from "../../hooks/useAsync";
import type { ContentType } from "../../types";
import { contentTypeLabels, formatDateTime } from "../../utils/format";

export function SeriesList() {
  const { data, error, reload } = useAsync(listSeries);
  const [name, setName] = useState("");
  const [contentType, setContentType] = useState<ContentType>("series");
  const [folder, setFolder] = useState("");
  const [enabled, setEnabled] = useState(true);
  const [busy, setBusy] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [result, setResult] = useState<ChannelScanResult | null>(null);
  // Remounting the folder field refreshes its suggestions.
  const [formVersion, setFormVersion] = useState(0);

  async function act(label: string, action: () => Promise<void>) {
    setBusy(label);
    setActionError(null);
    try {
      await action();
    } catch (e) {
      setActionError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(null);
      reload();
    }
  }

  async function scan(channel: SeriesAdmin) {
    setResult(null);
    setResult(await scanSeries(channel.id));
  }

  function onCreate(event: FormEvent) {
    event.preventDefault();
    void act("Cadastrando e escaneando a pasta…", async () => {
      const channel = await createSeries({
        name,
        content_type: contentType,
        folder_path: folder,
        enabled,
      });
      setName("");
      setFolder("");
      setEnabled(true);
      setFormVersion((n) => n + 1);
      await scan(channel);
    });
  }

  return (
    <div>
      <h1>Canais</h1>
      <p className="muted">
        Cada canal é uma série ou uma coleção de documentários, com programação própria.
      </p>

      <form className="card form" onSubmit={onCreate}>
        <strong>Novo canal</strong>
        <label className="field">
          Nome de exibição
          <input
            value={name}
            onChange={(e) => setName(e.target.value)}
            placeholder="Friends"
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
        <FolderInput key={formVersion} value={folder} onChange={setFolder} />
        <label className="check">
          <input
            type="checkbox"
            checked={enabled}
            onChange={(e) => setEnabled(e.target.checked)}
          />
          Habilitar o canal
        </label>
        <div>
          <button type="submit" disabled={busy !== null}>
            Cadastrar e escanear
          </button>
        </div>
      </form>

      {busy && <p>{busy}</p>}
      {actionError && <p className="error">{actionError}</p>}
      {result && (
        <div>
          <p>
            {result.channel.name}:{" "}
            <ChannelStatus status={result.channel.status} enabled={result.channel.enabled} />
            {result.channel.status !== "ready" && (
              <span className="warning">
                {" "}
                O canal está pendente e não aparece para assistir até que um scan encontre vídeos.
              </span>
            )}
          </p>
          <ScanReport result={result} title="Resultado do scan" />
        </div>
      )}

      {error && <p className="error">{error}</p>}
      {!data && !error && <p>Carregando…</p>}
      {data && data.length === 0 && (
        <p className="muted">Nenhum canal. Cadastre um acima ou escaneie a biblioteca.</p>
      )}
      {data && data.length > 0 && (
        <table className="table">
          <thead>
            <tr>
              <th>Canal</th>
              <th>Pasta</th>
              <th>Estado</th>
              <th>Vídeos disponíveis</th>
              <th>Último scan</th>
              <th>Habilitado</th>
              <th></th>
            </tr>
          </thead>
          <tbody>
            {data.map((s) => (
              <tr key={s.id}>
                <td>
                  {s.name}
                  <div className="muted">{contentTypeLabels[s.content_type]}</div>
                </td>
                <td>
                  <code>{s.folder_path}</code>
                </td>
                <td>
                  <ChannelStatus status={s.status} enabled={s.enabled} />
                </td>
                <td>
                  {s.available_count} de {s.episode_count}
                </td>
                <td>
                  {formatDateTime(s.last_scan_at)}
                  {s.last_scan_warnings.length > 0 && (
                    <div className="warning">{s.last_scan_warnings.length} aviso(s)</div>
                  )}
                </td>
                <td>
                  <input
                    type="checkbox"
                    checked={s.enabled}
                    disabled={busy !== null}
                    aria-label={`Habilitar ${s.name}`}
                    onChange={(e) => {
                      const value = e.target.checked;
                      void act("Salvando…", async () => {
                        await updateSeries(s.id, { enabled: value });
                      });
                    }}
                  />
                </td>
                <td>
                  <div className="row-form">
                    <button
                      className="link"
                      disabled={busy !== null}
                      onClick={() => void act(`Escaneando ${s.name}…`, () => scan(s))}
                    >
                      Escanear
                    </button>
                    <Link to={`/admin/series/${s.id}`}>Detalhes</Link>
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}
