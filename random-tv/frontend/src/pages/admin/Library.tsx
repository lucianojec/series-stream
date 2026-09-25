import { useState } from "react";

import { scanLibrary, type ScanResult } from "../../api/admin";

export function Library() {
  const [result, setResult] = useState<ScanResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [running, setRunning] = useState(false);

  async function runScan() {
    setRunning(true);
    setError(null);
    try {
      setResult(await scanLibrary());
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setRunning(false);
    }
  }

  return (
    <div>
      <h1>Biblioteca</h1>
      <p className="muted">
        Percorre <code>/media</code> e cadastra séries e episódios usando ffprobe. Não altera os
        vídeos.
      </p>
      <button onClick={runScan} disabled={running}>
        {running ? "Escaneando…" : "Escanear biblioteca"}
      </button>

      {error && <p className="error">{error}</p>}

      {result && (
        <div className="card" style={{ marginTop: "1rem" }}>
          <ul>
            <li>Arquivos analisados: {result.files_scanned}</li>
            <li>Séries criadas: {result.series_created}</li>
            <li>Temporadas criadas: {result.seasons_created}</li>
            <li>Episódios criados: {result.episodes_created}</li>
            <li>Episódios atualizados: {result.episodes_updated}</li>
            <li>Erros: {result.errors.length}</li>
          </ul>
          {result.errors.length > 0 && (
            <ul className="error">
              {result.errors.map((err, i) => (
                <li key={i}>{err}</li>
              ))}
            </ul>
          )}
        </div>
      )}
    </div>
  );
}
