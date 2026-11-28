import { useState } from 'react';
import type { FormEvent } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import {
  ClipboardCheck,
  ChevronDown,
  ChevronRight,
  CheckCircle2,
  X,
  FileText,
  AlertCircle,
} from 'lucide-react';
import { OpsLayout } from '../../components/layout/OpsLayout';
import {
  Badge,
  BandedCard,
  Button,
  Input,
  Select,
  Textarea,
} from '../../components/ui/primitives';
import { useAuth } from '../../context/auth-context';
import { apiFetch, ApiError } from '../../lib/api-client';
import type {
  AuditLogListResponse,
  AuditLogResponse,
  AuditResolveRequest,
  GoldenQACreateRequest,
  RetrievedSourceSnapshot,
} from '../../types/api';

const PAGE_SIZE = 20;

function statusTone(status: string) {
  if (status === 'resolved') return 'success';
  if (status === 'escalated') return 'destructive';
  return 'warning';
}

function normalizeSources(
  raw: RetrievedSourceSnapshot[] | Record<string, unknown> | null,
): RetrievedSourceSnapshot[] {
  if (!raw) return [];
  if (Array.isArray(raw)) return raw;
  return [];
}

function ConfidenceMeter({ score }: { score: number | null }) {
  if (score === null || score === undefined) {
    return <span className="text-xs text-muted-foreground">No score</span>;
  }
  const pct = Math.max(0, Math.min(100, Math.round(score * 100)));
  const barColor =
    pct >= 75
      ? 'bg-success-foreground'
      : pct >= 50
        ? 'bg-warning-foreground'
        : 'bg-destructive-solid';

  return (
    <div className="flex items-center gap-2">
      <div className="w-20 h-1.5 rounded-full bg-muted overflow-hidden">
        <div className={`h-full ${barColor}`} style={{ width: `${pct}%` }} />
      </div>
      <span className="font-mono text-xs text-foreground">{pct}%</span>
    </div>
  );
}

