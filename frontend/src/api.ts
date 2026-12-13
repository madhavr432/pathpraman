// V2 API contract: docs/openapi.json. Token stays in memory.
export type Row = Record<string, unknown>;
export type Health = { status: string; api_version: string; auth_configured: boolean; demo_mode: boolean };
export type AuthUser = { email: string; full_name: string; role: string };
export type AuthResponse = { access_token: string; token_type: string; user: AuthUser };
export type Run = Row & { run_id: string; project_name?: string; package_mode?: string; status?: string; current_stage?: string };
export type DprFile = Row & {
  file_id: string;
  original_name?: string;
  filename?: string;
  relative_path?: string;
  extension?: string;
  size_bytes?: number;
  ingestion_status?: string;
  error_message?: string | null;
};
export type FindingSource = {
  source_id?: string;
  file_id?: string;
  source_label?: string;
  source_role?: string;
  page_number?: number | null;
  sheet_name?: string | null;
  cell_ref?: string | null;
  slide_number?: number | null;
  source_locator?: string | null;
  extracted_value?: string | null;
  extraction_status?: string;
  evidence_relative_path?: string | null;
};
export type Finding = Row & {
  finding_id: string;
  severity?: string;
  domain?: string;
  tier?: string;
  review_status: string;
  extraction_status?: string;
  rule_or_method?: string;
  suggested_action?: string | null;
  code_clause_ref?: string | null;
  title?: string;
  description?: string;
  message?: string;
  source_locator?: string;
  file_id?: string;
  sources?: FindingSource[];
};
export type Job = Row & { job_id: string; status: string; progress?: number; stage?: string; error?: string; result?: Row };
export type RulebookStandard = {
  id: string;
  title: string;
  body: string;
  edition: string;
  domains: string[];
  mvp_support_status: string;
};
export type RulebookResponse = {
  offline_only: boolean;
  not_evaluated_label: string;
  standards: RulebookStandard[];
  curated_rules: { executable?: Row[]; pending_verification?: Row[] } | Row[];
};
export type CompletenessItem = Row & {
  item_id: string;
  category?: string;
  required_document?: string;
  status?: string;
  effective_status?: string;
  source_file_id?: string | null;
  source_locator?: string | null;
  notes?: string | null;
};
export type JudgementItem = Row & {
  item_id: string;
  category?: string;
  title?: string;
  source_ref?: string | null;
  guidance?: string | null;
  officer_decision?: {
    decision?: string;
    reviewer?: string;
    note?: string | null;
    decided_at?: string;
  } | null;
};
export type RunOverview = Run & {
  file_count: number;
  findings_total: number;
  severity_counts: { critical: number; major: number; minor: number; advisory: number };
  review_counts: { pending: number; confirmed: number; declined: number };
  cad_deferred_pages: number;
  vlm_pages_deferred: number;
  created_at?: string;
  updated_at?: string;
};
export type StandardDoc = {
  doc_id: string;
  body: 'IRC' | 'MoRTH' | 'NHAI' | 'Other';
  standard_title: string;
  edition: string;
  page_count: number;
  pdf_available: boolean;
  pdf_filename?: string | null;
  pdf_url?: string | null;
  official_url: string;
};
export type SheetPreview = {
  file_id: string;
  file_name: string;
  sheet_name: string;
  target_cell?: string | null;
  formula?: string | null;
  columns: string[];
  rows: Array<{
    row_number: number;
    cells: Array<{ coord: string; value: string; formula?: string | null; is_target: boolean }>;
  }>;
};
export type FindingContextSource = {
  source_label: string;
  file_id?: string | null;
  file_name: string;
  extension: string;
  page_number?: number | null;
  slide_number?: number | null;
  sheet_name?: string | null;
  cell_ref?: string | null;
  location_label: string;
  extracted_value?: string | null;
  extraction_status?: string | null;
  image_url?: string | null;
  pdf_url?: string | null;
  text_excerpt?: string | null;
  sheet_preview?: SheetPreview | null;
};
export type FindingContextResponse = {
  run_id: string;
  finding_id: string;
  title: string;
  severity?: string;
  tier?: string;
  domain?: string;
  sources: FindingContextSource[];
};
export type RunDiagnosticsResponse = {
  run_id: string;
  summary: {
    ocr_fails_count: number;
    excel_fail_groups: number;
    excel_fail_cells: number;
    calculation_issues_count: number;
    ai_fails_count: number;
    unprocessed_items_count: number;
    cad_deferred_pages: number;
    ocr_pages_deferred: number;
    vlm_pages_deferred: number;
  };
  ocr_fails: Array<{
    file_id: string;
    file_name: string;
    page_number?: number | null;
    location_label: string;
    tag: string;
    status: string;
    line_count: number;
    sample_text?: string | null;
    error_message?: string | null;
    image_url?: string | null;
    pdf_url?: string | null;
  }>;
  excel_fails: Array<{
    file_id: string;
    file_name: string;
    sheet_name: string;
    error_token: string;
    location_label: string;
    count: number;
    sample_cells: string[];
    finding_ids: string[];
    preview_url?: string | null;
  }>;
  calculation_issues: Array<{
    finding_id: string;
    severity?: string;
    tier?: string;
    domain?: string;
    title: string;
    review_status?: string;
    method: string;
    locations: string[];
    image_url?: string | null;
  }>;
  ai_fails: Array<{
    tag: string;
    file_id?: string | null;
    file_name: string;
    page_number?: number | null;
    location_label: string;
    reasons: string[];
    finding_id?: string | null;
    image_url?: string | null;
    pdf_url?: string | null;
  }>;
  unprocessed: Array<{
    tag: string;
    kind: string;
    file_id?: string | null;
    file_name: string;
    page_number?: number | null;
    location_label: string;
    reason: string;
    image_url?: string | null;
    pdf_url?: string | null;
  }>;
  deferred_cad_files: Array<{
    tag: string;
    kind: string;
    file_id: string;
    file_name: string;
    deferred_count: number;
    deferred_pages: number[];
    pdf_url?: string | null;
    sample_thumbnails: Array<{ page_number: number; location_label: string; image_url: string }>;
  }>;
};
export type RevisionDiffResponse = {
  run_id: string;
  has_prior_run: boolean;
  prior_run?: {
    run_id: string;
    project_name?: string;
    revision_label?: string;
    created_at?: string;
    findings_total: number;
  } | null;
  summary: { resolved_count: number; still_open_count: number; new_count: number };
  resolved_from_prior: Array<{ prior_finding_id: string; severity?: string; domain?: string; title: string }>;
  still_open_ids: string[];
  new_in_current_ids: string[];
};
export type OllamaStatusResponse = {
  reachable: boolean;
  endpoint: string;
  installed_models: string[];
  loaded_in_vram: string[];
  chat_model: string;
  chat_model_ready: boolean;
  vlm_model: string;
  vlm_model_ready: boolean;
  max_loaded_models_env?: string | null;
  reason?: string | null;
};
export type ChatCitation = {
  source_type: string;
  id?: string;
  finding_id?: string;
  doc_id?: string;
  title?: string;
  clause_ref?: string;
  source_a?: string;
  source_b?: string;
  mvp_check_status?: string;
};
export type ChatAskResponse = {
  session_id: string;
  message_id: string;
  user_message_id: string;
  scope_type: 'home' | 'review';
  run_id?: string | null;
  language: 'en' | 'hi';
  mode: string;
  llm_status: string;
  model: string;
  answer: string;
  citations: ChatCitation[];
  suggested_followups: string[];
  grounding_warnings: string[];
  disclaimer: string;
};
export type ChatSessionSummary = {
  session_id: string;
  run_id?: string | null;
  scope_type: 'home' | 'review';
  title: string;
  language: string;
  updated_at: string;
};
export type RunSummary = {
  run: Run;
  file_count: number;
  missing_blank_count: number;
  findings_by_severity: Record<string, number>;
  pipeline_events: Row[];
};

