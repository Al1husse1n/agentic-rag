import { createContext, useCallback, useContext, useEffect, useState } from 'react';
import type { ReactNode } from 'react';
import { useAuth } from './auth-context';
import type { ChatMessage, ChatThread } from '../types/api';

interface ThreadContextValue {
  threads: ChatThread[];
  activeThread: ChatThread | null;
  activeLocalId: string | null;
  selectThread: (localId: string) => void;
  startNewConversation: () => void;
  deleteThread: (localId: string) => void;
  createOrGetActiveThread: (initialTitle: string, category: string | null) => string;
  appendMessage: (localId: string, message: ChatMessage) => void;
  updateMessage: (
    localId: string,
    messageId: string,
    updater: (prev: ChatMessage) => ChatMessage,
  ) => void;
  bindConversationId: (localId: string, conversationId: string) => void;
  setThreadCategory: (localId: string, category: string | null) => void;
}

const ThreadContext = createContext<ThreadContextValue | null>(null);

function getStorageKey(userId: string | undefined): string {
  return userId ? `threads:user:${userId}` : 'threads:anon';
}

function readStoredThreads(key: string): ChatThread[] {
  try {
    const raw = localStorage.getItem(key);
    if (!raw) return [];
    const parsed = JSON.parse(raw) as ChatThread[];
    if (!Array.isArray(parsed)) return [];
    return parsed.map((thread) => ({
      ...thread,
      messages: Array.isArray(thread.messages)
        ? thread.messages.map((msg) =>
            msg.isStreaming ? { ...msg, isStreaming: false, statusMessage: null } : msg,
          )
        : [],
    }));
  } catch {
    return [];
  }
}

export function ThreadProvider({ children }: { children: ReactNode }) {
  const { user } = useAuth();
  const storageKey = getStorageKey(user?.id);

  const [threads, setThreads] = useState<ChatThread[]>(() => readStoredThreads(storageKey));
  const [activeLocalId, setActiveLocalId] = useState<string | null>(null);

  // Switch partitioned store whenever auth scope changes (anon <-> user:{id})
  useEffect(() => {
    const scoped = readStoredThreads(storageKey);
    setThreads(scoped);
    setActiveLocalId(null);
  }, [storageKey]);

  const persist = useCallback(
    (next: ChatThread[]) => {
      try {
        localStorage.setItem(storageKey, JSON.stringify(next));
      } catch {
        // Ignore storage quota errors
      }
    },
    [storageKey],
  );

  const updateThreads = useCallback(
    (updater: (prev: ChatThread[]) => ChatThread[]) => {
      setThreads((prev) => {
        const next = updater(prev);
        persist(next);
        return next;
      });
    },
    [persist],
  );

  const selectThread = useCallback((localId: string) => {
    setActiveLocalId(localId);
  }, []);

  const startNewConversation = useCallback(() => {
    setActiveLocalId(null);
  }, []);

  const deleteThread = useCallback(
    (localId: string) => {
      updateThreads((prev) => prev.filter((t) => t.localId !== localId));
      setActiveLocalId((curr) => (curr === localId ? null : curr));
    },
    [updateThreads],
  );

  const createOrGetActiveThread = useCallback(
    (initialTitle: string, category: string | null): string => {
      if (activeLocalId) return activeLocalId;
      const newId = crypto.randomUUID();
      const trimmed = initialTitle.trim().slice(0, 64) || 'New conversation';
      const newThread: ChatThread = {
        localId: newId,
        conversationId: null,
        title: trimmed,
        category,
        messages: [],
        updatedAt: new Date().toISOString(),
      };
      updateThreads((prev) => [newThread, ...prev]);
      setActiveLocalId(newId);
      return newId;
    },
    [activeLocalId, updateThreads],
  );

  const appendMessage = useCallback(
    (localId: string, message: ChatMessage) => {
      updateThreads((prev) =>
        prev.map((t) =>
          t.localId === localId
            ? {
                ...t,
                messages: [...t.messages, message],
                updatedAt: new Date().toISOString(),
              }
            : t,
        ),
      );
    },
    [updateThreads],
  );

  const updateMessage = useCallback(
    (localId: string, messageId: string, updater: (prev: ChatMessage) => ChatMessage) => {
      updateThreads((prev) =>
        prev.map((t) =>
          t.localId === localId
            ? {
                ...t,
                messages: t.messages.map((m) => (m.id === messageId ? updater(m) : m)),
                updatedAt: new Date().toISOString(),
              }
            : t,
        ),
      );
    },
    [updateThreads],
  );

  const bindConversationId = useCallback(
    (localId: string, conversationId: string) => {
      updateThreads((prev) =>
        prev.map((t) =>
          t.localId === localId && t.conversationId !== conversationId
            ? { ...t, conversationId }
            : t,
        ),
      );
    },
    [updateThreads],
  );

  const setThreadCategory = useCallback(
    (localId: string, category: string | null) => {
      updateThreads((prev) =>
        prev.map((t) => (t.localId === localId ? { ...t, category } : t)),
      );
    },
    [updateThreads],
  );

  const activeThread = threads.find((t) => t.localId === activeLocalId) ?? null;

  return (
    <ThreadContext.Provider
      value={{
        threads,
        activeThread,
        activeLocalId,
        selectThread,
        startNewConversation,
        deleteThread,
        createOrGetActiveThread,
        appendMessage,
        updateMessage,
        bindConversationId,
        setThreadCategory,
      }}
    >
      {children}
    </ThreadContext.Provider>
  );
}

export function useThreads(): ThreadContextValue {
  const ctx = useContext(ThreadContext);
  if (!ctx) {
    throw new Error('useThreads must be used within a ThreadProvider');
  }
  return ctx;
}

