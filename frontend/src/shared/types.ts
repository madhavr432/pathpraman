export type UserRole = 'Lead Reviewer' | 'Highway Engineer' | 'DPR Consultant' | 'Technical Reviewer' | 'Project Officer' | 'Administrator';

export interface UserProfile {
  id: string;
  name: string;
  shortName: string;
  email: string;
  organization: string;
  designation: string;
  department: string;
  role: UserRole;
  approvalStatus: 'Approved' | 'Pending Admin Review';
  preferences: {
    compactTables: boolean;
    emailOnRunFinish: boolean;
  };
}

export type DocumentCategory =
  | 'Main DPR Report'
  | 'BOQ & Cost'
  | 'GIS Alignment'
  | 'Technical Annexure'
  | 'Briefing Deck'
  | 'Land Acquisition 3A Gazette';

export interface DprDocument {
  id: string;
  projectId: string;
  filename: string;
  category: DocumentCategory;
  sizeLabel: string;
  sizeBytes: number;
  uploadStatus: 'Stored' | 'Failed';
  extractionStatus: 'Indexed' | 'Parsed' | 'Geometry Valid' | 'OCR Running' | 'Parse Warning' | 'Failed';
  extractionDetail: string;
  warnings: string;
  pageCount?: number;
  sheetNames?: string[];
  extractedExcerpt: string;
  uploadedAt: string;
}

export type EvaluationState =
  | 'Passed'
  | 'Failed'
  | 'Insufficient Data'
  | 'Not Evaluated'
  | 'Not Implemented';

export type ValidationReviewStatus =
  | 'Verified'
  | 'Pending Human Review'
  | 'Awaiting Input'
  | 'Manual Review';

export interface ValidationCheck {
  id: string;
  projectId: string;
  checkName: string;
  description: string;
  declaredValue: string;
  calculatedValue: string;
  unitDiff: string;
  isErrorDiff?: boolean;
  ruleRef: string;
  state: EvaluationState;
  reviewStatus: ValidationReviewStatus;
}

export type ObservationSeverity = 'Critical' | 'Warning' | 'Advisory';
export type ObservationCategory = 'Cross-Document' | 'GIS / Alignment' | 'BOQ Arithmetic' | 'Compliance';
export type ObservationReviewStatus =
  | 'Pending Human Review'
  | 'Confirmed Discrepancy'
  | 'Clarification Requested'
  | 'Dismissed';

export interface Observation {
  id: string;
  projectId: string;
  title: string;
  sourceSummary: string;
  severity: ObservationSeverity;
  category: ObservationCategory;
  chainage: string;
  reviewStatus: ObservationReviewStatus;
  confidence: number;
  declaredDetail: string;
  evidenceDocs: string[];
  reviewerNote: string;
  comparisonId?: string;
  mapCoord?: {
    x: number;
    y: number;
    latLng: string;
    deviationSummary: string;
  };
}

export interface ComparisonDocSide {
  label: string;
  locator: string;
  statusTag: string;
  statusTone: 'success' | 'error' | 'warning';
  excerptTitle?: string;
  excerptSegments?: Array<{ text: string; highlight?: 'warning' | 'success' | 'error' }>;
  alertTitle?: string;
  alertMessage?: string;
  tableColumns: string[];
  tableRows: Array<{
    cells: string[];
    tone?: 'warning' | 'error' | 'default';
  }>;
  footerNote?: string;
}

export interface CrossDocComparison {
  id: string;
  projectId: string;
  observationId: string;
  title: string;
  mismatchType: 'Quantities & Counts' | 'Costs & Totals' | 'Chainage Bounds';
  severity: ObservationSeverity;
  summary: string;
  docA: ComparisonDocSide;
  docB: ComparisonDocSide;
}

export interface GisMarker {
  id: string;
  label: string;
  chainage: string;
  x: number;
  y: number;
  type: 'chainage' | 'deviation' | 'structure';
  observationId?: string;
  detail?: string;
}

export interface ElevationPoint {
  x: number;
  y: number;
  chainage: string;
  elevationM: number;
  gradientPct: number;
  flagged?: boolean;
}

export interface GisWorkspaceData {
  epsg: string;
  basemapAttribution: string;
  maxGradientPct: number;
  ircLimitPct: number;
  referencePathD: string;
  proposedPathD: string;
  rowPolygonPoints: string;
  markers: GisMarker[];
  elevationProfile: ElevationPoint[];
}

export interface PipelineStage {
  stageNumber: number;
  name: string;
  status: 'Completed' | 'Warning' | 'Running' | 'Queued' | 'Failed';
  detail: string;
  durationLabel: string;
}

export interface WorkerLogEntry {
  timestamp: string;
  level: 'INFO' | 'WARN' | 'ERROR';
  worker: string;
  message: string;
}

export interface ProcessingJob {
  id: string;
  projectId: string;
  status: 'Running' | 'Completed with Warnings' | 'Completed' | 'Failed';
  currentStage: number;
  totalStages: number;
  summaryText: string;
  stages: PipelineStage[];
  logs: WorkerLogEntry[];
  warningCallout?: {
    title: string;
    message: string;
    actionLabel: string;
  };
}

export interface AuditEvent {
  id: string;
  projectId: string;
  eventType: string;
  tone: 'primary' | 'error' | 'secondary' | 'success' | 'warning';
  timestampLabel: string;
  summary: string;
}

export interface DprProject {
  id: string;
  code: string;
  title: string;
  nhNumber: string;
  stateRegion: string;
  consultant: string;
  startChainage: string;
  endChainage: string;
  declaredLengthKm: number;
  terrainClass: string;
  laneConfig: string;
  declaredCostCr: number;
  isDemoDataset: boolean;
  createdAt: string;
  documents: DprDocument[];
  validationChecks: ValidationCheck[];
  observations: Observation[];
  comparisons: CrossDocComparison[];
  gis: GisWorkspaceData;
  latestJob: ProcessingJob | null;
  auditHistory: AuditEvent[];
}

export interface AiAnalysisResponse {
  answer: string;
  citations: Array<{
    document: string;
    locator: string;
    excerpt: string;
  }>;
  candidateFindings: Array<{
    title: string;
    severity: ObservationSeverity;
    rationale: string;
  }>;
  disclaimer: string;
}
