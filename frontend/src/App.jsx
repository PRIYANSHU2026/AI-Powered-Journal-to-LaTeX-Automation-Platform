import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { Toaster } from 'react-hot-toast';
import { ThemeProvider } from './contexts/ThemeContext';
import { AuthProvider, useAuth } from './contexts/AuthContext';
import AppLayout from './components/layout/AppLayout';
import LandingPage from './pages/LandingPage';
import Dashboard from './pages/Dashboard';
import UploadCenter from './pages/UploadCenter';
import TemplateManager from './pages/TemplateManager';
import JournalTemplateLibrary from './pages/JournalTemplateLibrary';
import LatexEditorPage from './pages/LatexEditorPage';
import PdfPreviewPage from './pages/PdfPreviewPage';
import ProjectHistory from './pages/ProjectHistory';
import SavedProjects from './pages/SavedProjects';
import Settings from './pages/Settings';
import ReviewClassification from './pages/ReviewClassification';

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 5 * 60 * 1000,
      retry: 1,
    },
  },
});

function ProtectedRoute({ children }) {
  const { isAuthenticated } = useAuth();
  if (!isAuthenticated) return <Navigate to="/" replace />;
  return children;
}

function AppRoutes() {
  const { isAuthenticated } = useAuth();

  return (
    <Routes>
      <Route
        path="/"
        element={isAuthenticated ? <Navigate to="/dashboard" replace /> : <LandingPage />}
      />
      <Route
        element={
          <ProtectedRoute>
            <AppLayout />
          </ProtectedRoute>
        }
      >
        <Route path="/dashboard" element={<Dashboard />} />
        <Route path="/upload" element={<UploadCenter />} />
        <Route path="/templates" element={<TemplateManager />} />
        <Route path="/journal-library" element={<JournalTemplateLibrary />} />
        <Route path="/review" element={<ReviewClassification />} />
        <Route path="/editor" element={<LatexEditorPage />} />
        <Route path="/preview" element={<PdfPreviewPage />} />
        <Route path="/history" element={<ProjectHistory />} />
        <Route path="/saved" element={<SavedProjects />} />
        <Route path="/settings" element={<Settings />} />
      </Route>
    </Routes>
  );
}

export default function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <ThemeProvider>
        <AuthProvider>
          <BrowserRouter>
            <AppRoutes />
            <Toaster
              position="top-right"
              toastOptions={{
                style: {
                  background: 'var(--surface-card)',
                  color: 'var(--text-primary)',
                  border: '1px solid var(--surface-border)',
                  borderRadius: 'var(--radius-md)',
                },
              }}
            />
          </BrowserRouter>
        </AuthProvider>
      </ThemeProvider>
    </QueryClientProvider>
  );
}
