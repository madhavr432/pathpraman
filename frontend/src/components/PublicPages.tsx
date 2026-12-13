import React from 'react';
import {
  ShieldCheck,
  ArrowRight,
  BookOpen,
  ArrowLeftRight,
  Calculator,
  Layers,
  Clock,
  FileSearch,
  ScanText,
  GitCompare,
  Map as MapIcon,
  Wrench,
  Table2,
  Search,
  CheckSquare,
  FileText,
  UploadCloud,
  FileSpreadsheet,
  Network,
  Ruler,
  UserCheck,
  FileDown,
  CheckCircle2,
  Info,
  FolderPlus,
} from 'lucide-react';
import { HERO_HIGHWAY_IMAGE, AUTH_CORRIDOR_IMAGE, type AppRoute } from '../constants/assets';

interface PublicPageProps {
  onNavigate: (route: AppRoute) => void;
}

export const PublicLandingPage: React.FC<PublicPageProps> = ({ onNavigate }) => {
  return (
    <div>
      {/* Hero Section */}
      <section className="relative bg-primary text-on-primary overflow-hidden border-b border-primary-navy-soft">
        <img
          src={HERO_HIGHWAY_IMAGE}
          alt="Aerial view of a multi-lane national highway corridor and concrete interchange"
          referrerPolicy="no-referrer"
          className="absolute inset-0 w-full h-full object-cover opacity-35"
        />
        <div className="absolute inset-0 bg-primary/80" />

        {/* Subtle GIS Alignment Overlay */}
        <svg
          className="absolute right-0 top-0 h-full w-1/2 opacity-20 pointer-events-none"
          viewBox="0 0 600 400"
          fill="none"
          aria-hidden="true"
        >
          <path d="M60 360 C 180 280, 260 190, 540 60" stroke="#FFFFFF" strokeWidth="2" strokeDasharray="6 6" />
          <circle cx="180" cy="260" r="5" fill="#FFFFFF" />
          <circle cx="330" cy="170" r="5" fill="#FFFFFF" />
          <circle cx="460" cy="100" r="5" fill="#FFFFFF" />
        </svg>

        <div className="relative max-w-[1440px] mx-auto px-6 py-12 lg:py-20 grid grid-cols-1 lg:grid-cols-12 gap-6 items-center">
          <div className="lg:col-span-8 flex flex-col gap-4">
            <div className="inline-flex items-center gap-2 self-start px-3 py-1 rounded-sm bg-primary-navy-soft border border-on-primary/20">
              <ShieldCheck className="w-4 h-4 text-primary-container" aria-hidden="true" />
              <span className="text-[11px] font-semibold text-primary-container tracking-[0.3px]">
                Engineering-Grade DPR Validation Workbench
              </span>
            </div>

            <h1 className="font-display text-[26px] md:text-[36px] leading-[1.15] font-bold tracking-tight text-on-primary text-balance max-w-3xl">
              Building Better Highways Through Intelligent DPR Validation.
            </h1>

            <p className="text-[15px] leading-relaxed text-primary-container max-w-2xl">
              An AI-assisted engineering intelligence platform designed to automate document analysis, identify discrepancies, validate highway engineering data and enable evidence-driven project reviews.
            </p>

            <div className="flex flex-wrap items-center gap-3 pt-2">
              <button
                type="button"
                onClick={() => onNavigate('workbench')}
                className="inline-flex items-center gap-2 px-6 py-3 rounded-sm bg-secondary text-on-secondary hover:bg-primary-navy-soft border border-on-primary/20 text-[13px] font-semibold whitespace-nowrap cursor-pointer transition-colors"
              >
                <span>Start DPR Review</span>
                <ArrowRight className="w-4 h-4" aria-hidden="true" />
              </button>
              <button
                type="button"
                onClick={() => onNavigate('previous-reviews')}
                className="inline-flex items-center gap-2 px-5 py-3 rounded-sm bg-surface text-primary hover:bg-surface-container-low text-[13px] font-semibold whitespace-nowrap cursor-pointer transition-colors"
              >
                <span>Previous DPR Reviews</span>
              </button>
              <button
                type="button"
                onClick={() => onNavigate('rules')}
                className="inline-flex items-center gap-2 px-5 py-3 rounded-sm bg-surface text-primary hover:bg-surface-container-low text-[13px] font-semibold whitespace-nowrap cursor-pointer transition-colors"
              >
                <span>IRC &amp; MoRTH Rules</span>
              </button>
              <button
                type="button"
                onClick={() => onNavigate('how-it-works')}
                className="inline-flex items-center gap-1.5 px-3 py-3 text-[13px] font-semibold text-primary-container hover:text-on-primary underline whitespace-nowrap cursor-pointer transition-colors"
              >
                <span>How It Works</span>
              </button>
            </div>
          </div>

          {/* Corridor Telemetry Readout Card */}
          <div className="lg:col-span-4 bg-primary-navy-soft border border-on-primary/20 rounded p-4 flex flex-col gap-3">
            <div className="flex items-center justify-between border-b border-on-primary/15 pb-2">
              <span className="text-[11px] font-semibold text-primary-container uppercase tracking-[0.3px]">
                Validation Scope
              </span>
              <span className="font-mono text-[12px] text-on-primary">IRC / NHAI DPR</span>
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div className="flex flex-col gap-1">
                <span className="text-[13px] text-primary-container">Supported Inputs</span>
                <span className="text-[15px] font-semibold text-on-primary">PDF, XLSX, KML</span>
              </div>
              <div className="flex flex-col gap-1">
                <span className="text-[13px] text-primary-container">Audit Model</span>
                <span className="text-[15px] font-semibold text-on-primary">Human-in-the-Loop</span>
              </div>
              <div className="flex flex-col gap-1">
                <span className="text-[13px] text-primary-container">Traceability</span>
                <span className="text-[15px] font-semibold text-on-primary">Page & Cell Linked</span>
              </div>
              <div className="flex flex-col gap-1">
                <span className="text-[13px] text-primary-container">Export Formats</span>
                <span className="text-[15px] font-semibold text-on-primary">PDF & JSON Audit</span>
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* Problem Statement Section */}
      <section className="bg-surface border-b border-outline-variant py-8">
        <div className="max-w-[1440px] mx-auto px-6 flex flex-col gap-6">
          <div className="flex flex-col gap-1 max-w-2xl">
            <h2 className="text-[22px] font-semibold text-on-surface tracking-tight">
              Why Conventional DPR Review Breaks Down
            </h2>
            <p className="text-[14px] text-on-surface-variant">
              Highway Detailed Project Reports span thousands of pages across geotechnical, structural, BOQ, and GIS annexures, creating systemic bottlenecks for engineering reviewers.
            </p>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4 items-stretch">
            {[
              {
                icon: <BookOpen className="w-5 h-5 text-primary" />,
                title: 'Large and complex documentation',
                desc: 'Multi-volume PDFs, spreadsheets, and CAD/GIS exports make exhaustive manual coverage impractical under tight review schedules.',
              },
              {
                icon: <ArrowLeftRight className="w-5 h-5 text-primary" />,
                title: 'Manual cross-document verification',
                desc: 'Engineers must cross-check chainage, structure counts, and quantities across narrative reports and BOQ sheets by hand.',
              },
              {
                icon: <Calculator className="w-5 h-5 text-error" />,
                title: 'Engineering calculation discrepancies',
                desc: 'Arithmetic errors in earthwork volumes, pavement thickness, and gradient checks often go undetected until construction.',
              },
              {
                icon: <Layers className="w-5 h-5 text-secondary" />,
                title: 'Fragmented geospatial information',
                desc: 'KML alignments, elevation profiles, and land acquisition boundaries sit in isolated files detached from textual claims.',
              },
              {
                icon: <Clock className="w-5 h-5 text-warning" />,
                title: 'Time-consuming technical reviews',
                desc: 'Repetitive data extraction delays senior highway engineers from focusing on high-risk design and safety decisions.',
              },
              {
                icon: <FileSearch className="w-5 h-5 text-primary" />,
                title: 'Difficulty tracing original evidence',
                desc: 'Audit observations without exact page, worksheet, or chainage locators slow down consultant clarifications.',
              },
            ].map((card) => (
              <article
                key={card.title}
                className="bg-surface-container-low border border-outline-variant rounded p-4 flex flex-col gap-2 h-full"
              >
                {card.icon}
                <h3 className="text-[15px] font-semibold text-on-surface">{card.title}</h3>
                <p className="text-[13px] text-on-surface-variant">{card.desc}</p>
              </article>
            ))}
          </div>
        </div>
      </section>

      {/* Core Capabilities Section */}
      <section className="py-8 border-b border-outline-variant">
        <div className="max-w-[1440px] mx-auto px-6 flex flex-col gap-6">
          <div className="flex flex-col gap-1 max-w-2xl">
            <h2 className="text-[22px] font-semibold text-on-surface tracking-tight">
              Core Engineering & Audit Capabilities
            </h2>
            <p className="text-[14px] text-on-surface-variant">
              Built around verifiable engineering workflows where every automated finding remains pending human review until confirmed.
            </p>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4 items-stretch">
            {[
              { icon: <ScanText className="w-5 h-5 text-secondary" />, title: 'Intelligent document extraction', desc: 'Parses PDFs, XLSX BOQs, PPTX decks, and KML/KMZ packages with source page and cell locators.' },
              { icon: <GitCompare className="w-5 h-5 text-secondary" />, title: 'Cross-document consistency', desc: 'Split-view comparison flags mismatches in chainage, quantities, costs, and structure counts.' },
              { icon: <MapIcon className="w-5 h-5 text-secondary" />, title: 'GIS and alignment verification', desc: 'Inspect proposed vs. reference alignments, chainage markers, ROW boundaries, and elevation profiles.' },
              { icon: <Wrench className="w-5 h-5 text-secondary" />, title: 'Engineering calculations', desc: 'Checks road length, gradient, earthwork estimation, and IRC rule tolerances with explicit status states.' },
              { icon: <Table2 className="w-5 h-5 text-secondary" />, title: 'BOQ validation', desc: 'Unit-aware arithmetic verification across Bill of Quantities schedules and cost abstracts.' },
              { icon: <Search className="w-5 h-5 text-secondary" />, title: 'Semantic document search', desc: 'Retrieve relevant clauses and excerpts across indexed DPR volumes with direct evidence navigation.' },
              { icon: <CheckSquare className="w-5 h-5 text-secondary" />, title: 'Evidence-linked observations', desc: 'Reviewers confirm, dismiss, or request clarification with full calculation trace and rule citations.' },
              { icon: <FileText className="w-5 h-5 text-secondary" />, title: 'Automated review reports', desc: 'Generate structured PDF and JSON audit summaries documenting findings, coverage, and limitations.' },
            ].map((item) => (
              <article key={item.title} className="bg-surface border border-outline-variant rounded p-4 flex flex-col gap-2 h-full">
                {item.icon}
                <h3 className="text-[15px] font-semibold text-on-surface">{item.title}</h3>
                <p className="text-[13px] text-on-surface-variant">{item.desc}</p>
              </article>
            ))}
          </div>
        </div>
      </section>

      {/* Product Preview Section */}
      <section className="bg-surface border-b border-outline-variant py-8">
        <div className="max-w-[1440px] mx-auto px-6 flex flex-col gap-6">
          <div className="flex flex-wrap items-end justify-between gap-4">
            <div className="flex flex-col gap-1 max-w-2xl">
              <h2 className="text-[22px] font-semibold text-on-surface tracking-tight">
                Inside the PATHPRAMAN Review Workbench
              </h2>
              <p className="text-[14px] text-on-surface-variant">
                A unified four-tab workspace connecting document intake, GIS validation, observation triage, and audit reporting.
              </p>
            </div>
            <button
              type="button"
              onClick={() => onNavigate('login')}
              className="inline-flex items-center gap-1.5 text-[13px] font-semibold text-secondary hover:underline cursor-pointer"
            >
              <span>Launch Workbench</span>
              <ArrowRight className="w-4 h-4" aria-hidden="true" />
            </button>
          </div>

          <div className="bg-background border border-outline-variant rounded-md overflow-hidden">
            <div className="bg-primary text-on-primary px-4 py-2.5 flex items-center justify-between gap-4">
              <span className="text-[13px] font-semibold">
                PATHPRAMAN Workbench — NH-44 Nagpur–Adilabad (Pkg II)
              </span>
              <span className="font-mono text-[12px] text-primary-container">PRJ-NH44-2026-08</span>
            </div>
            <div className="p-4 grid grid-cols-1 lg:grid-cols-3 gap-4">
              <div className="bg-surface border border-outline-variant rounded p-3.5 flex flex-col gap-2">
                <div className="flex items-center justify-between">
                  <span className="text-[13px] font-semibold text-primary">Document Processing</span>
                  <span className="px-2 py-0.5 rounded-sm bg-success-container text-on-success-container text-[11px] font-semibold">
                    5 / 5 Indexed
                  </span>
                </div>
                <p className="text-[13px] text-on-surface-variant">
                  Vol_I_Executive_Summary.pdf, BOQ_Cost_Abstract_Pkg2.xlsx, NH44_Proposed_Alignment.kml
                </p>
              </div>
              <div className="bg-surface border border-outline-variant rounded p-3.5 flex flex-col gap-2">
                <div className="flex items-center justify-between">
                  <span className="text-[13px] font-semibold text-primary">GIS & Engineering Checks</span>
                  <span className="px-2 py-0.5 rounded-sm bg-warning-container text-on-warning-container text-[11px] font-semibold">
                    6 Rules Evaluated
                  </span>
                </div>
                <p className="text-[13px] text-on-surface-variant">
                  Road length, gradient profile, and ROW boundary checks active.
                </p>
              </div>
              <div className="bg-surface border border-outline-variant rounded p-3.5 flex flex-col gap-2">
                <div className="flex items-center justify-between">
                  <span className="text-[13px] font-semibold text-primary">Observation Review</span>
                  <span className="px-2 py-0.5 rounded-sm bg-error-container text-on-error-container text-[11px] font-semibold">
                    4 Critical Pending
                  </span>
                </div>
                <p className="text-[13px] text-on-surface-variant">
                  Evidence-linked findings awaiting highway engineer confirmation.
                </p>
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* How It Works (6-Stage Workflow) */}
      <section className="py-8 border-b border-outline-variant">
        <div className="max-w-[1440px] mx-auto px-6 flex flex-col gap-6">
          <div className="flex flex-col gap-1 max-w-2xl">
            <h2 className="text-[22px] font-semibold text-on-surface tracking-tight">How PATHPRAMAN Works</h2>
            <p className="text-[14px] text-on-surface-variant">
              A structured six-stage pipeline from raw DPR package ingestion to evidence-backed audit reporting.
            </p>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-6 gap-3 items-stretch">
            {[
              { icon: <UploadCloud className="w-5 h-5 text-secondary" />, title: '1. Upload', desc: 'Ingest PDF, XLSX, PPTX, and KML/KMZ packages.' },
              { icon: <FileSpreadsheet className="w-5 h-5 text-secondary" />, title: '2. Extract', desc: 'Parse tables, chainage, coordinates, and text locators.' },
              { icon: <Network className="w-5 h-5 text-secondary" />, title: '3. Analyze', desc: 'Cross-reference quantities, alignment, and BOQ items.' },
              { icon: <Ruler className="w-5 h-5 text-secondary" />, title: '4. Validate', desc: 'Run geometry, elevation, and arithmetic rule checks.' },
              { icon: <UserCheck className="w-5 h-5 text-secondary" />, title: '5. Review', desc: 'Engineers inspect source evidence and record decisions.' },
              { icon: <FileDown className="w-5 h-5 text-secondary" />, title: '6. Report', desc: 'Export traceable PDF and JSON review summaries.' },
            ].map((stage) => (
              <div key={stage.title} className="bg-surface border border-outline-variant rounded p-4 flex flex-col gap-2">
                {stage.icon}
                <h3 className="text-[15px] font-semibold text-on-surface">{stage.title}</h3>
                <p className="text-[13px] text-on-surface-variant">{stage.desc}</p>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* Technology & Security Section */}
      <section className="bg-surface border-b border-outline-variant py-8">
        <div className="max-w-[1440px] mx-auto px-6 grid grid-cols-1 lg:grid-cols-12 gap-6">
          <div className="lg:col-span-7 flex flex-col gap-4">
            <h2 className="text-[22px] font-semibold text-on-surface tracking-tight">
              Platform Architecture & Technology Stack
            </h2>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              {[
                { title: 'Artificial intelligence', desc: 'Semantic retrieval and candidate discrepancy extraction with mandatory human review gates.' },
                { title: 'Document intelligence', desc: 'Structured PDF, spreadsheet, and presentation parsers preserving exact page and cell references.' },
                { title: 'Geospatial intelligence', desc: 'KML/KMZ geometry parsing, chainage indexing, and interactive GIS layer inspection.' },
                { title: 'Engineering computation', desc: 'Deterministic validation rules for gradients, earthwork, and BOQ arithmetic.' },
                { title: 'Database architecture', desc: 'Persistent project, validation run, observation, and evidence-locator storage.' },
                { title: 'Security and access control', desc: 'Backend-enforced authentication, role-based permissions, and sanitized document rendering.' },
              ].map((tech) => (
                <div key={tech.title} className="p-3.5 rounded border border-outline-variant bg-surface-container-low flex flex-col gap-1">
                  <h3 className="text-[15px] font-semibold text-primary">{tech.title}</h3>
                  <p className="text-[13px] text-on-surface-variant">{tech.desc}</p>
                </div>
              ))}
            </div>
          </div>

          <div className="lg:col-span-5 bg-primary-container border border-outline-variant rounded p-6 flex flex-col justify-between gap-4">
            <div className="flex flex-col gap-3">
              <div className="flex items-center gap-2">
                <ShieldCheck className="w-5 h-5 text-primary" aria-hidden="true" />
                <h2 className="text-[18px] font-semibold text-on-primary-container">
                  Security & Transparent Validation
                </h2>
              </div>
              <p className="text-[14px] text-on-primary-container">
                PATHPRAMAN is designed as a decision-support tool for qualified highway engineers—never an autonomous approval authority.
              </p>
              <ul className="flex flex-col gap-2">
                <li className="flex items-start gap-2">
                  <CheckCircle2 className="w-4 h-4 text-success shrink-0 mt-0.5" aria-hidden="true" />
                  <span className="text-[13px] text-on-primary-container">
                    Every AI-flagged observation starts as Pending Human Review.
                  </span>
                </li>
                <li className="flex items-start gap-2">
                  <CheckCircle2 className="w-4 h-4 text-success shrink-0 mt-0.5" aria-hidden="true" />
                  <span className="text-[13px] text-on-primary-container">
                    Unavailable or incomplete checks report Insufficient Data—never Passed.
                  </span>
                </li>
                <li className="flex items-start gap-2">
                  <CheckCircle2 className="w-4 h-4 text-success shrink-0 mt-0.5" aria-hidden="true" />
                  <span className="text-[13px] text-on-primary-container">
                    Role-based access enforced at the backend API boundary.
                  </span>
                </li>
              </ul>
            </div>
            <div className="pt-3 border-t border-primary/15">
              <span className="text-[11px] font-semibold text-primary">
                Hackathon Prototype — Not an Official NHAI Service.
              </span>
            </div>
          </div>
        </div>
      </section>
    </div>
  );
};

