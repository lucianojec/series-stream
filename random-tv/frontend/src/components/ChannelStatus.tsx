import type { ChannelStatus as Status } from "../api/admin";

const labels: Record<Status, string> = {
  ready: "Pronto para assistir",
  waiting_files: "Aguardando arquivos",
  folder_missing: "Pasta não encontrada",
  all_disabled: "Todos os vídeos desabilitados",
  media_unavailable: "Raiz de mídia inacessível",
};

export function ChannelStatus({ status, enabled }: { status: Status; enabled: boolean }) {
  return (
    <span>
      <span className={`badge badge--${status === "ready" ? "ok" : "warn"}`}>{labels[status]}</span>
      {!enabled && <span className="badge">Desabilitado</span>}
    </span>
  );
}
