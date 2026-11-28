import { useState } from 'react';
import type { FormEvent } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { BookmarkCheck, Plus, FlaskConical, AlertCircle } from 'lucide-react';
import { OpsLayout } from '../../components/layout/OpsLayout';
import { Badge, BandedCard, Button, Input, Textarea } from '../../components/ui/primitives';
import { useAuth } from '../../context/auth-context';
import { apiFetch, ApiError } from '../../lib/api-client';
import type {
  GoldenQACheckResponse,
  GoldenQACreateRequest,
  GoldenQAEntry,
  GoldenQAListResponse,
} from '../../types/api';

export function GoldenQAPage() {
  const { hasPermission } = useAuth();
  const canWrite = hasPermission('audit:write');
  const qc = useQueryClient();

  // Create form state
  const [question, setQuestion] = useState('');
  const [answer, setAnswer] = useState('');
  const [sourceDocId, setSourceDocId] = useState('');
  const [createError, setCreateError] = useState<string | null>(null);

  // Sandbox check state
  const [testQuestion, setTestQuestion] = useState('');
  const [testThreshold, setTestThreshold] = useState('0.75');
  const [checkResult, setCheckResult] = useState<GoldenQACheckResponse | null>(null);
  const [checkError, setCheckError] = useState<string | null>(null);

  const { data, isLoading, error } = useQuery({
    queryKey: ['golden-qa'],
    queryFn: () => apiFetch<GoldenQAListResponse>('/api/v1/golden-qa/'),
  });

  const createMutation = useMutation({
    mutationFn: (payload: GoldenQACreateRequest) =>
      apiFetch<GoldenQAEntry>('/api/v1/golden-qa/', {
        method: 'POST',
        body: JSON.stringify(payload),
      }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ['golden-qa'] });
      setQuestion('');
      setAnswer('');
      setSourceDocId('');
      setCreateError(null);
    },
    onError: (err) => {
      setCreateError(err instanceof ApiError ? err.detail : 'Failed to create Golden Q&A entry.');
    },
  });

  const checkMutation = useMutation({
    mutationFn: (payload: { question: string; threshold: number }) =>
      apiFetch<GoldenQACheckResponse>('/api/v1/golden-qa/check', {
        method: 'POST',
        body: JSON.stringify(payload),
      }),
    onSuccess: (res) => {
      setCheckResult(res);
      setCheckError(null);
    },
    onError: (err) => {
      setCheckError(err instanceof ApiError ? err.detail : 'Failed to test cache match.');
    },
  });

  const handleCreate = (e: FormEvent) => {
    e.preventDefault();
    setCreateError(null);
    if (question.trim().length < 2 || answer.trim().length < 2 || !sourceDocId.trim()) {
      setCreateError('Provide a question, verified answer, and source document ID.');
      return;
    }
    createMutation.mutate({
      question: question.trim(),
      answer: answer.trim(),
      source_doc_id: sourceDocId.trim(),
    });
  };

  const handleCheck = (e: FormEvent) => {
    e.preventDefault();
    setCheckError(null);
    if (!testQuestion.trim()) {
      setCheckError('Enter a sample question to test.');
      return;
    }
    const parsedThreshold = Number.parseFloat(testThreshold);
    checkMutation.mutate({
      question: testQuestion.trim(),
      threshold: Number.isFinite(parsedThreshold) ? parsedThreshold : 0.75,
    });
  };

  const items = data?.items ?? [];
  const total = data?.total ?? items.length;

  return (
    <OpsLayout>
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div className="space-y-1">
          <h1 className="text-xl text-foreground">Golden Q&A hotfixes</h1>
          <p className="text-sm text-muted-foreground">
            Manage verified override answers and test semantic cache matching live.
          </p>
        </div>

        <div className="rounded-xl bg-card border border-border px-5 py-3 shrink-0">
          <div className="text-xs text-muted-foreground">Active overrides</div>
          <div className="text-2xl text-foreground mt-0.5">{total}</div>
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {/* Test Cache Match Sandbox */}
        <BandedCard icon={<FlaskConical className="w-4 h-4" />} title="Test cache match">
          <form onSubmit={handleCheck} className="p-4 space-y-4">
            {checkError && (
              <div className="rounded-lg bg-destructive text-destructive-foreground border border-border px-3 py-2 text-xs flex items-start gap-2">
                <AlertCircle className="w-4 h-4 shrink-0 mt-0.5" />
                <span>{checkError}</span>
              </div>
            )}

            <div className="space-y-1.5">
              <label className="block text-xs text-muted-foreground">Sample question</label>
              <Input
                value={testQuestion}
                onChange={(e) => setTestQuestion(e.target.value)}
                placeholder="Type a question to test against overrides…"
              />
            </div>

            <div className="flex items-end gap-3">
              <div className="w-32 space-y-1.5">
                <label className="block text-xs text-muted-foreground">Threshold</label>
                <Input
                  type="number"
                  step="0.05"
                  min="0"
                  max="1"
                  value={testThreshold}
                  onChange={(e) => setTestThreshold(e.target.value)}
                />
              </div>

              <Button type="submit" variant="primary" disabled={checkMutation.isPending}>
                <FlaskConical className="w-4 h-4" />
                {checkMutation.isPending ? 'Testing…' : 'Run check'}
              </Button>
            </div>

            {checkResult && (
              <div className="rounded-lg bg-band border border-border p-3 space-y-2 text-xs">
                <div className="flex items-center justify-between gap-2">
                  <Badge tone={checkResult.matched ? 'success' : 'neutral'}>
                    {checkResult.matched ? 'Matched' : 'No match'}
                  </Badge>
                  {checkResult.entry?.match_score !== undefined &&
                    checkResult.entry?.match_score !== null && (
                      <span className="font-mono text-foreground">
                        Score: {Math.round(checkResult.entry.match_score * 100)}%
                      </span>
                    )}
                </div>
                {checkResult.entry && (
                  <div className="space-y-1 text-foreground">
                    <div className="text-muted-foreground">{checkResult.entry.question}</div>
                    <p className="whitespace-pre-wrap">{checkResult.entry.answer}</p>
                  </div>
                )}
              </div>
            )}
          </form>
        </BandedCard>

        {/* Create Override */}
        {canWrite && (
          <BandedCard icon={<Plus className="w-4 h-4" />} title="Add Golden Q&A override">
            <form onSubmit={handleCreate} className="p-4 space-y-3">
              {createError && (
                <div className="rounded-lg bg-destructive text-destructive-foreground border border-border px-3 py-2 text-xs flex items-start gap-2">
                  <AlertCircle className="w-4 h-4 shrink-0 mt-0.5" />
                  <span>{createError}</span>
                </div>
              )}

              <div className="space-y-1.5">
                <label className="block text-xs text-muted-foreground">Question</label>
                <Input
                  value={question}
                  onChange={(e) => setQuestion(e.target.value)}
                  placeholder="Exact or representative question"
                />
              </div>

              <div className="space-y-1.5">
                <label className="block text-xs text-muted-foreground">Verified answer</label>
                <Textarea
                  rows={3}
                  value={answer}
                  onChange={(e) => setAnswer(e.target.value)}
                  placeholder="Authoritative answer to return on match…"
                />
              </div>

              <div className="space-y-1.5">
                <label className="block text-xs text-muted-foreground">Source document ID</label>
                <Input
                  value={sourceDocId}
                  onChange={(e) => setSourceDocId(e.target.value)}
                  placeholder="Document ID or policy reference"
                />
              </div>

              <div className="flex justify-end pt-1">
                <Button type="submit" variant="primary" disabled={createMutation.isPending}>
                  <Plus className="w-4 h-4" />
                  {createMutation.isPending ? 'Saving…' : 'Save override'}
                </Button>
              </div>
            </form>
          </BandedCard>
        )}
      </div>

      {/* Overrides List */}
      <BandedCard icon={<BookmarkCheck className="w-4 h-4" />} title="Saved overrides">
        {isLoading ? (
          <div className="p-4 space-y-2">
            {[0, 1].map((i) => (
              <div key={i} className="h-14 rounded bg-muted animate-pulse" />
            ))}
          </div>
        ) : error ? (
          <div className="p-6 text-sm text-destructive-foreground">
            Unable to load Golden Q&A entries.
          </div>
        ) : items.length === 0 ? (
          <div className="p-8 text-center text-sm text-muted-foreground">
            No Golden Q&A overrides saved yet.
          </div>
        ) : (
          <div className="divide-y divide-border">
            {items.map((entry, idx) => (
              <div key={`${entry.source_doc_id}-${idx}`} className="p-4 space-y-2">
                <div className="flex items-start justify-between gap-3">
                  <p className="text-sm text-foreground">{entry.question}</p>
                  <span className="font-mono text-xs text-muted-foreground shrink-0">
                    {entry.source_doc_id}
                  </span>
                </div>
                <p className="text-xs text-muted-foreground whitespace-pre-wrap">{entry.answer}</p>
              </div>
            ))}
          </div>
        )}
      </BandedCard>
    </OpsLayout>
  );
}