export const AboutPage: React.FC<PublicPageProps> = () => {
  return (
    <div>
      <section className="bg-primary text-on-primary border-b border-primary-navy-soft py-8">
        <div className="max-w-[1440px] mx-auto px-6 grid grid-cols-1 lg:grid-cols-12 gap-6 items-center">
          <div className="lg:col-span-7 flex flex-col gap-3">
            <span className="font-mono text-[12px] text-primary-container">01. About PATHPRAMAN</span>
            <h1 className="font-display text-[26px] md:text-[32px] font-bold text-on-primary text-balance">
              Engineering Rigor for Highway Detailed Project Reports
            </h1>
            <p className="text-[14px] text-primary-container max-w-2xl">
              PATHPRAMAN is an AI-assisted engineering review and validation workbench developed for NHAI Innovation Hackathon 8.0 to help highway engineers audit multi-volume DPR packages with traceable source evidence.
            </p>
          </div>
          <div className="lg:col-span-5">
            <div className="rounded border border-on-primary/20 overflow-hidden bg-primary-navy-soft">
              <img
                src={AUTH_CORRIDOR_IMAGE}
                alt="Divided national highway corridor with concrete bridge overpass"
                referrerPolicy="no-referrer"
                className="w-full h-56 object-cover"
              />
            </div>
          </div>
        </div>
      </section>

      <section className="bg-surface border-b border-outline-variant py-8">
        <div className="max-w-[1440px] mx-auto px-6 grid grid-cols-1 lg:grid-cols-12 gap-6">
          <div className="lg:col-span-6 flex flex-col gap-3">
            <h2 className="text-[22px] font-semibold text-on-surface">Why DPR Validation Matters</h2>
            <p className="text-[14px] text-on-surface-variant">
              A Detailed Project Report governs alignment geometry, land acquisition, structural design, and multi-crore Bill of Quantities estimates. Uncaught discrepancies between narrative volumes, BOQ spreadsheets, and KML alignments lead to scope disputes, cost overruns, and construction delays.
            </p>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 pt-2">
              <div className="p-3.5 bg-surface-container-low border border-outline-variant rounded flex flex-col gap-1">
                <span className="text-[15px] font-semibold text-primary">Multi-Format Complexity</span>
                <p className="text-[13px] text-on-surface-variant">
                  Technical claims are scattered across PDFs, XLSX schedules, PPTX briefings, and GIS files.
                </p>
              </div>
              <div className="p-3.5 bg-surface-container-low border border-outline-variant rounded flex flex-col gap-1">
                <span className="text-[15px] font-semibold text-primary">Traceability Gap</span>
                <p className="text-[13px] text-on-surface-variant">
                  Manual reviews struggle to link every audit observation back to exact page, cell, or chainage evidence.
                </p>
              </div>
            </div>
          </div>

          <div className="lg:col-span-6 flex flex-col gap-3">
            <h2 className="text-[22px] font-semibold text-on-surface">Project Objectives & Proposed Impact</h2>
            <ul className="flex flex-col gap-2.5">
              {[
                {
                  icon: <CheckSquare className="w-5 h-5 text-secondary shrink-0" />,
                  title: 'Accelerate Preliminary Technical Screening',
                  desc: 'Automate repetitive extraction of chainages, lengths, structures, and BOQ totals so engineers focus on judgment.',
                },
                {
                  icon: <ArrowLeftRight className="w-5 h-5 text-secondary shrink-0" />,
                  title: 'Surface Cross-Document Contradictions',
                  desc: 'Compare declared figures in DPR text against calculated KML geometry and Excel cost abstracts.',
                },
                {
                  icon: <FileText className="w-5 h-5 text-secondary shrink-0" />,
                  title: 'Standardize Audit Documentation',
                  desc: 'Produce structured PDF and JSON audit trails recording confirmed discrepancies and unresolved items.',
                },
              ].map((obj) => (
                <li key={obj.title} className="p-3.5 bg-surface-container-low border border-outline-variant rounded flex items-start gap-3">
                  {obj.icon}
                  <div className="flex flex-col gap-0.5">
                    <span className="text-[15px] font-semibold text-on-surface">{obj.title}</span>
                    <span className="text-[13px] text-on-surface-variant">{obj.desc}</span>
                  </div>
                </li>
              ))}
            </ul>
          </div>
        </div>
      </section>

      <section className="py-8">
        <div className="max-w-[1440px] mx-auto px-6 grid grid-cols-1 lg:grid-cols-12 gap-6">
          <div className="lg:col-span-7 bg-surface border border-outline-variant rounded p-6 flex flex-col gap-4">
            <div className="flex items-center gap-2">
              <UserCheck className="w-5 h-5 text-primary" aria-hidden="true" />
              <h2 className="text-[18px] font-semibold text-on-surface">Human-in-the-Loop Methodology</h2>
            </div>
            <p className="text-[14px] text-on-surface-variant">
              PATHPRAMAN strictly separates candidate AI observations from confirmed engineering discrepancies. Every automated finding initializes in a{' '}
              <span className="font-semibold text-warning">Pending Human Review</span> state and requires a qualified reviewer to Confirm, Dismiss, or Request Clarification after inspecting the linked source evidence.
            </p>
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 pt-1">
              <div className="p-3.5 rounded bg-warning-container border border-warning/20">
                <span className="text-[11px] font-semibold text-on-warning-container">1. Automated Candidate</span>
                <p className="text-[13px] text-on-warning-container mt-1">Flagged by extraction or rule engine.</p>
              </div>
              <div className="p-3.5 rounded bg-primary-container border border-primary/20">
                <span className="text-[11px] font-semibold text-on-primary-container">2. Evidence Inspection</span>
                <p className="text-[13px] text-on-primary-container mt-1">Engineer checks page, cell, or map.</p>
              </div>
              <div className="p-3.5 rounded bg-success-container border border-success/20">
                <span className="text-[11px] font-semibold text-on-success-container">3. Reviewer Decision</span>
                <p className="text-[13px] text-on-success-container mt-1">Confirmed or dismissed in audit log.</p>
              </div>
            </div>
          </div>

          <div className="lg:col-span-5 bg-warning-container border border-warning/30 rounded p-6 flex flex-col justify-between gap-4">
            <div className="flex flex-col gap-2">
              <div className="flex items-center gap-2">
                <Info className="w-5 h-5 text-warning" aria-hidden="true" />
                <h2 className="text-[18px] font-semibold text-on-warning-container">Hackathon Prototype Status</h2>
              </div>
              <p className="text-[14px] text-on-warning-container">
                This platform is a functional engineering prototype built for NHAI Innovation Hackathon 8.0. Generated audit reports are decision-support summaries and do not constitute official NHAI approval or statutory engineering clearance.
              </p>
            </div>
            <div className="pt-3 border-t border-warning/20">
              <span className="text-[11px] font-semibold text-on-warning-container">
                Hackathon Prototype — Not an Official NHAI Service.
              </span>
            </div>
          </div>
        </div>
      </section>
    </div>
  );
};

