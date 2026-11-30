import { useState } from "react";
import { Link } from "react-router-dom";

import { listMediaFolders, scanLibrary, type ScanResult } from "../../api/admin";
import { ScanReport } from "../../components/ScanReport";
import { useAsync } from "../../hooks/useAsync";

export function Library() {
  const { data: media, error: mediaError, reload } = useAsync(listMediaFolders);
  const [result, setResult] = useState<ScanResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [running, setRunning] = useState(false);

  async function runScan() {
    setRunning(true);
    setError(null);
    setResult(null);
    try {
      setResult(await scanLibrary());
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setRunning(false);
      reload();
    }
  }

  const root = media?.media_root ?? "/media";

  return (
    <div>
      <h1>Biblioteca</h1>
      <div className="card help">
        <p>
          <code>{root}</code> é o caminho da biblioteca <strong>dentro do container</strong>, não
          uma pasta do seu computador. A pasta do computador precisa estar montada no Docker (por
          padrão, <code>random-tv/media</code>; mude com <code>MEDIA_HOST_DIR</code> no{" "}
          <code>.env</code>). Uma pasta fora dessa montagem não fica visível para a aplicação.
        </p>
        <p className="muted">
          A montagem é somente leitura: o scan lê os metadados com ffprobe e nunca altera, move ou
          converte os vídeos.
        </p>
      </div>

      <p className="muted">
        Escaneia todos os canais e cadastra como série as pastas da raiz que ainda não pertencem a
        um canal. Para escolher o nome e o tipo antes, use <Link to="/admin/series">Canais</Link>.
      </p>
      <button onClick={runScan} disabled={running}>
        {running ? "Escaneando…" : "Escanear biblioteca"}
      </button>

      {error && <p className="error">{error}</p>}
      {result && <ScanReport result={result} title="Resultado do scan" />}

      <h3>Pastas visíveis em {root}</h3>
      {mediaError && <p className="error">{mediaError}</p>}
      {media && media.folders.length === 0 && (
        <p className="muted">Nenhuma pasta. Verifique a montagem no Docker.</p>
      )}
      {media && media.folders.length > 0 && (
        <table className="table">
          <thead>
            <tr>
              <th>Pasta</th>
              <th>Vídeos</th>
              <th>Canal</th>
            </tr>
          </thead>
          <tbody>
            {media.folders.map((folder) => (
              <tr key={folder.path}>
                <td>
                  <code>{folder.path}</code>
                </td>
                <td>{folder.video_count}</td>
                <td>{folder.channel ?? <span className="muted">—</span>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}
