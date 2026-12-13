import React, { useEffect, useMemo, useState } from 'react';
import { BookOpen, ExternalLink, FileText, Globe, Loader2, Search } from 'lucide-react';
import type { Api, RulebookResponse, Row, StandardDoc } from '../api';
import { humanizeEnum } from '../utils/formatters';

interface StandardsLibraryViewProps {
  api: Api;
  initialBodyFilter?: 'ALL' | 'IRC' | 'MoRTH' | 'NHAI';
  initialSearch?: string;
}

export const StandardsLibraryView: React.FC<StandardsLibraryViewProps> = ({
  api,
  initialBodyFilter = 'ALL',
  initialSearch = '',
}) => {
  const [bodyFilter, setBodyFilter] = useState<'ALL' | 'IRC' | 'MoRTH' | 'NHAI'>(initialBodyFilter);
  const [query, setQuery] = useState(initialSearch);
  const [docs, setDocs] = useState<StandardDoc[]>([]);
  const [rulebook, setRulebook] = useState<RulebookResponse | null>(null);
  const [kbEntries, setKbEntries] = useState<Array<Row & Record<string, unknown>>>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [openingId, setOpeningId] = useState<string>('');

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    Promise.all([
      api.standardsDocuments().catch(() => ({ documents: [] as StandardDoc[], total: 0 })),
      api.rulebook().catch(() => null),
      api.standardsKb({ top_k: 20 }).catch(() => ({ entries: [] })),
    ])
      .then(([docRes, rb, kb]) => {
        if (cancelled) return;
        setDocs(docRes.documents || []);
        setRulebook(rb);
        setKbEntries(kb.entries || []);
      })
      .catch((e) => {
        if (!cancelled) setError(e instanceof Error ? e.message : 'Unable to load standards library');
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [api]);

  const curatedRules = useMemo(() => {
    if (!rulebook) return [] as Array<Row & Record<string, unknown>>;
    if (Array.isArray(rulebook.curated_rules)) return rulebook.curated_rules as Array<Row & Record<string, unknown>>;
    const exec = (rulebook.curated_rules.executable || []) as Array<Row & Record<string, unknown>>;
    const pend = (rulebook.curated_rules.pending_verification || []) as Array<Row & Record<string, unknown>>;
    return [...exec, ...pend];
  }, [rulebook]);

  function findMatchingDoc(textHint: string, preferredBody?: string): StandardDoc | undefined {
    const q = textHint.toLowerCase();
    const candidates = preferredBody ? docs.filter((d) => d.body.toLowerCase() === preferredBody.toLowerCase()) : docs;
    const pool = candidates.length ? candidates : docs;
    const patterns = ['sp:84', 'sp:73', 'sp:87', 'sp:23', 'sp:13', 'sp:42', 'sp:88', 'sp:90', 'sp:102', 'irc:37', 'irc:58', 'irc:6', 'irc:35', 'irc:67', 'morth', 'data book'];
    for (const pat of patterns) {
      if (q.includes(pat) || q.includes(pat.replace(':', ' '))) {
        const hit = pool.find((d) => d.standard_title.toLowerCase().includes(pat));
        if (hit) return hit;
      }
    }
    return pool[0];
  }

  async function handleOpenPdf(doc: StandardDoc) {
    if (!doc.pdf_url) return;
    setOpeningId(doc.doc_id);
    setError('');
    try {
      await api.openPdfInNewTab(doc.pdf_url);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Unable to open PDF');
    } finally {
      setOpeningId('');
    }
  }

  const qLower = query.trim().toLowerCase();

  const filteredDocs = useMemo(
    () =>
      docs.filter((d) => {
        if (bodyFilter !== 'ALL' && d.body !== bodyFilter) return false;
        if (!qLower) return true;
        return `${d.standard_title} ${d.body} ${d.edition}`.toLowerCase().includes(qLower);
      }),
    [docs, bodyFilter, qLower]
  );

  const filteredKb = useMemo(
    () =>
      kbEntries.filter((e) => {
        const b = String(e.body || '');
        if (bodyFilter !== 'ALL' && b !== bodyFilter) return false;
        if (!qLower) return true;
        return `${e.standard_id} ${e.standard_title} ${e.clause_ref} ${e.topic} ${e.summary_en}`
          .toLowerCase()
          .includes(qLower);
      }),
    [kbEntries, bodyFilter, qLower]
  );

  const filteredCurated = useMemo(
    () =>
      curatedRules.filter((r) => {
        const clause = String(r.clause_ref || r.standard_title || '');
        const isMorth = clause.toLowerCase().includes('morth');
        const isIrc = clause.toLowerCase().includes('irc');
        if (bodyFilter === 'IRC' && !isIrc) return false;
        if (bodyFilter === 'MoRTH' && !isMorth) return false;
        if (!qLower) return true;
        return JSON.stringify(r).toLowerCase().includes(qLower);
      }),
    [curatedRules, bodyFilter, qLower]
  );

  return (
    <section className="space-y-5">
      <div className="bg-surface border border-outline-variant rounded p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-[18px] font-semibold text-primary flex items-center gap-2">
              <BookOpen className="w-5 h-5 text-secondary" aria-hidden="true" />
              <span>IRC &amp; MoRTH Rules Library (Local Offline Manuals + Clauses)</span>
            </h2>
            <p className="text-[13px] text-on-surface-variant mt-1">
              Filter by IRC or MoRTH and click any standard manual or clause to open the indexed PDF in a new tab or view the official portal.
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-3">
          <div className="flex flex-wrap gap-2">
            {(['ALL', 'IRC', 'MoRTH', 'NHAI'] as const).map((b) => (
              <button
                key={b}
                type="button"
                onClick={() => setBodyFilter(b)}
                className={`px-3 py-1.5 rounded-sm text-[12px] font-semibold border cursor-pointer ${
                  bodyFilter === b
                    ? 'bg-primary text-on-primary border-primary'
                    : 'bg-white text-primary border-outline-variant'
                }`}
              >
                {b === 'ALL' ? 'All Rules' : `${b} Rules`}
              </button>
            ))}
          </div>

          <div className="relative flex-1 min-w-[220px]">
            <Search className="w-4 h-4 text-on-surface-variant absolute left-3 top-2.5" aria-hidden="true" />
            <input
              type="text"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Search IRC:SP:84, MoRTH 500, curve radius, shoulder, bridge..."
              className="w-full border border-outline-variant rounded-sm pl-9 pr-3 py-2 text-[13px] bg-white"
            />
          </div>
        </div>

        {error && (
          <div className="text-[12px] text-error bg-error-container/40 border border-error/30 rounded p-2.5">
            {error}
          </div>
        )}

        {loading ? (
          <div className="flex items-center gap-2 text-[13px] text-on-surface-variant p-4">
            <Loader2 className="w-4 h-4 animate-spin text-secondary" aria-hidden="true" />
            <span>Loading IRC &amp; MoRTH standards library...</span>
          </div>
        ) : (
          <div className="space-y-6">
            {/* Local Indexed PDF Manuals */}
            <div className="space-y-2.5">
              <h3 className="text-[14px] font-semibold text-primary">
                Official Standards Manuals &amp; Codebooks ({filteredDocs.length})
              </h3>
              {filteredDocs.length === 0 ? (
                <p className="text-[12px] text-on-surface-variant">No manuals match this filter.</p>
              ) : (
                <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3">
                  {filteredDocs.map((doc) => (
                    <div
                      key={doc.doc_id}
                      className="border border-outline-variant rounded p-3.5 bg-background flex flex-col justify-between gap-3"
                    >
                      <div className="space-y-1">
                        <div className="flex items-center justify-between gap-2">
                          <span className="px-2 py-0.5 rounded-sm text-[11px] font-bold bg-secondary-container text-on-secondary-container">
                            {doc.body}
                          </span>
                          <span className="text-[11px] text-on-surface-variant">
                            Ed. {doc.edition} &middot; {doc.page_count} pages
                          </span>
                        </div>
                        <div className="text-[13px] font-semibold text-primary leading-snug">
                          {doc.standard_title}
                        </div>
                      </div>
                      <div className="flex flex-wrap gap-2 pt-1">
                        {doc.pdf_available && doc.pdf_url ? (
                          <button
                            type="button"
                            disabled={openingId === doc.doc_id}
                            onClick={() => void handleOpenPdf(doc)}
                            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-sm bg-primary text-on-primary text-[12px] font-semibold cursor-pointer disabled:opacity-50"
                          >
                            <FileText className="w-3.5 h-3.5" aria-hidden="true" />
                            <span>{openingId === doc.doc_id ? 'Opening...' : 'Open PDF'}</span>
                          </button>
                        ) : (
                          <span className="text-[11px] text-on-surface-variant">Indexed summary</span>
                        )}
                        <a
                          href={doc.official_url}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-sm border border-outline-variant bg-white text-primary text-[12px] font-medium hover:bg-surface-container-low"
                        >
                          <Globe className="w-3.5 h-3.5" aria-hidden="true" />
                          <span>Portal</span>
                          <ExternalLink className="w-3 h-3" aria-hidden="true" />
                        </a>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>

            {/* Automated & Curated IRC/MoRTH Clauses */}
            <div className="space-y-2.5 border-t border-outline-variant pt-4">
              <h3 className="text-[14px] font-semibold text-primary">
                Key IRC / MoRTH Provisions &amp; Platform Rules ({filteredKb.length + filteredCurated.length})
              </h3>
              <div className="space-y-2">
                {filteredCurated.map((r, idx) => {
                  const clause = String(r.clause_ref || r.standard_title || 'Standard Rule');
                  const matched = findMatchingDoc(clause);
                  return (
                    <div key={`cur-${idx}`} className="border border-outline-variant rounded p-3 bg-white flex flex-wrap items-center justify-between gap-3">
                      <div className="space-y-0.5 max-w-3xl">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="px-2 py-0.5 rounded-sm bg-surface-container-low border border-outline-variant text-[11px] font-semibold">
                            {clause}
                          </span>
                          <span className="text-[11px] text-secondary font-medium">
                            {humanizeEnum(r.verification_status || r.status || 'curated')}
                          </span>
                        </div>
                        <div className="text-[13px] font-semibold text-primary">
                          {String(r.title || r.requirement_id)}
                        </div>
                      </div>
                      {matched?.pdf_available && matched.pdf_url && (
                        <button
                          type="button"
                          onClick={() => void handleOpenPdf(matched)}
                          className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-sm border border-outline-variant bg-surface-container-low text-primary text-[12px] font-semibold cursor-pointer"
                        >
                          <FileText className="w-3.5 h-3.5" aria-hidden="true" />
                          <span>Open {matched.standard_title.split(' ')[0]} PDF</span>
                        </button>
                      )}
                    </div>
                  );
                })}

                {filteredKb.map((entry) => {
                  const matched = findMatchingDoc(
                    `${entry.standard_id} ${entry.clause_ref}`,
                    String(entry.body || '')
                  );
                  return (
                    <div
                      key={String(entry.entry_id)}
                      className="border border-outline-variant rounded p-3 bg-white flex flex-wrap items-start justify-between gap-3"
                    >
                      <div className="space-y-1 max-w-3xl">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="px-2 py-0.5 rounded-sm bg-secondary-container text-on-secondary-container text-[11px] font-bold">
                            {String(entry.body)}
                          </span>
                          <span className="text-[12px] font-semibold text-secondary">
                            {String(entry.clause_ref)}
                          </span>
                          <span className="text-[11px] text-on-surface-variant">
                            {String(entry.domain)}
                          </span>
                        </div>
                        <div className="text-[13px] font-semibold text-primary">{String(entry.topic)}</div>
                        <p className="text-[12px] text-on-surface-variant">{String(entry.summary_en)}</p>
                      </div>
                      <div className="flex flex-wrap gap-2 shrink-0">
                        {matched?.pdf_available && matched.pdf_url ? (
                          <button
                            type="button"
                            onClick={() => void handleOpenPdf(matched)}
                            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-sm bg-primary text-on-primary text-[12px] font-semibold cursor-pointer"
                          >
                            <FileText className="w-3.5 h-3.5" aria-hidden="true" />
                            <span>Open Manual PDF</span>
                          </button>
                        ) : (
                          <a
                            href={entry.body === 'MoRTH' ? 'https://morth.nic.in/' : 'https://irc.gov.in/'}
                            target="_blank"
                            rel="noopener noreferrer"
                            className="inline-flex items-center gap-1 px-3 py-1.5 rounded-sm border border-outline-variant text-primary text-[12px] font-semibold"
                          >
                            <ExternalLink className="w-3.5 h-3.5" aria-hidden="true" />
                            <span>Official Portal</span>
                          </a>
                        )}
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>
          </div>
        )}
      </div>
    </section>
  );
};