export const CapabilitiesPage: React.FC<PublicPageProps> = () => {
  const modules = [
    {
      icon: <ScanText className="w-5 h-5 text-secondary" />,
      title: 'Document Extraction & Indexing',
      status: 'Implemented',
      statusCls: 'bg-success-container text-on-success-container border-success/20',
      problem: 'Key DPR parameters are buried across hundreds of PDF pages and multi-sheet workbooks.',
      approach: 'Extracts structured tables, chainage tokens, and section text with source locators.',
      input: 'PDF, XLSX, PPTX',
      output: 'Indexed clauses linked to exact page numbers and worksheet cells.',
      limitation: 'Scanned low-DPI PDFs depend on OCR quality and require manual verification.',
    },
    {
      icon: <MapIcon className="w-5 h-5 text-secondary" />,
      title: 'GIS & Alignment Verification',
      status: 'Implemented',
      statusCls: 'bg-success-container text-on-success-container border-success/20',
      problem: 'Declared corridor lengths and alignment shifts often diverge from submitted KML geometry.',
      approach: 'Computes geodesic length, chainage intervals, and deviation overlays on interactive maps.',
      input: 'KML, KMZ, GeoJSON',
      output: 'Layered alignment map, coordinate diffs, and elevation profile when Z-data exists.',
      limitation: '2D KML files without Z-coordinates mark gradient checks as Insufficient Data.',
    },
    {
      icon: <ArrowLeftRight className="w-5 h-5 text-secondary" />,
      title: 'Cross-Document Consistency',
      status: 'Implemented',
      statusCls: 'bg-success-container text-on-success-container border-success/20',
      problem: 'Structure counts, culvert chainages, and pavement widths conflict across DPR volumes.',
      approach: 'Unit-aware split comparison pairing Document A and Document B with mismatch filters.',
      input: '2+ Processed DPR Files',
      output: 'Side-by-side discrepancy cards with page/worksheet source locators.',
      limitation: 'Candidate mismatches remain Pending Human Review until confirmed by an engineer.',
    },
    {
      icon: <Calculator className="w-5 h-5 text-secondary" />,
      title: 'BOQ & Engineering Calculations',
      status: 'Experimental',
      statusCls: 'bg-warning-container text-on-warning-container border-warning/20',
      problem: 'Formula overrides and unit conversion errors distort earthwork and cost totals.',
      approach: 'Recomputes line-item totals, earthwork volumes, and gradient thresholds against tolerances.',
      input: 'XLSX BOQ, Elevation CSV/KML',
      output: 'Declared vs. calculated values, delta, tolerance, and IRC rule reference.',
      limitation: 'Password-protected or merged-cell spreadsheets trigger Parse Warnings.',
    },
  ];

  return (
    <div className="max-w-[1440px] w-full mx-auto px-6 py-8 flex flex-col gap-6">
      <section className="flex flex-wrap items-end justify-between gap-4 border-b border-outline-variant pb-4">
        <div className="flex flex-col gap-1 max-w-3xl">
          <span className="font-mono text-[12px] text-secondary">02. Engineering Capabilities</span>
          <h1 className="font-display text-[26px] md:text-[30px] font-bold text-on-surface">
            Technical Validation & Audit Modules
          </h1>
          <p className="text-[14px] text-on-surface-variant">
            Each module explicitly separates implemented capabilities from experimental or planned features, with transparent input requirements and known limitations.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <span className="px-2.5 py-1 rounded-sm bg-success-container text-on-success-container border border-success/20 text-[11px] font-semibold">
            Implemented
          </span>
          <span className="px-2.5 py-1 rounded-sm bg-warning-container text-on-warning-container border border-warning/20 text-[11px] font-semibold">
            Experimental
          </span>
          <span className="px-2.5 py-1 rounded-sm bg-surface-container text-on-surface-variant border border-outline-variant text-[11px] font-semibold">
            Planned
          </span>
        </div>
      </section>

      <section className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {modules.map((mod) => (
          <article key={mod.title} className="bg-surface border border-outline-variant rounded p-6 flex flex-col gap-4">
            <header className="flex items-start justify-between gap-4 border-b border-outline-variant pb-3">
              <div className="flex items-center gap-2">
                {mod.icon}
                <h2 className="text-[18px] font-semibold text-on-surface">{mod.title}</h2>
              </div>
              <span className={`px-2.5 py-0.5 rounded-sm border text-[11px] font-semibold shrink-0 ${mod.statusCls}`}>
                {mod.status}
              </span>
            </header>
            <dl className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <div>
                <dt className="text-[11px] font-semibold text-on-surface-variant uppercase">Engineering Problem</dt>
                <dd className="text-[13px] text-on-surface mt-1">{mod.problem}</dd>
              </div>
              <div>
                <dt className="text-[11px] font-semibold text-on-surface-variant uppercase">PATHPRAMAN Approach</dt>
                <dd className="text-[13px] text-on-surface mt-1">{mod.approach}</dd>
              </div>
              <div>
                <dt className="text-[11px] font-semibold text-on-surface-variant uppercase">Input Requirements</dt>
                <dd className="font-mono text-[12px] text-primary mt-1">{mod.input}</dd>
              </div>
              <div>
                <dt className="text-[11px] font-semibold text-on-surface-variant uppercase">Generated Output & Evidence</dt>
                <dd className="text-[13px] text-on-surface mt-1">{mod.output}</dd>
              </div>
            </dl>
            <footer className="pt-2 border-t border-outline-variant text-[13px]">
              <span className="font-semibold text-warning">Limitation: </span>
              <span className="text-on-surface-variant">{mod.limitation}</span>
            </footer>
          </article>
        ))}
      </section>
    </div>
  );
};

