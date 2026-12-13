/** Shared officer-friendly display helpers so no component duplicates formatting or leaks raw IDs. */

const HEX_UPLOAD_PREFIX_RE = /(?:uploads[/\\])?[a-f0-9]{16}_/gi;
const FILENAME_UNDERSCORE_RE = /\b([A-Za-z0-9().,-]+(?:_[A-Za-z0-9().,-]+)+\.(?:pdf|xlsx|xls|pptx|kmz|kml|zip))\b/gi;

const ENUM_LABELS: Record<string, string> = {
  // Run / job / extraction statuses
  queued: 'Queued',
  processing: 'Running',
  completed: 'Completed',
  completed_with_warnings: 'Completed with Warnings',
  failed: 'Failed',
  interrupted: 'Interrupted',
  processed: 'Verified',
  uncertain: 'Review Required',
  protected: 'Locked / Protected',
  verified: 'Verified',
  unverified: 'Unverified',
  // Finding statuses & officer review states
  confirmed_document_difference: 'Confirmed Difference',
  potential_discrepancy: 'Potential Discrepancy',
  not_evaluated: 'Not Evaluated',
  needs_review: 'Needs Review',
  matched: 'Matched',
  pending: 'Pending',
  confirmed: 'Confirmed',
  dismissed: 'Declined',
  declined: 'Declined',
  needs_info: 'Needs Info',
  reviewed: 'Reviewed',
  clarification_required: 'Clarification Required',
  not_applicable: 'Not Applicable',
  // Tiers
  tier_1: 'Tier 1 Automated',
  tier_2: 'Tier 2 Visual / AI',
  tier_3: 'Tier 3 Officer Judgement',
  // Rules & completeness
  pending_verification: 'Pending Verification',
  present: 'Present',
  blank: 'Blank Section',
  missing: 'Missing',
  // Domains & categories
  alignment_gis: 'Alignment & GIS',
  cost_estimate_boq: 'Cost Estimate / BOQ',
  executive_presentation: 'Executive Presentation',
  geometric_curve_report: 'Geometric & Curve Report',
  main_dpr_report: 'Main DPR Report',
  schedules_appendices: 'Schedules & Appendices',
  drawing_visual: 'Drawing & Visual',
  standards: 'IRC / MoRTH Rules',
  completeness: 'Completeness',
  structures: 'Structures',
  pavement: 'Pavement',
  geometry: 'Geometry',
  hygiene: 'Template Hygiene',
  cost: 'Cost / BOQ',
  // Source labels & roles
  source_a: 'Source A',
  source_b: 'Source B',
  supporting_rule: 'Standard Ref',
};

const METHOD_LABELS: Record<string, string> = {
  nh753b_blank_appendix_v1: 'Blank Appendix Detection',
  nh753b_cost_reconciliation_v1: 'Cost & RECAP Reconciliation',
  nh753b_structure_count_reconciliation_v1: 'Structure Count Reconciliation',
  nh753b_pavement_traffic_reconciliation_v1: 'Pavement & Traffic Reconciliation',
  nh753b_alignment_length_reconciliation_v1: 'Alignment Length Reconciliation',
  nh753b_pptx_vs_kmz_length_v1: 'PPTX vs KMZ Length Check',
  nh753b_pptx_length_crosscheck_v1: 'PPTX Internal Length Cross-Check',
  nh753b_chainage_basis_guard_v1: 'Cross-Basis Chainage Guard',
  nh753b_kmz_alignment_v1: 'KMZ Geometry Continuity Check',
  nh753b_pdf_metadata_leak_v1: 'PDF Metadata Hygiene Check',
  nh753b_workbook_stale_name_v1: 'Workbook Stale Template Check',
  nh753b_pptx_stale_text_v1: 'PPTX Stale Project Text Check',
  cad_vlm_cropbox_large_raster_figure_v1: 'CAD / Drawing Visual Inspection',
  cad_vlm_cropbox_v1: 'CAD / Drawing Visual Inspection',
  cost_cached_error_v1: 'Cached Spreadsheet Formula Error',
};

export function humanizeFilename(name: string): string {
  const idx = name.lastIndexOf('.');
  if (idx <= 0) return name.replace(/_/g, ' ');
  const stem = name.slice(0, idx).replace(/_-_/g, ' - ').replace(/_/g, ' ').replace(/\s{2,}/g, ' ').trim();
  return `${stem}${name.slice(idx)}`;
}

export function cleanDisplayText(raw: unknown): string {
  if (raw == null) return '';
  let str = String(raw).trim();
  if (str.length >= 2 && str.startsWith('"') && str.endsWith('"')) {
    str = str.slice(1, -1);
  }
  str = str.replace(HEX_UPLOAD_PREFIX_RE, '');
  str = str.replace(FILENAME_UNDERSCORE_RE, (m) => humanizeFilename(m));
  return str;
}

export function humanizeEnum(val: unknown): string {
  if (val == null || val === '') return '—';
  const raw = String(val).trim();
  const key = raw.toLowerCase();
  if (key in ENUM_LABELS) return ENUM_LABELS[key];
  return raw.replace(/_/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase());
}

export function formatRuleMethod(method: unknown): string {
  if (method == null || method === '') return '—';
  const raw = String(method).trim();
  if (raw in METHOD_LABELS) return METHOD_LABELS[raw];
  if (raw.toLowerCase().startsWith('comparison:cmp-')) return 'Registered IRC / MoRTH Rule Check';
  return raw.replace(/_/g, ' ');
}

export function formatShortFindingRef(findingId: unknown): string {
  const s = String(findingId || '').trim();
  if (!s) return '—';
  const stripped = s.replace(/^FIND-/i, '');
  if (stripped.length <= 8) return `Ref-${stripped.toUpperCase()}`;
  return `Ref-${stripped.slice(0, 6).toUpperCase()}`;
}

export function deduplicateSourceLocation(src: {
  source_locator?: string | null;
  page_number?: number | null;
  slide_number?: number | null;
  sheet_name?: string | null;
  cell_ref?: string | null;
}): string {
  let loc = cleanDisplayText(src.source_locator || '');
  if (!loc) return '';
  if (src.page_number != null) {
    const pRe = new RegExp(`:\\s*(?:page|p\\.?)\\s*${src.page_number}\\s*(?:\\(([^)]+)\\))?\\s*$`, 'i');
    loc = loc.replace(pRe, (_m, note) => (note ? ` (${note})` : ''));
  }
  if (src.sheet_name) {
    const sc = src.cell_ref ? `${src.sheet_name}!${src.cell_ref}` : src.sheet_name;
    const scEsc = sc.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
    loc = loc.replace(new RegExp(`:\\s*${scEsc}\\s*$`, 'i'), '');
  }
  return loc;
}
