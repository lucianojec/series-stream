import { useState, type FormEvent } from "react";

import { createUser, deleteUser, listUsers, updateUser } from "../../api/admin";
import { useAsync } from "../../hooks/useAsync";
import type { Role } from "../../types";

export function Users() {
  const { data, error, loading, reload } = useAsync(listUsers);
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [role, setRole] = useState<Role>("VIEWER");
  const [formError, setFormError] = useState<string | null>(null);

  async function onCreate(event: FormEvent) {
    event.preventDefault();
    setFormError(null);
    try {
      await createUser({ username, password, role });
      setUsername("");
      setPassword("");
      setRole("VIEWER");
      reload();
    } catch (e) {
      setFormError(e instanceof Error ? e.message : String(e));
    }
  }

  async function onToggleActive(id: number, active: boolean) {
    await updateUser(id, { active });
    reload();
  }

  async function onChangeRole(id: number, newRole: Role) {
    await updateUser(id, { role: newRole });
    reload();
  }

  async function onDelete(id: number) {
    try {
      await deleteUser(id);
      reload();
    } catch (e) {
      setFormError(e instanceof Error ? e.message : String(e));
    }
  }

  if (loading) return <p>Carregando…</p>;
  if (error) return <p className="error">{error}</p>;

  return (
    <div>
      <h1>Usuários</h1>

      <form className="card row-form" onSubmit={onCreate}>
        <input
          placeholder="Usuário"
          value={username}
          onChange={(e) => setUsername(e.target.value)}
          required
        />
        <input
          placeholder="Senha"
          type="password"
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          required
        />
        <select value={role} onChange={(e) => setRole(e.target.value as Role)}>
          <option value="VIEWER">VIEWER</option>
          <option value="ADMIN">ADMIN</option>
        </select>
        <button type="submit">Criar usuário</button>
      </form>
      {formError && <p className="error">{formError}</p>}

      <table className="table">
        <thead>
          <tr>
            <th>Usuário</th>
            <th>Papel</th>
            <th>Ativo</th>
            <th></th>
          </tr>
        </thead>
        <tbody>
          {data?.map((u) => (
            <tr key={u.id}>
              <td>{u.username}</td>
              <td>
                <select
                  value={u.role}
                  onChange={(e) => onChangeRole(u.id, e.target.value as Role)}
                >
                  <option value="VIEWER">VIEWER</option>
                  <option value="ADMIN">ADMIN</option>
                </select>
              </td>
              <td>
                <input
                  type="checkbox"
                  checked={u.active}
                  onChange={(e) => onToggleActive(u.id, e.target.checked)}
                />
              </td>
              <td>
                <button className="link danger" onClick={() => onDelete(u.id)}>
                  Excluir
                </button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
