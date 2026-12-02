import { useEffect, useRef, useState } from 'react';
import type { FormEvent } from 'react';
import { Link } from 'react-router-dom';
import {
  Plus,
  Send,
  Square,
  Trash2,
  MessageSquare,
  Settings2,
  LogIn,
  LogOut,
  Menu,
  X,
  Sun,
  Moon,
} from 'lucide-react';
import { domainConfig } from '../../config/domain.config';
import { useAuth } from '../../context/auth-context';
import { useThreads } from '../../context/thread-context';
import { apiFetch, ApiError } from '../../lib/api-client';
import { streamChat } from '../../lib/sse-client';
import type { ChatQueryResponse, RetrievedSourceSnapshot } from '../../types/api';
import { Badge, Button, Input, Select, Tooltip } from '../../components/ui/primitives';
import { ChatMessageItem } from './ChatMessageItem';

export function ChatPage() {
  const { user, logout, hasPermission } = useAuth();
  const {
    threads,
    activeThread,
    selectThread,
    startNewConversation,
    deleteThread,
    createOrGetActiveThread,
    appendMessage,
    updateMessage,
    bindConversationId,
    setThreadCategory,
  } = useThreads();

  const [queryInput, setQueryInput] = useState('');
  const [selectedCategory, setSelectedCategory] = useState<string>('');
  const [isStreaming, setIsStreaming] = useState(false);
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [isDark, setIsDark] = useState(() => document.documentElement.classList.contains('dark'));

  const abortRef = useRef<AbortController | null>(null);
  const bottomRef = useRef<HTMLDivElement | null>(null);

  const canAccessOps = hasPermission('audit:read') || hasPermission('documents:read');

  useEffect(() => {
    if (activeThread) {
      setSelectedCategory(activeThread.category ?? '');
    }
  }, [activeThread?.localId]);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [activeThread?.messages.length, isStreaming]);

  const toggleTheme = () => {
    const next = !isDark;
    document.documentElement.classList.toggle('dark', next);
    setIsDark(next);
  };

  const handleCategoryChange = (value: string) => {
    setSelectedCategory(value);
    if (activeThread) {
      setThreadCategory(activeThread.localId, value || null);
    }
  };

  const handleStop = () => {
    abortRef.current?.abort();
    abortRef.current = null;
    setIsStreaming(false);
  };

  const sendQuery = async (rawText: string) => {
    const trimmed = rawText.trim();
    if (!trimmed || trimmed.length < 2 || isStreaming) return;

    const category = selectedCategory || null;
    const localThreadId = createOrGetActiveThread(trimmed, category);
    const existingConvId = activeThread?.localId === localThreadId ? activeThread.conversationId : null;

    const userMsgId = crypto.randomUUID();
    const assistantMsgId = crypto.randomUUID();

    appendMessage(localThreadId, {
      id: userMsgId,
      role: 'user',
      content: trimmed,
      createdAt: new Date().toISOString(),
    });

    appendMessage(localThreadId, {
      id: assistantMsgId,
      role: 'assistant',
      content: '',
      statusMessage: 'Connecting…',
      isStreaming: true,
      createdAt: new Date().toISOString(),
    });

    setQueryInput('');
    setIsStreaming(true);

    const controller = new AbortController();
    abortRef.current = controller;

    let receivedAnyToken = false;

    const payload = {
      query: trimmed,
      conversation_id: existingConvId,
      category,
      vector_backend: domainConfig.defaultVectorBackend,
      confidence_threshold: domainConfig.defaultConfidenceThreshold,
    };

    try {
      await streamChat(
        payload,
        {
          onEvent: (event) => {
            if (event.type === 'start') {
              bindConversationId(localThreadId, event.conversation_id);
            } else if (event.type === 'status') {
              updateMessage(localThreadId, assistantMsgId, (prev) => ({
                ...prev,
                statusMessage: event.message,
              }));
            } else if (event.type === 'sources') {
              updateMessage(localThreadId, assistantMsgId, (prev) => ({
                ...prev,
                sources: event.sources,
              }));
            } else if (event.type === 'token') {
              receivedAnyToken = true;
              updateMessage(localThreadId, assistantMsgId, (prev) => ({
                ...prev,
                content: prev.content + event.content,
                statusMessage: null,
              }));
            } else if (event.type === 'audit_escalation') {
              updateMessage(localThreadId, assistantMsgId, (prev) => ({
                ...prev,
                escalatedToAudit: true,
                escalationCause: event.cause ?? prev.escalationCause ?? null,
                auditId: event.audit_id,
                escalationMessage: event.message,
              }));
            } else if (event.type === 'done') {
              bindConversationId(localThreadId, event.conversation_id);
              updateMessage(localThreadId, assistantMsgId, (prev) => ({
                ...prev,
                content: prev.content || event.answer,
                escalatedToAudit: event.escalated_to_audit || prev.escalatedToAudit,
                escalationCause: event.escalation_cause ?? prev.escalationCause ?? null,
                disclaimer: event.disclaimer,
                auditId: event.audit_id ?? prev.auditId,
                isStreaming: false,
                statusMessage: null,
              }));
            }
          },
        },
        controller.signal,
      );

      // Ensure streaming flag is cleared when stream ends cleanly
      updateMessage(localThreadId, assistantMsgId, (prev) =>
        prev.isStreaming ? { ...prev, isStreaming: false, statusMessage: null } : prev,
      );
    } catch (err) {
      if (controller.signal.aborted) {
        updateMessage(localThreadId, assistantMsgId, (prev) => ({
          ...prev,
          isStreaming: false,
          statusMessage: null,
          content: prev.content || 'Generation stopped.',
        }));
      } else if (err instanceof ApiError && err.status === 429) {
        updateMessage(localThreadId, assistantMsgId, (prev) => ({
          ...prev,
          isStreaming: false,
          statusMessage: null,
          error: 'Too many requests. Please wait a moment before sending another message.',
        }));
      } else if (!receivedAnyToken && domainConfig.enableStreamingFallback) {
        // Fallback to synchronous /api/v1/chat/query
        try {
          const fallback = await apiFetch<ChatQueryResponse>('/api/v1/chat/query', {
            method: 'POST',
            body: JSON.stringify(payload),
          });
          bindConversationId(localThreadId, fallback.conversation_id);
          const mappedSources: RetrievedSourceSnapshot[] = fallback.sources.map((s) => ({
            filename: s.filename,
            content: s.content_snippet ?? '',
            metadata: s.category ? { category: s.category } : {},
          }));
          updateMessage(localThreadId, assistantMsgId, (prev) => ({
            ...prev,
            content: fallback.answer,
            sources: mappedSources,
            escalatedToAudit: fallback.escalated_to_audit,
            disclaimer: fallback.disclaimer ?? null,
            auditId: fallback.audit_id ?? null,
            isStreaming: false,
            statusMessage: null,
          }));
        } catch (fallbackErr) {
          const msg =
            fallbackErr instanceof ApiError
              ? fallbackErr.detail
              : 'Unable to reach the assistant right now.';
          updateMessage(localThreadId, assistantMsgId, (prev) => ({
            ...prev,
            isStreaming: false,
            statusMessage: null,
            error: msg,
          }));
        }
      } else {
        const msg = err instanceof ApiError ? err.detail : 'Streaming connection interrupted.';
        updateMessage(localThreadId, assistantMsgId, (prev) => ({
          ...prev,
          isStreaming: false,
          statusMessage: null,
          error: msg,
        }));
      }
    } finally {
      abortRef.current = null;
      setIsStreaming(false);
    }
  };

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    void sendQuery(queryInput);
  };

  return (
    <div className="h-screen flex bg-background text-foreground overflow-hidden">
      {/* Mobile backdrop */}
      {sidebarOpen && (
        <div
          className="fixed inset-0 z-30 bg-foreground/20 md:hidden"
          onClick={() => setSidebarOpen(false)}
        />
      )}

      {/* Left Sidebar: Partitioned Thread Store */}
      <aside
        className={`fixed md:static inset-y-0 left-0 z-40 w-68 shrink-0 bg-band border-r border-border flex flex-col transition-transform md:translate-x-0 ${
          sidebarOpen ? 'translate-x-0' : '-translate-x-full'
        }`}
      >
        <div className="p-3 border-b border-border flex items-center justify-between gap-2">
          <div className="flex items-center gap-2 min-w-0">
            <span className="text-sm text-foreground truncate">{domainConfig.appName}</span>
            <Badge tone="neutral">{domainConfig.endUserLabel}</Badge>
          </div>
          <button
            type="button"
            onClick={() => setSidebarOpen(false)}
            className="md:hidden p-1.5 rounded-lg text-muted-foreground hover:bg-muted cursor-pointer"
            aria-label="Close sidebar"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <div className="p-3">
          <Button
            variant="primary"
            className="w-full justify-start"
            onClick={() => {
              startNewConversation();
              setSidebarOpen(false);
            }}
          >
            <Plus className="w-4 h-4" />
            New conversation
          </Button>
        </div>

        <div className="flex-1 overflow-y-auto px-2 pb-3 space-y-1">
          {threads.length === 0 ? (
            <p className="px-3 py-4 text-xs text-muted-foreground">
              Saved conversations appear here.
            </p>
          ) : (
            threads.map((thread) => {
              const isActive = activeThread?.localId === thread.localId;
              return (
                <div
                  key={thread.localId}
                  className={`group flex items-center gap-1 rounded-xl px-2.5 py-2 text-xs transition-colors ${
                    isActive
                      ? 'bg-card text-foreground border border-border'
                      : 'text-muted-foreground hover:bg-muted hover:text-foreground'
                  }`}
                >
                  <button
                    type="button"
                    onClick={() => {
                      selectThread(thread.localId);
                      setSidebarOpen(false);
                    }}
                    className="flex-1 flex items-center gap-2 min-w-0 text-left cursor-pointer"
                  >
                    <MessageSquare className="w-3.5 h-3.5 shrink-0" />
                    <span className="truncate">{thread.title}</span>
                  </button>
                  <Tooltip content="Remove conversation">
                    <button
                      type="button"
                      onClick={() => deleteThread(thread.localId)}
                      className="opacity-0 group-hover:opacity-100 p-1 rounded-md hover:bg-secondary text-muted-foreground hover:text-foreground transition-opacity cursor-pointer"
                      aria-label="Remove conversation"
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                    </button>
                  </Tooltip>
                </div>
              );
            })
          )}
        </div>

        <div className="p-3 border-t border-border space-y-2 text-xs">
          {canAccessOps && (
            <Link to="/ops/audit" className="block">
              <Button variant="secondary" size="sm" className="w-full justify-start">
                <Settings2 className="w-3.5 h-3.5" />
                {domainConfig.operatorLabel} console
              </Button>
            </Link>
          )}
          {user ? (
            <div className="flex items-center justify-between gap-2 px-1">
              <span className="truncate text-muted-foreground">{user.full_name}</span>
              <Tooltip content="Sign out">
                <button
                  type="button"
                  onClick={logout}
                  className="p-1.5 rounded-lg text-muted-foreground hover:bg-muted hover:text-foreground cursor-pointer"
                  aria-label="Sign out"
                >
                  <LogOut className="w-3.5 h-3.5" />
                </button>
              </Tooltip>
            </div>
          ) : (
            <Link to="/login" className="block">
              <Button variant="ghost" size="sm" className="w-full justify-start">
                <LogIn className="w-3.5 h-3.5" />
                {domainConfig.operatorLabel} sign in
              </Button>
            </Link>
          )}
        </div>
      </aside>

      {/* Main Chat Surface */}
      <main className="flex-1 flex flex-col min-w-0">
        {/* Top bar */}
        <header className="h-14 shrink-0 border-b border-border bg-card px-4 flex items-center justify-between gap-3">
          <div className="flex items-center gap-2 min-w-0">
            <button
              type="button"
              onClick={() => setSidebarOpen(true)}
              className="md:hidden p-1.5 rounded-lg text-muted-foreground hover:bg-muted cursor-pointer"
              aria-label="Open sidebar"
            >
              <Menu className="w-4 h-4" />
            </button>
            <span className="text-sm text-foreground truncate">
              {activeThread ? activeThread.title : domainConfig.appName}
            </span>
          </div>

          <div className="flex items-center gap-2">
            {domainConfig.enableCategoryFilter && (
              <Select
                aria-label="Filter by topic"
                value={selectedCategory}
                onChange={(e) => handleCategoryChange(e.target.value)}
                className="h-8 text-xs"
              >
                <option value="">All {domainConfig.knowledgeBaseLabel.toLowerCase()}</option>
                {domainConfig.categories.map((cat) => (
                  <option key={cat} value={cat}>
                    {cat}
                  </option>
                ))}
              </Select>
            )}
            <Tooltip content={isDark ? 'Switch to light mode' : 'Switch to dark mode'}>
              <button
                type="button"
                onClick={toggleTheme}
                className="p-2 rounded-lg text-muted-foreground hover:bg-muted hover:text-foreground cursor-pointer"
                aria-label="Toggle color theme"
              >
                {isDark ? <Sun className="w-4 h-4" /> : <Moon className="w-4 h-4" />}
              </button>
            </Tooltip>
          </div>
        </header>

        {/* Messages or Empty State */}
        <div className="flex-1 overflow-y-auto px-4 py-6">
          <div className="max-w-3xl mx-auto space-y-4">
            {!activeThread || activeThread.messages.length === 0 ? (
              <div className="py-12 space-y-6">
                <div className="space-y-1.5">
                  <h1 className="text-xl text-foreground">{domainConfig.emptyChatTitle}</h1>
                  <p className="text-sm text-muted-foreground">{domainConfig.emptyChatSubtitle}</p>
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                  {domainConfig.suggestedPrompts.map((prompt) => (
                    <button
                      key={prompt}
                      type="button"
                      onClick={() => void sendQuery(prompt)}
                      className="text-left rounded-xl bg-card border border-border p-3.5 text-sm text-foreground hover:bg-band transition-colors cursor-pointer"
                    >
                      {prompt}
                    </button>
                  ))}
                </div>
              </div>
            ) : (
              activeThread.messages.map((msg) => <ChatMessageItem key={msg.id} message={msg} />)
            )}
            <div ref={bottomRef} />
          </div>
        </div>

        {/* Composer */}
        <footer className="shrink-0 border-t border-border bg-card px-4 py-3">
          <form onSubmit={handleSubmit} className="max-w-3xl mx-auto flex items-center gap-2">
            <Input
              value={queryInput}
              onChange={(e) => setQueryInput(e.target.value)}
              placeholder={`Ask a question about ${domainConfig.knowledgeBaseLabel.toLowerCase()}…`}
              disabled={isStreaming}
              maxLength={2000}
            />
            {isStreaming ? (
              <Button type="button" variant="secondary" onClick={handleStop}>
                <Square className="w-4 h-4" />
                Stop
              </Button>
            ) : (
              <Button type="submit" variant="primary" disabled={queryInput.trim().length < 2}>
                <Send className="w-4 h-4" />
                Send
              </Button>
            )}
          </form>
        </footer>
      </main>
    </div>
  );
}

