import type { ScanResult } from "../api/admin";

export function ScanReport({ result, title }: { result: ScanResult; title?: string }) {
  return (
    <div className="card report">
      {title && <strong>{title}</strong>}
      <ul>
        <li>Arquivos de vídeo encontrados: {result.files_scanned}</li>
        {result.series_created > 0 && <li>Canais criados: {result.series_created}</li>}
        <li>Temporadas criadas: {result.seasons_created}</li>
        <li>Episódios/vídeos cadastrados: {result.episodes_created}</li>
        <li>Episódios/vídeos atualizados: {result.episodes_updated}</li>
        <li>Voltaram a ficar disponíveis: {result.episodes_restored}</li>
        <li>Ficaram indisponíveis: {result.episodes_unavailable}</li>
        <li>Erros: {result.errors.length}</li>
      </ul>
      {result.errors.length > 0 && (
        <ul className="error">
          {result.errors.map((err, i) => (
            <li key={i}>{err}</li>
          ))}
        </ul>
      )}
      {result.warnings.length > 0 && (
        <ul className="warning">
          {result.warnings.map((warning, i) => (
            <li key={i}>{warning}</li>
          ))}
        </ul>
      )}
    </div>
  );
}
