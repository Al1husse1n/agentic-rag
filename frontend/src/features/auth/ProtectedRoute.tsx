import type { ReactNode } from 'react';
import { Link, Navigate, useLocation } from 'react-router-dom';
import { ShieldAlert, ArrowLeft } from 'lucide-react';
import { useAuth } from '../../context/auth-context';
import { BandedCard, Button } from '../../components/ui/primitives';

interface ProtectedRouteProps {
  permission?: string;
  children: ReactNode;
}

export function ProtectedRoute({ permission, children }: ProtectedRouteProps) {
  const { user, isLoading, hasPermission } = useAuth();
  const location = useLocation();

  if (isLoading) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-background p-6">
        <div className="w-full max-w-md rounded-xl bg-band border border-border p-1">
          <div className="px-3 py-2 text-xs text-band-foreground">Checking session…</div>
          <div
            className="bg-card border border-border p-6 space-y-3"
            style={{ borderRadius: 'calc(var(--radius-xl) - 5px)' }}
          >
            <div className="h-4 w-1/2 rounded bg-muted animate-pulse" />
            <div className="h-3 w-3/4 rounded bg-muted animate-pulse" />
          </div>
        </div>
      </div>
    );
  }

  if (!user) {
    return <Navigate to="/login" state={{ from: location.pathname }} replace />;
  }

  if (permission && !hasPermission(permission)) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-background p-6">
        <BandedCard
          icon={<ShieldAlert className="w-4 h-4" />}
          title="Access restricted"
          className="w-full max-w-md"
        >
          <div className="p-6 space-y-4">
            <p className="text-sm text-foreground">
              Your account does not have permission (<span className="font-mono text-xs">{permission}</span>) to view this section.
            </p>
            <Link to="/">
              <Button variant="primary" size="md">
                <ArrowLeft className="w-4 h-4" />
                Back to chat
              </Button>
            </Link>
          </div>
        </BandedCard>
      </div>
    );
  }

  return <>{children}</>;
}

