export interface TokenResponse {
  access_token: string;
  token_type: 'bearer';
  expires_in: number;
}

export interface UserResponse {
  id: string;
  email_address: string;
  full_name: string;
  is_active: boolean;
  roles: string[];
  permissions: string[];
}

export interface ChatQueryRequest {
  query: string;
  conversation_id?: string | null;
  category?: string | null;
  vector_backend?: string;
  confidence_threshold?: number;
}

export interface RetrievedSourceSnapshot {
  sub_question?: string;
  filename: string;
  content: string;
  metadata: Record<string, unknown>;
}

export type EscalationCause =
  | 'low_confidence'
  | 'rate_limit'
  | 'network_error'
  | 'retrieval_error'
  | 'llm_error';

export type ChatSSEEvent =
  | { type: 'start'; query: string; conversation_id: string; status: 'processing' }
  | { type: 'status'; stage: string; message: string }
  | { type: 'sources'; count: number; sources: RetrievedSourceSnapshot[] }
  | { type: 'token'; content: string }
  | {
      type: 'audit_escalation';
      escalated: true;
      cause?: EscalationCause;
      audit_id: string;
      message: string;
    }
  | {
      type: 'done';
      answer: string;
      conversation_id: string;
      escalated_to_audit: boolean;
      escalation_cause?: EscalationCause | null;
      disclaimer: string | null;
      audit_id: string | null;
    };

export interface SourceCitation {
  document_id?: string | null;
  filename: string;
  category?: string | null;
  similarity_score?: number | null;
  content_snippet?: string | null;
}

export interface ChatQueryResponse {
  answer: string;
  conversation_id: string;
  sources: SourceCitation[];
  confidence_score: number; // Strictly never rendered in End-User UI
  escalated_to_audit: boolean;
  audit_id?: string | null;
  disclaimer?: string | null;
}

export interface DocumentResponse {
  id: string;
  filename: string;
  file_size: string;
  chunk_count: number;
  category: string;
  audience: string;
  status: string;
  vector_backend: string;
  uploaded_by_id: string;
  created_at: string;
  updated_at: string;
}

export interface DocumentListResponse {
  total: number;
  items: DocumentResponse[];
}

export interface AuditLogResponse {
  id: string;
  user_query: string;
  ai_response: string;
  confidence_score: number | null;
  retrieved_sources: RetrievedSourceSnapshot[] | Record<string, unknown> | null;
  status: string;
  instructor_notes: string | null;
  user_id: string | null;
  reviewed_by_id: string | null;
  created_at: string;
  updated_at: string;
}

export interface AuditLogListResponse {
  total: number;
  items: AuditLogResponse[];
}

export interface AuditResolveRequest {
  instructor_notes: string;
  status?: 'resolved' | 'escalated';
}

export interface GoldenQAEntry {
  question: string;
  answer: string;
  source_doc_id: string;
  instructor_id: string;
  match_score?: number | null;
}

export interface GoldenQAListResponse {
  total: number;
  items: GoldenQAEntry[];
}

export interface GoldenQACreateRequest {
  question: string;
  answer: string;
  source_doc_id: string;
  instructor_id?: string | null;
}

export interface GoldenQACheckResponse {
  matched: boolean;
  entry: GoldenQAEntry | null;
}

export interface ChatMessage {
  id: string;
  role: 'user' | 'assistant';
  content: string;
  sources?: RetrievedSourceSnapshot[];
  statusMessage?: string | null;
  escalatedToAudit?: boolean;
  escalationCause?: EscalationCause | null;
  escalationMessage?: string | null;
  disclaimer?: string | null;
  auditId?: string | null;
  isStreaming?: boolean;
  error?: string | null;
  createdAt: string;
}

export interface ChatThread {
  localId: string;
  conversationId: string | null;
  title: string;
  category: string | null;
  messages: ChatMessage[];
  updatedAt: string;
}

