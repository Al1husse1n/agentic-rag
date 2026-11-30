import { useRef, useState } from 'react';
import type { FormEvent } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { FileText, Upload, AlertCircle, RefreshCw } from 'lucide-react';
import { OpsLayout } from '../../components/layout/OpsLayout';
import { Badge, BandedCard, Button, Input, Select } from '../../components/ui/primitives';
import { domainConfig } from '../../config/domain.config';
import { useAuth } from '../../context/auth-context';
import { apiFetch, ApiError } from '../../lib/api-client';
import type { DocumentListResponse, DocumentResponse } from '../../types/api';

const PAGE_SIZE = 20;
const MAX_FILE_BYTES = 50 * 1024 * 1024;
const ALLOWED_EXTENSIONS = ['.pdf', '.docx', '.txt'];

function docStatusTone(status: string) {
  if (status === 'indexed' || status === 'completed') return 'success';
  if (status === 'failed') return 'destructive';
  return 'warning';
}

function isProcessingDocStatus(status: string): boolean {
  return status === 'pending' || status === 'vectorizing' || status === 'processing';
}

export function DocumentsPage() {
  const { hasPermission } = useAuth();
  const canWrite = hasPermission('documents:write');
  const qc = useQueryClient();

  const [page, setPage] = useState(0);
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [category, setCategory] = useState<string>(domainConfig.categories[0] ?? 'General');
  const [audience, setAudience] = useState<string>('General Public');
  const [uploadError, setUploadError] = useState<string | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const queryParams = new URLSearchParams({
    skip: String(page * PAGE_SIZE),
    limit: String(PAGE_SIZE),
  });

  const { data, isLoading, error } = useQuery({
    queryKey: ['documents', page],
    queryFn: () => apiFetch<DocumentListResponse>(`/api/v1/documents/?${queryParams.toString()}`),
    refetchInterval: (query) => {
      const items = query.state.data?.items ?? [];
      const hasPending = items.some((d) => isProcessingDocStatus(d.status));
      return hasPending ? 4000 : false;
    },
  });

  const uploadMutation = useMutation({
    mutationFn: async (file: File) => {
      const formData = new FormData();
      formData.append('file', file);
      formData.append('category', category);
      formData.append('audience', audience.trim() || 'General Public');
      formData.append('vector_backend', domainConfig.defaultVectorBackend);

      return apiFetch<DocumentResponse>('/api/v1/documents/upload', {
        method: 'POST',
        body: formData,
      });
    },
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ['documents'] });
      setSelectedFile(null);
      setUploadError(null);
      if (fileInputRef.current) {
        fileInputRef.current.value = '';
      }
    },
    onError: (err) => {
      setUploadError(err instanceof ApiError ? err.detail : 'Upload failed.');
    },
  });

  const handleFileChange = (file: File | null) => {
    setUploadError(null);
    if (!file) {
      setSelectedFile(null);
      return;
    }
    const lowerName = file.name.toLowerCase();
    const validExt = ALLOWED_EXTENSIONS.some((ext) => lowerName.endsWith(ext));
    if (!validExt) {
      setUploadError('Only .pdf, .docx, and .txt files are supported.');
      setSelectedFile(null);
      return;
    }
    if (file.size > MAX_FILE_BYTES) {
      setUploadError('File exceeds the 50 MB limit.');
      setSelectedFile(null);
      return;
    }
    setSelectedFile(file);
  };

  const handleUpload = (e: FormEvent) => {
    e.preventDefault();
    if (!selectedFile) {
      setUploadError('Select a document to upload.');
      return;
    }
    uploadMutation.mutate(selectedFile);
  };

  const items = data?.items ?? [];
  const total = data?.total ?? 0;
  const isPolling = items.some((d) => isProcessingDocStatus(d.status));

  return (
    <OpsLayout>
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div className="space-y-1">
          <h1 className="text-xl text-foreground">{domainConfig.knowledgeBaseLabel}</h1>
          <p className="text-sm text-muted-foreground">
            Upload and monitor indexed source documents (.pdf, .docx, .txt up to 50 MB).
          </p>
        </div>

        <div className="rounded-xl bg-card border border-border px-5 py-3 shrink-0">
          <div className="text-xs text-muted-foreground">Total documents</div>
          <div className="text-2xl text-foreground mt-0.5">{total}</div>
        </div>
      </div>

      {canWrite && (
        <BandedCard icon={<Upload className="w-4 h-4" />} title="Upload document">
          <form onSubmit={handleUpload} className="p-4 space-y-4">
            {uploadError && (
              <div className="rounded-lg bg-destructive text-destructive-foreground border border-border px-3 py-2 text-xs flex items-start gap-2">
                <AlertCircle className="w-4 h-4 shrink-0 mt-0.5" />
                <span>{uploadError}</span>
              </div>
            )}

            <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
              <div className="space-y-1.5">
                <label className="block text-xs text-muted-foreground">File (.pdf, .docx, .txt)</label>
                <Input
                  ref={fileInputRef}
                  type="file"
                  accept=".pdf,.docx,.txt"
                  onChange={(e) => handleFileChange(e.target.files?.[0] ?? null)}
                  className="pt-2 text-xs"
                />
              </div>

              <div className="space-y-1.5">
                <label className="block text-xs text-muted-foreground">Category</label>
                <Select
                  value={category}
                  onChange={(e) => setCategory(e.target.value)}
                  className="w-full"
                >
                  {domainConfig.categories.map((cat) => (
                    <option key={cat} value={cat}>
                      {cat}
                    </option>
                  ))}
                </Select>
              </div>

              <div className="space-y-1.5">
                <label className="block text-xs text-muted-foreground">Audience</label>
                <Input
                  value={audience}
                  onChange={(e) => setAudience(e.target.value)}
                  placeholder="General Public"
                />
              </div>
            </div>

            <div className="flex justify-end">
              <Button
                type="submit"
                variant="primary"
                disabled={!selectedFile || uploadMutation.isPending}
              >
                <Upload className="w-4 h-4" />
                {uploadMutation.isPending ? 'Uploading…' : 'Upload & index'}
              </Button>
            </div>
          </form>
        </BandedCard>
      )}

      <BandedCard
        icon={<FileText className="w-4 h-4" />}
        title={`Indexed ${domainConfig.knowledgeBaseLabel.toLowerCase()}`}
        actions={
          isPolling ? (
            <span className="inline-flex items-center gap-1.5 text-xs text-muted-foreground">
              <RefreshCw className="w-3.5 h-3.5 animate-spin" />
              Updating status…
            </span>
          ) : null
        }
      >
        {isLoading ? (
          <div className="p-4 space-y-2">
            {[0, 1, 2].map((i) => (
              <div key={i} className="h-10 rounded bg-muted animate-pulse" />
            ))}
          </div>
        ) : error ? (
          <div className="p-6 text-sm text-destructive-foreground">
            Unable to load documents.
          </div>
        ) : items.length === 0 ? (
          <div className="p-8 text-center text-sm text-muted-foreground">
            No documents uploaded yet.
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="bg-band text-band-foreground border-b border-border">
                <tr>
                  <th className="px-4 py-2.5">Filename</th>
                  <th className="px-4 py-2.5">Category</th>
                  <th className="px-4 py-2.5">Audience</th>
                  <th className="px-4 py-2.5">Status</th>
                  <th className="px-4 py-2.5">Chunks</th>
                  <th className="px-4 py-2.5">Size</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {items.map((doc) => (
                  <tr key={doc.id} className="hover:bg-band/50 transition-colors">
                    <td className="px-4 py-3 text-foreground">{doc.filename}</td>
                    <td className="px-4 py-3 text-muted-foreground">{doc.category}</td>
                    <td className="px-4 py-3 text-muted-foreground">{doc.audience}</td>
                    <td className="px-4 py-3">
                      <Badge tone={docStatusTone(doc.status)}>{doc.status}</Badge>
                    </td>
                    <td className="px-4 py-3 font-mono text-foreground">{doc.chunk_count}</td>
                    <td className="px-4 py-3 text-muted-foreground">{doc.file_size}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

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
    </OpsLayout>
  );
}

