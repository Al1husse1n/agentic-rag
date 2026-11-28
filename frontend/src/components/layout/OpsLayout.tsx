import type { ReactNode } from 'react';
import { Link, useLocation } from 'react-router-dom';
import {
  ClipboardCheck,
  FileText,
  BookmarkCheck,
  MessageSquare,
  LogOut,
} from 'lucide-react';
import { domainConfig } from '../../config/domain.config';
import { useAuth } from '../../context/auth-context';
import { Badge, Button, Tooltip } from '../ui/primitives';

export function OpsLayout({ children }: { children: ReactNode }) {
  const { user, logout, hasPermission } = useAuth();
  const location = useLocation();

  const navItems = [
    {
      to: '/ops/audit',
      label: 'Audit queue',
      icon: ClipboardCheck,
      visible: hasPermission('audit:read'),
    },
    {
      to: '/ops/documents',
      label: domainConfig.knowledgeBaseLabel,
      icon: FileText,
      visible: hasPermission('documents:read'),
    },
    {
      to: '/ops/golden-qa',
      label: 'Golden Q&A',
      icon: BookmarkCheck,
      visible: hasPermission('audit:read'),
    },
  ].filter((item) => item.visible);

  return (
    <div className="min-h-screen bg-background text-foreground flex flex-col">
      <header className="h-14 shrink-0 bg-card border-b border-border px-4 sm:px-6 flex items-center justify-between gap-4">
        <div className="flex items-center gap-4 min-w-0">
          <Link to="/" className="flex items-center gap-2 shrink-0">
            <span className="text-sm text-foreground">{domainConfig.appName}</span>
            <Badge tone="neutral">{domainConfig.operatorLabel}</Badge>
          </Link>

          <nav className="flex items-center gap-1 overflow-x-auto">
            {navItems.map((item) => {
              const Icon = item.icon;
              const active = location.pathname === item.to;
              return (
                <Link
                  key={item.to}
                  to={item.to}
                  className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl text-xs transition-colors whitespace-nowrap ${
                    active
                      ? 'bg-secondary text-secondary-foreground'
                      : 'text-muted-foreground hover:bg-muted hover:text-foreground'
                  }`}
                >
                  <Icon className="w-3.5 h-3.5" />
                  <span>{item.label}</span>
                </Link>
              );
            })}
          </nav>
        </div>

        <div className="flex items-center gap-2 shrink-0">
          <Link to="/">
            <Button variant="ghost" size="sm">
              <MessageSquare className="w-3.5 h-3.5" />
              <span className="hidden sm:inline">Chat</span>
            </Button>
          </Link>
          {user && (
            <div className="flex items-center gap-2 pl-2 border-l border-border">
              <span className="hidden md:inline text-xs text-muted-foreground">
                {user.full_name}
              </span>
              <Tooltip content="Sign out">
                <button
                  type="button"
                  onClick={logout}
                  className="p-1.5 rounded-lg text-muted-foreground hover:bg-muted hover:text-foreground cursor-pointer"
                  aria-label="Sign out"
                >
                  <LogOut className="w-4 h-4" />
                </button>
              </Tooltip>
            </div>
          )}
        </div>
      </header>

      <main className="flex-1 max-w-6xl w-full mx-auto px-4 sm:px-6 py-6 space-y-6">
        {children}
      </main>
    </div>
  );
}