export function AuditQueuePage() {
  const { hasPermission } = useAuth();
  const canWrite = hasPermission('audit:write');
  const qc = useQueryClient();

  const [statusFilter, setStatusFilter] = useState<string>('pending');
  const [page, setPage] = useState(0);
  const [expandedIds, setExpandedIds] = useState<Record<string, boolean>>({});

  // Resolution drawer state
  const [resolvingItem, setResolvingItem] = useState<AuditLogResponse | null>(null);
  const [notes, setNotes] = useState('');
  const [resolveStatus, setResolveStatus] = useState<'resolved' | 'escalated'>('resolved');
  const [promoteToGolden, setPromoteToGolden] = useState(false);
  const [sourceDocId, setSourceDocId] = useState('');
  const [resolveError, setResolveError] = useState<string | null>(null);

  const queryParams = new URLSearchParams({
    skip: String(page * PAGE_SIZE),
    limit: String(PAGE_SIZE),
  });
  if (statusFilter) {
    queryParams.set('status', statusFilter);
  }

  const { data, isLoading, error } = useQuery({
    queryKey: ['audit', statusFilter, page],
    queryFn: () => apiFetch<AuditLogListResponse>(`/api/v1/audit/?${queryParams.toString()}`),
  });

  const resolveMutation = useMutation({
    mutationFn: async (vars: {
      auditId: string;
      payload: AuditResolveRequest;
      goldenPayload?: GoldenQACreateRequest;
    }) => {
      const updated = await apiFetch<AuditLogResponse>(
        `/api/v1/audit/${vars.auditId}/resolve`,
        {
          method: 'PATCH',
          body: JSON.stringify(vars.payload),
        },
      );
      if (vars.goldenPayload) {
        await apiFetch('/api/v1/golden-qa/', {
          method: 'POST',
          body: JSON.stringify(vars.goldenPayload),
        });
      }
      return updated;
    },
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ['audit'] });
      void qc.invalidateQueries({ queryKey: ['golden-qa'] });
      setResolvingItem(null);
      setNotes('');
      setPromoteToGolden(false);
      setSourceDocId('');
      setResolveError(null);
    },
    onError: (err) => {
      setResolveError(err instanceof ApiError ? err.detail : 'Failed to resolve audit entry.');
    },
  });

  const openResolve = (item: AuditLogResponse) => {
    const sources = normalizeSources(item.retrieved_sources);
    const firstDoc =
      (sources[0]?.metadata?.document_id as string | undefined) ||
      sources[0]?.filename ||
      'manual-review';
    setResolvingItem(item);
    setNotes(item.instructor_notes ?? '');
    setResolveStatus('resolved');
    setPromoteToGolden(false);
    setSourceDocId(firstDoc);
    setResolveError(null);
  };

  const handleResolveSubmit = (e: FormEvent) => {
    e.preventDefault();
    if (!resolvingItem) return;
    if (!notes.trim()) {
      setResolveError('Enter resolution notes before submitting.');
      return;
    }

    const goldenPayload: GoldenQACreateRequest | undefined = promoteToGolden
      ? {
          question: resolvingItem.user_query,
          answer: notes.trim(),
          source_doc_id: sourceDocId.trim() || 'manual-review',
        }
      : undefined;

    resolveMutation.mutate({
      auditId: resolvingItem.id,
      payload: {
        instructor_notes: notes.trim(),
        status: resolveStatus,
      },
      goldenPayload,
    });
  };

  const items = data?.items ?? [];
  const total = data?.total ?? 0;

  return (
    <OpsLayout>
      {/* Header row: prose left, single KPI tile right */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div className="space-y-1">
          <h1 className="text-xl text-foreground">Audit queue</h1>
          <p className="text-sm text-muted-foreground">
            Review low-confidence or escalated responses and promote verified answers to Golden Q&A.
          </p>
        </div>

        <div className="rounded-xl bg-card border border-border px-5 py-3 shrink-0">
          <div className="text-xs text-muted-foreground">Matching entries</div>
          <div className="text-2xl text-foreground mt-0.5">{total}</div>
        </div>
      </div>

      <BandedCard
        icon={<ClipboardCheck className="w-4 h-4" />}
        title="Escalated & flagged conversations"
        actions={
          <Select
            aria-label="Filter by audit status"
            value={statusFilter}
            onChange={(e) => {
              setStatusFilter(e.target.value);
              setPage(0);
            }}
            className="h-8 text-xs"
          >
            <option value="">All statuses</option>
            <option value="pending">Pending</option>
            <option value="resolved">Resolved</option>
            <option value="escalated">Escalated</option>
          </Select>
        }
      >
        {isLoading ? (
          <div className="p-4 space-y-3">
            {[0, 1, 2].map((i) => (
              <div key={i} className="rounded-lg border border-border p-4 space-y-2">
                <div className="h-4 w-2/3 rounded bg-muted animate-pulse" />
                <div className="h-3 w-1/2 rounded bg-muted animate-pulse" />
              </div>
            ))}
          </div>
        ) : error ? (
          <div className="p-6 text-sm text-destructive-foreground">
            Unable to load audit entries.
          </div>
        ) : items.length === 0 ? (
          <div className="p-8 text-center space-y-2">
            <p className="text-sm text-foreground">No audit entries match this filter.</p>
            <p className="text-xs text-muted-foreground">
              Switch the status filter above to inspect other items.
            </p>
          </div>
        ) : (
          <div className="divide-y divide-border">
            {items.map((item) => {
              const sources = normalizeSources(item.retrieved_sources);
              const isExpanded = Boolean(expandedIds[item.id]);
              return (
                <div key={item.id} className="p-4 space-y-3">
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div className="space-y-1 min-w-0 flex-1">
                      <div className="flex items-center gap-2 flex-wrap">
                        <Badge tone={statusTone(item.status)}>{item.status}</Badge>
                        <ConfidenceMeter score={item.confidence_score} />
                        <span className="font-mono text-xs text-muted-foreground">
                          {item.id.slice(0, 8)}
                        </span>
                      </div>
                      <p className="text-sm text-foreground">{item.user_query}</p>
                    </div>

                    {canWrite && (
                      <Button variant="secondary" size="sm" onClick={() => openResolve(item)}>
                        <CheckCircle2 className="w-3.5 h-3.5" />
                        Resolve
                      </Button>
                    )}
                  </div>

                  <div className="rounded-lg bg-band border border-border p-3 text-xs text-foreground space-y-1">
                    <div className="text-muted-foreground">Assistant response</div>
                    <p className="whitespace-pre-wrap">{item.ai_response}</p>
                  </div>

                  {item.instructor_notes && (
                    <div className="rounded-lg bg-success text-success-foreground border border-border p-3 text-xs space-y-1">
                      <div>Resolution notes</div>
                      <p className="whitespace-pre-wrap">{item.instructor_notes}</p>
                    </div>
                  )}

                  {sources.length > 0 && (
                    <div>
                      <button
                        type="button"
                        onClick={() =>
                          setExpandedIds((prev) => ({ ...prev, [item.id]: !isExpanded }))
                        }
                        className="inline-flex items-center gap-1.5 text-xs text-muted-foreground hover:text-foreground cursor-pointer"
                      >
                        {isExpanded ? (
                          <ChevronDown className="w-3.5 h-3.5" />
                        ) : (
                          <ChevronRight className="w-3.5 h-3.5" />
                        )}
                        <span>
                          {sources.length} retrieved {sources.length === 1 ? 'source' : 'sources'}
                        </span>
                      </button>

                      {isExpanded && (
                        <div className="mt-2 grid grid-cols-1 md:grid-cols-2 gap-2">
                          {sources.map((src, idx) => (
                            <div
                              key={`${src.filename}-${idx}`}
                              className="rounded-lg bg-band border border-border p-2.5 text-xs space-y-1"
                            >
                              <div className="flex items-center gap-1.5 text-foreground">
                                <FileText className="w-3.5 h-3.5 text-muted-foreground shrink-0" />
                                <span className="truncate">{src.filename}</span>
                              </div>
                              <p className="text-muted-foreground line-clamp-3">{src.content}</p>
                            </div>
                          ))}
                        </div>
                      )}
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        )}

        {/* Pagination footer */}
        {total > PAGE_SIZE && (
          <div className="px-4 py-3 border-t border-border flex items-center justify-between text-xs text-muted-foreground">
            <span>
              Page {page + 1} of {Math.ceil(total / PAGE_SIZE)}
            </span>
            <div className="flex items-center gap-2">
              <Button
                variant="secondary"
                size="sm"
                disabled={page === 0}
                onClick={() => setPage((p) => Math.max(0, p - 1))}
              >
                Previous
              </Button>
              <Button
                variant="secondary"
                size="sm"
                disabled={(page + 1) * PAGE_SIZE >= total}
                onClick={() => setPage((p) => p + 1)}
              >
                Next
              </Button>
            </div>
          </div>
        )}
      </BandedCard>

      {/* Floating Resolution Modal */}
      {resolvingItem && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-foreground/25 p-4">
          <div className="w-full max-w-lg rounded-xl bg-popover text-popover-foreground border border-border p-6 space-y-4">
            <div className="flex items-center justify-between gap-2">
              <h2 className="text-base text-foreground">Resolve audit entry</h2>
              <button
                type="button"
                onClick={() => setResolvingItem(null)}
                className="p-1 rounded-lg text-muted-foreground hover:bg-muted cursor-pointer"
                aria-label="Close dialog"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <div className="rounded-lg bg-band border border-border p-3 text-xs text-foreground">
              {resolvingItem.user_query}
            </div>

            {resolveError && (
              <div className="rounded-lg bg-destructive text-destructive-foreground border border-border px-3 py-2 text-xs flex items-start gap-2">
                <AlertCircle className="w-4 h-4 shrink-0 mt-0.5" />
                <span>{resolveError}</span>
              </div>
            )}

            <form onSubmit={handleResolveSubmit} className="space-y-4">
              <div className="space-y-1.5">
                <label className="block text-xs text-muted-foreground">Resolution status</label>
                <Select
                  value={resolveStatus}
                  onChange={(e) => setResolveStatus(e.target.value as 'resolved' | 'escalated')}
                  className="w-full"
                >
                  <option value="resolved">Resolved</option>
                  <option value="escalated">Escalated</option>
                </Select>
              </div>

              <div className="space-y-1.5">
                <label className="block text-xs text-muted-foreground">
                  Verified answer / notes
                </label>
                <Textarea
                  rows={4}
                  value={notes}
                  onChange={(e) => setNotes(e.target.value)}
                  placeholder="Provide the verified answer or review notes…"
                />
              </div>

              <label className="flex items-center gap-2 text-xs text-foreground cursor-pointer">
                <input
                  type="checkbox"
                  checked={promoteToGolden}
                  onChange={(e) => setPromoteToGolden(e.target.checked)}
                  className="rounded border-input-border"
                />
                <span>Also save as Golden Q&A hotfix</span>
              </label>

              {promoteToGolden && (
                <div className="space-y-1.5">
                  <label className="block text-xs text-muted-foreground">
                    Source document ID
                  </label>
                  <Input
                    value={sourceDocId}
                    onChange={(e) => setSourceDocId(e.target.value)}
                    placeholder="Document ID or filename"
                  />
                </div>
              )}

              <div className="flex items-center justify-end gap-2 pt-2">
                <Button
                  type="button"
                  variant="secondary"
                  onClick={() => setResolvingItem(null)}
                  disabled={resolveMutation.isPending}
                >
                  Cancel
                </Button>
                <Button type="submit" variant="primary" disabled={resolveMutation.isPending}>
                  {resolveMutation.isPending ? 'Saving…' : 'Save resolution'}
                </Button>
              </div>
            </form>
          </div>
        </div>
      )}
    </OpsLayout>
  );
}