export const runPath = (id: string) => '/api/runs/' + encodeURIComponent(id);

export class Api {
  constructor(private token: string) {}

  async response(path: string, init: RequestInit = {}): Promise<Response> {
    const headers = new Headers(init.headers);
    if (this.token) headers.set('Authorization', 'Bearer ' + this.token);
    if (typeof init.body === 'string') headers.set('Content-Type', 'application/json');
    const response = await fetch(path, { ...init, headers, cache: 'no-store' });
    if (!response.ok) {
      let detail = 'API request failed (HTTP ' + response.status + '). Check authorization, input or service status.';
      try {
        const data = (await response.json()) as { detail?: string };
        if (data?.detail) detail = data.detail;
      } catch {}
      throw new Error(detail);
    }
    return response;
  }

  async json<T>(path: string, init: RequestInit = {}): Promise<T> {
    return (await this.response(path, init)).json() as Promise<T>;
  }

  health() {
    return this.json<Health>('/health');
  }

  signup(email: string, password: string, fullName = '') {
    return this.json<AuthResponse>('/api/auth/signup', {
      method: 'POST',
      body: JSON.stringify({ email, password, full_name: fullName }),
    });
  }

  login(email: string, password: string) {
    return this.json<AuthResponse>('/api/auth/login', {
      method: 'POST',
      body: JSON.stringify({ email, password }),
    });
  }

