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
export type Finding = Row & {
  finding_id: string;
  severity?: string;
  domain?: string;
  tier?: string;
  review_status: string;
  rule_or_method?: string;
  title?: string;
  description?: string;
  message?: string;
  source_locator?: string;
  file_id?: string;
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
  curated_rules: Row[];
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

  standardsKb(q?: string) {
    const qs = q && q.trim() ? '?q=' + encodeURIComponent(q.trim()) : '';
    return this.json<{ offline_only: boolean; entries: Row[]; uploaded_standard_hits: Row[] }>('/api/standards/kb' + qs);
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

  create(name: string, mode: string) {
    return this.json<Run>('/api/runs', {
      method: 'POST',
      body: JSON.stringify({ project_name: name, package_mode: mode }),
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
      ocr?: boolean;
      semantic?: boolean;
      hygiene?: boolean;
      cad_vlm?: boolean;
      seed_curated_rules?: boolean;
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

  findings(id: string, offset = 0, limit = 100) {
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
}