export const HowItWorksPage: React.FC<PublicPageProps> = ({ onNavigate }) => {
  const stages = [
    { num: 'Stage 1', icon: <FolderPlus className="w-5 h-5 text-primary" />, title: 'Create Highway Project', desc: 'Define NH corridor, package ID, chainage bounds, and assigned review team.' },
    { num: 'Stage 2', icon: <UploadCloud className="w-5 h-5 text-primary" />, title: 'Upload DPR Documents', desc: 'Ingest PDF volumes, XLSX BOQ schedules, PPTX decks, and KML/KMZ alignments.' },
    { num: 'Stage 3', icon: <ScanText className="w-5 h-5 text-primary" />, title: 'Extract Information', desc: 'Parse text, tables, coordinates, and quantities while preserving source locators.' },
    { num: 'Stage 4', icon: <Wrench className="w-5 h-5 text-primary" />, title: 'Perform Engineering Checks', desc: 'Evaluate road length, gradient, earthwork, and BOQ arithmetic against tolerances.' },
    { num: 'Stage 5', icon: <GitCompare className="w-5 h-5 text-error" />, title: 'Identify Inconsistencies', desc: 'Surface cross-document mismatches and GIS alignment deviations as candidate items.' },
    { num: 'Stage 6', icon: <FileSearch className="w-5 h-5 text-secondary" />, title: 'Investigate Source Evidence', desc: 'Jump directly to the cited PDF page, Excel cell, or KML coordinate on the map.' },
    { num: 'Stage 7', icon: <UserCheck className="w-5 h-5 text-warning" />, title: 'Record Reviewer Decisions', desc: 'Confirm discrepancies, dismiss false positives, or request consultant clarification.' },
    { num: 'Stage 8', icon: <FileDown className="w-5 h-5 text-success" />, title: 'Generate Audit Report', desc: 'Export structured PDF and JSON review reports with coverage and limitations.' },
  ];

  return (
    <div className="max-w-[1440px] w-full mx-auto px-6 py-8 flex flex-col gap-6">
      <section className="flex flex-col gap-1 max-w-3xl">
        <span className="font-mono text-[12px] text-secondary">03. End-to-End DPR Review Lifecycle</span>
        <h1 className="font-display text-[26px] md:text-[30px] font-bold text-on-surface">How PATHPRAMAN Works</h1>
        <p className="text-[14px] text-on-surface-variant">
          Follow the eight-stage operational workflow from highway project creation to verified audit report export.
        </p>
      </section>

      <section className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-4 items-stretch">
        {stages.map((st) => (
          <article key={st.num} className="bg-surface border border-outline-variant rounded p-4 flex flex-col gap-2">
            <div className="flex items-center justify-between">
              {st.icon}
              <span className="font-mono text-[12px] text-secondary">{st.num}</span>
            </div>
            <h2 className="text-[15px] font-semibold text-on-surface">{st.title}</h2>
            <p className="text-[13px] text-on-surface-variant">{st.desc}</p>
          </article>
        ))}
      </section>

      <section className="bg-primary-container border border-outline-variant rounded p-6 flex flex-wrap items-center justify-between gap-4">
        <div className="flex flex-col gap-1 max-w-2xl">
          <h2 className="text-[18px] font-semibold text-on-primary-container">Ready to inspect a DPR package?</h2>
          <p className="text-[14px] text-on-primary-container">
            Sign in with your reviewer account to open the four-tab engineering workbench.
          </p>
        </div>
        <button
          type="button"
          onClick={() => onNavigate('login')}
          className="inline-flex items-center gap-2 px-6 py-3 rounded-sm bg-primary text-on-primary hover:bg-primary-navy-soft text-[13px] font-semibold cursor-pointer transition-colors"
        >
          <span>Sign In to Workbench</span>
          <ArrowRight className="w-4 h-4" aria-hidden="true" />
        </button>
      </section>
    </div>
  );
};