  rulebook() {
    return this.json<RulebookResponse>('/api/rulebook');
  }

  indexStandardPdf(file: File, body: 'IRC' | 'MoRTH' | 'NHAI' | 'Other', title: string, edition: string) {
    const data = new FormData();
    data.append('file', file);
    data.append('body', body);
    data.append('standard_title', title);
    data.append('edition', edition);
    return this.json<Row>('/api/standards/index', { method: 'POST', body: data });
  }

  runs() {
    return this.json<Run[]>('/api/runs');
  }

  create(name: string, mode: string, revisionLabel = 'R1', parentRunId: string | null = null) {
    return this.json<Run>('/api/runs', {
      method: 'POST',
      body: JSON.stringify({
        project_name: name,
        package_mode: mode,
        revision_label: revisionLabel,
        parent_run_id: parentRunId,
      }),
    });
  }

  summary(id: string) {
    return this.json<RunSummary>(runPath(id) + '/summary');
  }

  requirements(id: string) {
    return this.json<Row[]>(runPath(id) + '/requirements');
  }

  addRequirement(
    id: string,
    req: {
      requirement_id: string;
      standard_title: string;
      edition_year?: number | null;
      clause_ref?: string | null;
      rule_logic: Record<string, unknown>;
      units?: string | null;
      applicability?: string;
      verification_status?: string;
      authoritative_source?: string | null;
    }
  ) {
    return this.json<Row>(runPath(id) + '/requirements', {
      method: 'POST',
      body: JSON.stringify(req),
    });
  }

  files(id: string) {
    return this.json<DprFile[]>(runPath(id) + '/files');
  }

  upload(id: string, file: File) {
    const data = new FormData();
    data.append('file', file);
    return this.json<Row>(runPath(id) + '/uploads', { method: 'POST', body: data });
  }

  uploadBatch(id: string, files: File[]) {
    const data = new FormData();
    for (const file of files) data.append('files', file);
    return this.json<{ run_id: string; uploaded_count: number; files: Row[] }>(runPath(id) + '/uploads/batch', {
      method: 'POST',
      body: data,
    });
  }

