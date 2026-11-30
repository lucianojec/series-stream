import { NavLink, Outlet } from "react-router-dom";

import { useAuth } from "../../auth/AuthContext";

export function AdminLayout() {
  const { user, logout } = useAuth();

  return (
    <div className="admin">
      <aside className="admin__side">
        <div className="brand small">
          random<span>tv</span> · admin
        </div>
        <nav className="admin__nav">
          <NavLink to="/admin" end>
            Dashboard
          </NavLink>
          <NavLink to="/admin/series">Canais</NavLink>
          <NavLink to="/admin/library">Biblioteca</NavLink>
          <NavLink to="/admin/schedule">Programação</NavLink>
          <NavLink to="/admin/users">Usuários</NavLink>
          <NavLink to="/admin/settings">Configurações</NavLink>
        </nav>
        <div className="admin__foot">
          <NavLink to="/">▶ Assistir</NavLink>
          <span className="muted">{user?.username}</span>
          <button className="link" onClick={logout}>
            Sair
          </button>
        </div>
      </aside>
      <main className="admin__main">
        <Outlet />
      </main>
    </div>
  );
}
