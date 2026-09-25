import { Link } from "react-router-dom";

import { listSeries, updateSeries } from "../../api/admin";
import { useAsync } from "../../hooks/useAsync";

export function SeriesList() {
  const { data, error, loading, reload } = useAsync(listSeries);

  async function toggle(id: number, enabled: boolean) {
    await updateSeries(id, { enabled });
    reload();
  }

  async function setWeight(id: number, weight: number) {
    await updateSeries(id, { weight });
    reload();
  }

  if (loading) return <p>Carregando…</p>;
  if (error) return <p className="error">{error}</p>;

  return (
    <div>
      <h1>Séries</h1>
      {data && data.length === 0 && (
        <p className="muted">Nenhuma série. Escaneie a biblioteca primeiro.</p>
      )}
      <table className="table">
        <thead>
          <tr>
            <th>Série</th>
            <th>Temporadas</th>
            <th>Episódios</th>
            <th>Peso</th>
            <th>Habilitada</th>
            <th></th>
          </tr>
        </thead>
        <tbody>
          {data?.map((s) => (
            <tr key={s.id}>
              <td>{s.name}</td>
              <td>{s.season_count}</td>
              <td>{s.episode_count}</td>
              <td>
                <input
                  type="number"
                  min={1}
                  defaultValue={s.weight}
                  className="w-16"
                  onBlur={(e) => setWeight(s.id, Number(e.target.value))}
                />
              </td>
              <td>
                <input
                  type="checkbox"
                  checked={s.enabled}
                  onChange={(e) => toggle(s.id, e.target.checked)}
                />
              </td>
              <td>
                <Link to={`/admin/series/${s.id}`}>Temporadas / Episódios</Link>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
