import { createContext, useCallback, useContext, useEffect, useState } from 'react';
import type { ReactNode } from 'react';
import {
  apiFetch,
  getStoredToken,
  loginWithForm,
  registerUnauthorizedHandler,
  setStoredToken,
} from '../lib/api-client';
import type { UserResponse } from '../types/api';

interface AuthContextValue {
  user: UserResponse | null;
  isLoading: boolean;
  sessionExpiredNotice: boolean;
  clearSessionExpiredNotice: () => void;
  login: (email: string, password: string) => Promise<UserResponse>;
  logout: () => void;
  hasPermission: (permission: string) => boolean;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<UserResponse | null>(null);
  const [isLoading, setIsLoading] = useState<boolean>(() => Boolean(getStoredToken()));
  const [sessionExpiredNotice, setSessionExpiredNotice] = useState(false);

  const handleUnauthorized = useCallback(() => {
    setStoredToken(null);
    setUser(null);
    setSessionExpiredNotice(true);
  }, []);

  useEffect(() => {
    registerUnauthorizedHandler(handleUnauthorized);
  }, [handleUnauthorized]);

  useEffect(() => {
    const token = getStoredToken();
    if (!token) {
      setIsLoading(false);
      return;
    }

    let cancelled = false;
    apiFetch<UserResponse>('/api/v1/auth/me', { skipAuthRedirect: true })
      .then((profile) => {
        if (!cancelled) {
          setUser(profile);
          setSessionExpiredNotice(false);
        }
      })
      .catch(() => {
        if (!cancelled) {
          setStoredToken(null);
          setUser(null);
        }
      })
      .finally(() => {
        if (!cancelled) setIsLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, []);

  const login = useCallback(async (email: string, password: string): Promise<UserResponse> => {
    const tokenRes = await loginWithForm(email, password);
    setStoredToken(tokenRes.access_token);
    const profile = await apiFetch<UserResponse>('/api/v1/auth/me', { skipAuthRedirect: true });
    setUser(profile);
    setSessionExpiredNotice(false);
    return profile;
  }, []);

  const logout = useCallback(() => {
    setStoredToken(null);
    setUser(null);
    setSessionExpiredNotice(false);
  }, []);

  const hasPermission = useCallback(
    (permission: string) => {
      if (!user) return false;
      return user.permissions.includes(permission);
    },
    [user],
  );

  const clearSessionExpiredNotice = useCallback(() => {
    setSessionExpiredNotice(false);
  }, []);

  return (
    <AuthContext.Provider
      value={{
        user,
        isLoading,
        sessionExpiredNotice,
        clearSessionExpiredNotice,
        login,
        logout,
        hasPermission,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error('useAuth must be used within an AuthProvider');
  }
  return ctx;
}