  uploadWithProgress(
    id: string,
    file: File,
    onProgress: (loaded: number, total: number) => void
  ): Promise<Row> {
    return new Promise((resolve, reject) => {
      const xhr = new XMLHttpRequest();
      xhr.open('POST', runPath(id) + '/uploads');
      if (this.token) xhr.setRequestHeader('Authorization', 'Bearer ' + this.token);
      xhr.upload.onprogress = (evt) => {
        if (evt.lengthComputable) onProgress(evt.loaded, evt.total);
      };
      xhr.onload = () => {
        if (xhr.status >= 200 && xhr.status < 300) {
          try {
            resolve(JSON.parse(xhr.responseText) as Row);
          } catch {
            resolve({});
          }
          return;
        }
        let detail = `Upload failed (HTTP ${xhr.status}).`;
        try {
          const parsed = JSON.parse(xhr.responseText) as { detail?: string };
          if (parsed?.detail) detail = parsed.detail;
        } catch {}
        reject(new Error(detail));
      };
      xhr.onerror = () => reject(new Error('Network error while uploading file.'));
      const data = new FormData();
      data.append('file', file);
      xhr.send(data);
    });
  }

  extractFile(id: string, fileId: string) {
    return this.json<Row>(runPath(id) + '/files/' + encodeURIComponent(fileId) + '/extract', {
      method: 'POST',
    });
  }

  completeness(id: string) {
    return this.json<CompletenessItem[]>(runPath(id) + '/completeness');
  }

  analytical(id: string, table: string) {
    return this.json<Row[]>(runPath(id) + '/analytical/' + encodeURIComponent(table));
  }

  startPipeline(
    id: string,
    opts: {
      file_ids?: string[];
      audit_profile?: 'standard' | 'full_dpr';
      cad_depth?: 'standard' | 'exhaustive';
      ocr?: boolean;
      semantic?: boolean;
      hygiene?: boolean;
      cad_vlm?: boolean;
      seed_curated_rules?: boolean;
      max_ocr_pages?: number;
      max_passages?: number;
      max_vlm_pages?: number;
    }
  ) {
    return this.json<Job>(runPath(id) + '/jobs/pipeline', {
      method: 'POST',
      body: JSON.stringify(opts),
    });
  }

  job(id: string, jobId: string) {
    return this.json<Job>(runPath(id) + '/jobs/' + encodeURIComponent(jobId));
  }

  pipelineStatus(id: string) {
    return this.json<Row>(runPath(id) + '/pipeline/status');
  }

  comparisons(id: string) {
    return this.json<Row[]>(runPath(id) + '/comparisons');
  }

  findings(id: string, offset = 0, limit = 2000) {
    return this.json<Finding[]>(runPath(id) + '/findings?limit=' + limit + '&offset=' + offset);
  }

  decide(id: string, findingId: string, decision: string, comment: string) {
    return this.json<Row>('/api/findings/' + encodeURIComponent(findingId) + '/decision', {
      method: 'PATCH',
      body: JSON.stringify({ run_id: id, decision, comment }),
    });
  }

  search(id: string, query: string) {
    return this.json<unknown>(runPath(id) + '/semantic/search', {
      method: 'POST',
      body: JSON.stringify({ query, top_k: 5 }),
    });
  }

  async fetchBlob(path: string): Promise<Blob> {
    return (await this.response(path)).blob();
  }

