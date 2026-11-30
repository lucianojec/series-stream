import { Navigate, Route, Routes } from "react-router-dom";

import { ProtectedRoute } from "./components/ProtectedRoute";
import { Channels } from "./pages/Channels";
import { Login } from "./pages/Login";
import { Player } from "./pages/Player";
import { AdminLayout } from "./pages/admin/AdminLayout";
import { Dashboard } from "./pages/admin/Dashboard";
import { Library } from "./pages/admin/Library";
import { Schedule } from "./pages/admin/Schedule";
import { SeriesDetail } from "./pages/admin/SeriesDetail";
import { SeriesList } from "./pages/admin/SeriesList";
import { Settings } from "./pages/admin/Settings";
import { Users } from "./pages/admin/Users";

export function App() {
  return (
    <Routes>
      <Route path="/login" element={<Login />} />
      <Route
        path="/"
        element={
          <ProtectedRoute>
            <Channels />
          </ProtectedRoute>
        }
      />
      <Route
        path="/channels/:channelId"
        element={
          <ProtectedRoute>
            <Player />
          </ProtectedRoute>
        }
      />
      <Route
        path="/admin"
        element={
          <ProtectedRoute roles={["ADMIN"]}>
            <AdminLayout />
          </ProtectedRoute>
        }
      >
        <Route index element={<Dashboard />} />
        <Route path="series" element={<SeriesList />} />
        <Route path="series/:id" element={<SeriesDetail />} />
        <Route path="library" element={<Library />} />
        <Route path="schedule" element={<Schedule />} />
        <Route path="users" element={<Users />} />
        <Route path="settings" element={<Settings />} />
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}