export const TechnologyPage: React.FC<PublicPageProps> = () => {
  const subsystems = [
    { title: 'Document extraction engine', desc: 'Parses multi-volume PDFs, XLSX BOQs, and PPTX decks into structured sections and cell coordinates.' },
    { title: 'OCR pipeline', desc: 'Extracts text from scanned engineering annexures while flagging low-confidence pages for review.' },
    { title: 'Semantic retrieval', desc: 'Indexes extracted DPR chunks to surface relevant clauses with page numbers and confidence scores.' },
    { title: 'GIS processing', desc: 'Parses KML/KMZ alignments, chainage markers, ROW boundaries, and terrain elevation profiles.' },
    { title: 'Engineering validation engine', desc: 'Evaluates length, gradient, earthwork, and BOQ arithmetic against configurable IRC tolerances.' },
    { title: 'Processing pipeline', desc: 'Asynchronous background jobs with real-time status polling and explicit warning/failure reporting.' },
    { title: 'Database & evidence storage', desc: 'Persists project metadata, validation runs, observations, and exact document source locators.' },
    { title: 'Authentication & access control', desc: 'Backend-enforced session authentication with reviewer and administrator role boundaries.' },
    { title: 'Report generation', desc: 'Compiles reviewed observations, calculations, and limitations into downloadable PDF and JSON exports.' },
  ];

  return (
    <div className="max-w-[1440px] w-full mx-auto px-6 py-8 flex flex-col gap-6">
      <section className="flex flex-col gap-1 max-w-3xl">
        <span className="font-mono text-[12px] text-secondary">04. System Architecture</span>
        <h1 className="font-display text-[26px] md:text-[30px] font-bold text-on-surface">
          Technology & Engineering Architecture
        </h1>
        <p className="text-[14px] text-on-surface-variant">
          Built on a React + TypeScript workbench connected to a backend validation service with background job orchestration, Gemini semantic analysis, and evidence persistence.
        </p>
      </section>

      <section className="bg-surface border border-outline-variant rounded p-6 flex flex-col gap-4">
        <h2 className="text-[18px] font-semibold text-on-surface">End-to-End Processing & Validation Architecture</h2>
        <div className="grid grid-cols-1 lg:grid-cols-4 gap-3 items-stretch">
          <div className="p-4 rounded bg-primary-container border border-primary/20 flex flex-col gap-1">
            <span className="text-[11px] font-semibold text-primary uppercase">1. Frontend Workbench</span>
            <span className="text-[15px] font-semibold text-on-primary-container">React + TypeScript</span>
            <p className="text-[13px] text-on-primary-container">Tailwind CSS, interactive GIS vector canvas, synchronized elevation profile.</p>
          </div>
          <div className="p-4 rounded bg-surface-container-low border border-outline-variant flex flex-col gap-1">
            <span className="text-[11px] font-semibold text-secondary uppercase">2. API & Auth Gateway</span>
            <span className="text-[15px] font-semibold text-on-surface">Express REST API</span>
            <p className="text-[13px] text-on-surface-variant">Role-based access control, upload validation, job polling endpoints.</p>
          </div>
          <div className="p-4 rounded bg-surface-container-low border border-outline-variant flex flex-col gap-1">
            <span className="text-[11px] font-semibold text-secondary uppercase">3. Extraction & Validation</span>
            <span className="text-[15px] font-semibold text-on-surface">Document & GIS Workers</span>
            <p className="text-[13px] text-on-surface-variant">PDF/XLSX parser, KML geometry & Gemini semantic retrieval.</p>
          </div>
          <div className="p-4 rounded bg-surface-container-low border border-outline-variant flex flex-col gap-1">
            <span className="text-[11px] font-semibold text-secondary uppercase">4. Evidence & Reports</span>
            <span className="text-[15px] font-semibold text-on-surface">Persistent Store & Export</span>
            <p className="text-[13px] text-on-surface-variant">Source locators, reviewer decisions, PDF and JSON audit export.</p>
          </div>
        </div>
      </section>

      <section className="grid grid-cols-1 md:grid-cols-3 gap-4">
        {subsystems.map((sub) => (
          <article key={sub.title} className="bg-surface border border-outline-variant rounded p-4 flex flex-col gap-1">
            <h3 className="text-[15px] font-semibold text-primary">{sub.title}</h3>
            <p className="text-[13px] text-on-surface-variant">{sub.desc}</p>
          </article>
        ))}
      </section>
    </div>
  );
};