  async download(path: string, name: string) {
    const blob = await this.fetchBlob(path);
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = name;
    a.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  async openPdfInNewTab(path: string, pageNumber?: number | null) {
    const blob = await this.fetchBlob(path);
    const url = URL.createObjectURL(blob);
    const fragment = pageNumber && pageNumber > 0 ? `#page=${pageNumber}` : '';
    window.open(url + fragment, '_blank', 'noopener');
    setTimeout(() => URL.revokeObjectURL(url), 60000);
  }

  bulkDecide(
    id: string,
    findingIds: string[],
    decision: 'confirm' | 'dismiss' | 'needs_info',
    comment = ''
  ) {
    return this.json<{ run_id: string; decision: string; updated_count: number; skipped_count: number }>(
      runPath(id) + '/findings/bulk-decision',
      {
        method: 'POST',
        body: JSON.stringify({
          finding_ids: findingIds,
          decision,
          comment: comment || null,
        }),
      }
    );
  }

  revisionDiff(id: string) {
    return this.json<RevisionDiffResponse>(runPath(id) + '/revision-diff');
  }

  ollamaStatus() {
    return this.json<OllamaStatusResponse>('/api/system/ollama-status');
  }

  runsOverview() {
    return this.json<RunOverview[]>('/api/runs-overview');
  }

  standardsDocuments(body?: 'IRC' | 'MoRTH' | 'NHAI' | 'Other') {
    const q = body ? `?body=${encodeURIComponent(body)}` : '';
    return this.json<{ documents: StandardDoc[]; total: number }>('/api/standards/documents' + q);
  }

  standardsKb(params: string | { q?: string; body?: string; top_k?: number } = {}) {
    const p = typeof params === 'string' ? { q: params } : params;
    const qs = new URLSearchParams();
    if (p.q && p.q.trim()) qs.set('q', p.q.trim());
    if (p.body) qs.set('body', p.body);
    if (p.top_k) qs.set('top_k', String(p.top_k));
    const suffix = qs.toString() ? `?${qs.toString()}` : '';
    return this.json<{
      offline_only: boolean;
      entries: Array<Row & { entry_id: string; body: string; standard_id: string; standard_title: string; clause_ref: string; domain: string; topic: string; summary_en: string; summary_hi?: string; mvp_check_status: string }>;
      uploaded_standard_hits: Row[];
    }>('/api/standards/kb' + suffix);
  }

  diagnostics(id: string) {
    return this.json<RunDiagnosticsResponse>(runPath(id) + '/diagnostics');
  }

  sheetPreview(id: string, fileId: string, sheet: string, cell?: string) {
    const qs = new URLSearchParams({ sheet });
    if (cell) qs.set('cell', cell);
    return this.json<SheetPreview>(
      runPath(id) + '/files/' + encodeURIComponent(fileId) + '/sheet-preview?' + qs.toString()
    );
  }

  findingContext(id: string, findingId: string) {
    return this.json<FindingContextResponse>(
      runPath(id) + '/findings/' + encodeURIComponent(findingId) + '/context'
    );
  }

  judgement(id: string) {
    return this.json<JudgementItem[]>(runPath(id) + '/judgement');
  }

  decideJudgement(
    id: string,
    itemId: string,
    decision: 'pending' | 'reviewed' | 'needs_info' | 'clarification_required' | 'not_applicable',
    note: string
  ) {
    return this.json<JudgementItem>(runPath(id) + '/judgement/' + encodeURIComponent(itemId) + '/decision', {
      method: 'PATCH',
      body: JSON.stringify({ decision, note: note || null }),
    });
  }

  chatAsk(body: { message: string; run_id?: string | null; session_id?: string | null; language?: 'en' | 'hi' }) {
    return this.json<ChatAskResponse>('/api/chat', {
      method: 'POST',
      body: JSON.stringify(body),
    });
  }

  chatSessions(runId?: string | null, scopeType?: 'home' | 'review') {
    const qs = new URLSearchParams();
    if (runId) qs.set('run_id', runId);
    if (scopeType) qs.set('scope_type', scopeType);
    const suffix = qs.toString() ? `?${qs.toString()}` : '';
    return this.json<ChatSessionSummary[]>('/api/chat/sessions' + suffix);
  }

  chatSessionMessages(sessionId: string) {
    return this.json<{
      session: ChatSessionSummary;
      messages: Array<{ message_id: string; role: 'user' | 'assistant'; content: string; citations?: ChatCitation[]; created_at: string }>;
    }>('/api/chat/sessions/' + encodeURIComponent(sessionId));
  }
}
