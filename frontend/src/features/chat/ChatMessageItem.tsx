import { useState } from 'react';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import { Bot, ChevronDown, ChevronRight, FileText, AlertCircle } from 'lucide-react';
import type { ChatMessage } from '../../types/api';

export function ChatMessageItem({ message }: { message: ChatMessage }) {
  const [sourcesOpen, setSourcesOpen] = useState(false);

  if (message.role === 'user') {
    return (
      <div className="flex justify-end">
        <div className="max-w-[82%] rounded-xl bg-band border border-border px-4 py-3 text-sm text-foreground whitespace-pre-wrap">
          {message.content}
        </div>
      </div>
    );
  }

  const sources = message.sources ?? [];

  return (
    <div className="flex justify-start">
      <div className="w-full max-w-[90%] rounded-xl bg-card border border-border p-4 space-y-3">
        {/* Honest AI status mark (non-sparkle) */}
        <div className="flex items-center gap-2 text-xs text-muted-foreground">
          <Bot className="w-4 h-4 shrink-0 text-primary" />
          <span>
            {message.isStreaming
              ? message.statusMessage || 'Writing response…'
              : 'Assistant'}
          </span>
        </div>

        {/* Error notice */}
        {message.error && (
          <div className="rounded-lg bg-destructive text-destructive-foreground border border-border px-3 py-2 text-xs flex items-start gap-2">
            <AlertCircle className="w-4 h-4 shrink-0 mt-0.5" />
            <span>{message.error}</span>
          </div>
        )}

        {/* Markdown answer */}
        {message.content && (
          <div className="text-sm text-foreground leading-relaxed space-y-2 [&_p]:mb-2 [&_p:last-child]:mb-0 [&_ul]:list-disc [&_ul]:pl-5 [&_ol]:list-decimal [&_ol]:pl-5 [&_li]:mb-1 [&_code]:font-mono [&_code]:text-xs [&_code]:bg-muted [&_code]:px-1.5 [&_code]:py-0.5 [&_code]:rounded [&_pre]:bg-muted [&_pre]:p-3 [&_pre]:rounded-lg [&_pre]:overflow-x-auto [&_a]:underline [&_a]:text-primary">
            <ReactMarkdown remarkPlugins={[remarkGfm]}>{message.content}</ReactMarkdown>
          </div>
        )}

        {/* Escalation / disclaimer notice (never displays numeric score) */}
        {(message.escalatedToAudit || message.disclaimer || message.escalationMessage) && (() => {
          const isInfraIssue =
            message.escalationCause === 'rate_limit' ||
            message.escalationCause === 'network_error' ||
            message.escalationCause === 'retrieval_error' ||
            message.escalationCause === 'llm_error';
          const toneClasses = isInfraIssue
            ? 'bg-destructive text-destructive-foreground'
            : 'bg-warning text-warning-foreground';
          return (
            <div className={`rounded-lg ${toneClasses} border border-border px-3 py-2 text-xs flex items-start gap-2`}>
              <AlertCircle className="w-4 h-4 shrink-0 mt-0.5" />
              <span>
                {message.disclaimer ||
                  message.escalationMessage ||
                  'This question has been flagged for review.'}
              </span>
            </div>
          );
        })()}

        {/* Quiet collapsible citations */}
        {sources.length > 0 && (
          <div className="pt-1 border-t border-border">
            <button
              type="button"
              onClick={() => setSourcesOpen((o) => !o)}
              className="inline-flex items-center gap-1.5 text-xs text-muted-foreground hover:text-foreground transition-colors cursor-pointer"
            >
              {sourcesOpen ? (
                <ChevronDown className="w-3.5 h-3.5" />
              ) : (
                <ChevronRight className="w-3.5 h-3.5" />
              )}
              <span>
                {sources.length} {sources.length === 1 ? 'source' : 'sources'} referenced
              </span>
            </button>

            {sourcesOpen && (
              <div className="mt-2 space-y-2">
                {sources.map((src, idx) => (
                  <div
                    key={`${src.filename}-${idx}`}
                    className="rounded-lg bg-band border border-border p-2.5 text-xs space-y-1"
                  >
                    <div className="flex items-center gap-1.5 text-foreground">
                      <FileText className="w-3.5 h-3.5 shrink-0 text-muted-foreground" />
                      <span className="truncate">{src.filename}</span>
                    </div>
                    {src.sub_question && (
                      <p className="text-muted-foreground">Topic: {src.sub_question}</p>
                    )}
                    {src.content && (
                      <p className="text-muted-foreground line-clamp-3">{src.content}</p>
                    )}
                  </div>
                ))}
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
}

