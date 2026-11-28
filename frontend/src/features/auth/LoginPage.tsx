import { useState } from 'react';
import type { FormEvent } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import { ArrowLeft, LogIn, AlertCircle } from 'lucide-react';
import { domainConfig } from '../../config/domain.config';
import { useAuth } from '../../context/auth-context';
import { ApiError } from '../../lib/api-client';
import { BandedCard, Button, Input } from '../../components/ui/primitives';

export function LoginPage() {
  const { login, sessionExpiredNotice, clearSessionExpiredNotice } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const from = (location.state as { from?: string } | null)?.from ?? '/ops/audit';

  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    clearSessionExpiredNotice();

    if (!email.trim() || !password) {
      setError('Enter both email address and password.');
      return;
    }

    setSubmitting(true);
    try {
      const profile = await login(email.trim(), password);
      const canAccessOps =
        profile.permissions.includes('audit:read') ||
        profile.permissions.includes('documents:read');
      if (canAccessOps) {
        navigate(from.startsWith('/ops') ? from : '/ops/audit', { replace: true });
      } else {
        navigate('/', { replace: true });
      }
    } catch (err) {
      if (err instanceof ApiError) {
        setError(err.detail);
      } else {
        setError('Unable to sign in. Please try again.');
      }
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="min-h-screen bg-background flex flex-col items-center justify-center p-6">
      <div className="w-full max-w-md space-y-4">
        <div className="flex items-center justify-between">
          <Link
            to="/"
            className="inline-flex items-center gap-1.5 text-sm text-muted-foreground hover:text-foreground transition-colors"
          >
            <ArrowLeft className="w-4 h-4" />
            Back to {domainConfig.appName}
          </Link>
          <span className="text-xs text-muted-foreground">{domainConfig.operatorLabel} sign in</span>
        </div>

        <BandedCard
          icon={<LogIn className="w-4 h-4" />}
          title={`${domainConfig.appName} · ${domainConfig.operatorLabel} console`}
        >
          <form onSubmit={handleSubmit} className="p-6 space-y-4">
            {sessionExpiredNotice && (
              <div className="rounded-lg bg-warning text-warning-foreground border border-border px-3 py-2.5 text-xs flex items-start gap-2">
                <AlertCircle className="w-4 h-4 shrink-0 mt-0.5" />
                <span>Your session expired. Sign in again to continue.</span>
              </div>
            )}

            {error && (
              <div className="rounded-lg bg-destructive text-destructive-foreground border border-border px-3 py-2.5 text-xs flex items-start gap-2">
                <AlertCircle className="w-4 h-4 shrink-0 mt-0.5" />
                <span>{error}</span>
              </div>
            )}

            <div className="space-y-1.5">
              <label htmlFor="login-email" className="block text-xs text-muted-foreground">
                Email address
              </label>
              <Input
                id="login-email"
                type="email"
                autoComplete="username"
                placeholder="instructor@school.edu"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                disabled={submitting}
              />
            </div>

            <div className="space-y-1.5">
              <label htmlFor="login-password" className="block text-xs text-muted-foreground">
                Password
              </label>
              <Input
                id="login-password"
                type="password"
                autoComplete="current-password"
                placeholder="Enter your password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                disabled={submitting}
              />
            </div>

            <Button type="submit" variant="primary" className="w-full" disabled={submitting}>
              <LogIn className="w-4 h-4" />
              {submitting ? 'Signing in…' : 'Sign in'}
            </Button>
          </form>
        </BandedCard>
      </div>
    </div>
  );
}

