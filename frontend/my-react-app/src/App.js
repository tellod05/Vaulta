import './App.css';
import { Navigate, Route, Routes, useOutletContext } from 'react-router-dom';
import { AppShell } from './components/AppShell';
import { ApprovalsPage } from './pages/ApprovalsPage';
import { AuditLogsPage } from './pages/AuditLogsPage';
import { ChatPage } from './pages/ChatPage';
import { DocumentsPage } from './pages/DocumentsPage';
import { EmailPage } from './pages/EmailPage';
import { GoogleIntegrationsPage } from './pages/GoogleIntegrationsPage';
import { CalendarPage } from './pages/CalendarPage';
import { SheetsPage } from './pages/SheetsPage';
import { LoginPage } from './pages/LoginPage';
import { NotesPage } from './pages/NotesPage';
import { WelcomePage } from './pages/WelcomePage';
import { RequireAuth } from './routes/RequireAuth';

function RoleGate({ allowedRoles, children }) {
  const { me } = useOutletContext() || {};
  if (!me) return null;
  if (!allowedRoles.includes(me.role)) return <Navigate to="/" replace />;
  return children;
}

function App() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route
        path="/"
        element={
          <RequireAuth>
            <AppShell />
          </RequireAuth>
        }
      >
        <Route index element={<WelcomePage />} />
        <Route path="chat" element={<ChatPage />} />
        <Route path="notes" element={<NotesPage />} />
        <Route
          path="documents"
          element={
            <RoleGate allowedRoles={['admin', 'manager', 'auditor']}>
              <DocumentsPage />
            </RoleGate>
          }
        />
        <Route path="email" element={<EmailPage />} />
        <Route path="integrations/google" element={<GoogleIntegrationsPage />} />
        <Route path="calendar" element={<CalendarPage />} />
        <Route path="sheets" element={<SheetsPage />} />
        <Route
          path="audit"
          element={
            <RoleGate allowedRoles={['admin', 'auditor']}>
              <AuditLogsPage />
            </RoleGate>
          }
        />
        <Route
          path="approvals"
          element={
            <RoleGate allowedRoles={['admin', 'manager', 'auditor']}>
              <ApprovalsPage />
            </RoleGate>
          }
        />
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}

export default App;