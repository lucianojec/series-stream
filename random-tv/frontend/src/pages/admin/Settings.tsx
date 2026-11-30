import { getSettings } from "../../api/admin";
import { useAsync } from "../../hooks/useAsync";

export function Settings() {
  const { data, error, loading } = useAsync(getSettings);

  if (loading) return <p>Carregando…</p>;
  if (error) return <p className="error">{error}</p>;
  if (!data) return null;

  return (
    <div>
      <h1>Configurações</h1>
      <p className="muted">Valores definidos por variáveis de ambiente (somente leitura).</p>
      <table className="table">
        <tbody>
          <tr>
            <td>Pasta de mídia (dentro do container)</td>
            <td>
              <code>{data.media_root}</code>
            </td>
          </tr>
          <tr>
            <td>Prefixo de URL da mídia</td>
            <td>
              <code>{data.media_url_prefix}</code>
            </td>
          </tr>
          <tr>
            <td>Expiração do token (min)</td>
            <td>{data.access_token_expire_minutes}</td>
          </tr>
          <tr>
            <td>Horizonte da programação por canal (h)</td>
            <td>{data.schedule_horizon_hours}</td>
          </tr>
          <tr>
            <td>Canais</td>
            <td>{data.series_count}</td>
          </tr>
          <tr>
            <td>Episódios</td>
            <td>{data.episode_count}</td>
          </tr>
          <tr>
            <td>Itens na programação (todos os canais)</td>
            <td>{data.scheduled_items}</td>
          </tr>
        </tbody>
      </table>
    </div>
  );
}
