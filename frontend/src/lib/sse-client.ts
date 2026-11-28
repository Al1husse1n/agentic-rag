import { API_BASE_URL, ApiError, getStoredToken } from './api-client';
import type { ChatQueryRequest, ChatSSEEvent } from '../types/api';

export interface StreamCallbacks {
  onEvent: (event: ChatSSEEvent) => void;
  onUnauthorized?: () => void;
}

/**
 * Streams chat responses via POST + ReadableStream because native EventSource
 * only supports GET and cannot send JSON bodies or Authorization headers.
 */
export async function streamChat(
  payload: ChatQueryRequest,
  callbacks: StreamCallbacks,
  signal: AbortSignal,
): Promise<void> {
  const token = getStoredToken();
  const headers: Record<string, string> = {
    'Content-Type': 'application/json',
    Accept: 'text/event-stream',
  };
  if (token) {
    headers.Authorization = `Bearer ${token}`;
  }

  const response = await fetch(`${API_BASE_URL}/api/v1/chat/stream`, {
    method: 'POST',
    headers,
    body: JSON.stringify(payload),
    signal,
  });

  if (response.status === 401) {
    callbacks.onUnauthorized?.();
    throw new ApiError(401, 'Session expired');
  }

  if (!response.ok) {
    let detail = response.statusText || `Stream error (${response.status})`;
    try {
      const errJson = (await response.json()) as { detail?: string };
      if (errJson.detail) detail = errJson.detail;
    } catch {
      // Ignore parse error
    }
    throw new ApiError(response.status, detail);
  }

  if (!response.body) {
    throw new Error('ReadableStream not supported in this browser');
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder('utf-8');
  let buffer = '';

  const processFrame = (rawFrame: string) => {
    const lines = rawFrame.split(/\r?\n/);
    const dataLines: string[] = [];
    for (const line of lines) {
      if (line.startsWith('data:')) {
        dataLines.push(line.slice(5).trimStart());
      }
    }
    if (dataLines.length === 0) return;

    const jsonText = dataLines.join('\n').trim();
    if (!jsonText) return;

    try {
      const parsed = JSON.parse(jsonText) as ChatSSEEvent;
      callbacks.onEvent(parsed);
    } catch {
      // Ignore malformed keepalive or partial comment frames
    }
  };

  while (true) {
    const { value, done } = await reader.read();
    if (done) break;

    buffer += decoder.decode(value, { stream: true });

    // Split on double newline (\n\n or \r\n\r\n) across arbitrary chunk boundaries
    let boundaryMatch: RegExpExecArray | null;
    const frameDelimiter = /\r?\n\r?\n/;
    while ((boundaryMatch = frameDelimiter.exec(buffer)) !== null) {
      const frame = buffer.slice(0, boundaryMatch.index);
      buffer = buffer.slice(boundaryMatch.index + boundaryMatch[0].length);
      if (frame.trim()) {
        processFrame(frame);
      }
    }
  }

  if (buffer.trim()) {
    processFrame(buffer);
  }
}

