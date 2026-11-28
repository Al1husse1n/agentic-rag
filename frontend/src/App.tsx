import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import { QueryClientProvider } from '@tanstack/react-query';
import { AuthProvider } from './context/auth-context';
import { ThreadProvider } from './context/thread-context';
import { queryClient } from './lib/query-client';
import { ChatPage } from './features/chat/ChatPage';
import { LoginPage } from './features/auth/LoginPage';
import { ProtectedRoute } from './features/auth/ProtectedRoute';
import { AuditQueuePage } from './features/audit/AuditQueuePage';
import { DocumentsPage } from './features/documents/DocumentsPage';
import { GoldenQAPage } from './features/golden-qa/GoldenQAPage';

export function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <AuthProvider>
        <ThreadProvider>
          <BrowserRouter>
            <Routes>
              <Route path="/" element={<ChatPage />} />
              <Route path="/login" element={<LoginPage />} />
              <Route
                path="/ops/audit"
                element={
                  <ProtectedRoute permission="audit:read">
                    <AuditQueuePage />
                  </ProtectedRoute>
                }
              />
              <Route
                path="/ops/documents"
                element={
                  <ProtectedRoute permission="documents:read">
                    <DocumentsPage />
                  </ProtectedRoute>
                }
              />
              <Route
                path="/ops/golden-qa"
                element={
                  <ProtectedRoute permission="audit:read">
                    <GoldenQAPage />
                  </ProtectedRoute>
                }
              />
              <Route path="*" element={<Navigate to="/" replace />} />
            </Routes>
          </BrowserRouter>
        </ThreadProvider>
      </AuthProvider>
    </QueryClientProvider>
  );
}

export default App;
