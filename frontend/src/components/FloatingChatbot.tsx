import React, { useEffect, useState } from 'react';
import {
  BookOpen,
  Bot,
  ExternalLink,
  FileText,
  History,
  Loader2,
  Maximize2,
  MessageSquare,
  Minimize2,
  Plus,
  Send,
  ShieldAlert,
  Sparkles,
  X,
} from 'lucide-react';
import type { Api, ChatAskResponse, ChatCitation, ChatSessionSummary, StandardDoc } from '../api';
import { cleanDisplayText, formatShortFindingRef, humanizeEnum } from '../utils/formatters';

interface FloatingChatbotProps {
  api: Api;
  runId: string | null;
  projectName?: string | null;
  isAuthenticated?: boolean;
  onJumpToFinding?: (findingId: string) => void;
}

interface ChatTurn {
  id: string;
  role: 'user' | 'assistant';
  content: string;
  citations?: ChatCitation[];
  mode?: string;
  model?: string;
  warnings?: string[];
}

const INLINE_TOKEN_RE = /(\*\*[^*]+\*\*|`[^`]+`|\[?FIND-[A-Za-z0-9]{8,64}\]?)/g;

function renderInlineFormatted(
  text: string,
  onJumpToFinding?: (findingId: string) => void
): React.ReactNode[] {
  const parts = text.split(INLINE_TOKEN_RE);
  return parts.map((part, idx) => {
    if (!part) return null;
    if (part.startsWith('**') && part.endsWith('**') && part.length > 4) {
      return (
        <strong key={idx} className="font-semibold text-primary">
          {renderInlineFormatted(part.slice(2, -2), onJumpToFinding)}
        </strong>
      );
    }
    if (part.startsWith('`') && part.endsWith('`') && part.length > 2) {
      return (
        <code key={idx} className="px-1 py-0.5 rounded bg-surface-container-low font-mono text-[11px] text-primary">
          {part.slice(1, -1)}
        </code>
      );
    }
    const fidMatch = part.match(/^\[?(FIND-[A-Za-z0-9]{8,64})\]?$/i);
    if (fidMatch) {
      const fullId = fidMatch[1];
      const shortLbl = formatShortFindingRef(fullId);
      if (onJumpToFinding) {
        return (
          <button
            key={idx}
            type="button"
            title={`Jump to ${fullId}`}
            onClick={() => onJumpToFinding(fullId)}
            className="inline-flex items-center px-1.5 py-0.5 mx-0.5 rounded bg-warning-container/60 border border-warning/30 text-[10.5px] font-semibold text-primary hover:underline cursor-pointer"
          >
            {shortLbl}
          </button>
        );
      }
      return (
        <span
          key={idx}
          title={fullId}
          className="inline-flex items-center px-1.5 py-0.5 mx-0.5 rounded bg-warning-container/60 border border-warning/30 text-[10.5px] font-semibold text-primary"
        >
          {shortLbl}
        </span>
      );
    }
    return <React.Fragment key={idx}>{cleanDisplayText(part)}</React.Fragment>;
  });
}

const ChatMessageContent: React.FC<{
  content: string;
  onJumpToFinding?: (findingId: string) => void;
}> = ({ content, onJumpToFinding }) => {
  const lines = content.split(/\r?\n/);
  return (
    <div className="space-y-1.5 text-[12.5px] leading-relaxed text-primary">
      {lines.map((rawLine, idx) => {
        const line = rawLine.trimEnd();
        if (!line.trim()) return <div key={idx} className="h-1" />;

        const headMatch = line.match(/^#{1,4}\s+(.+)$/);
        if (headMatch) {
          return (
            <div key={idx} className="font-semibold text-[13px] text-primary pt-1 border-b border-outline-variant/60 pb-0.5">
              {renderInlineFormatted(headMatch[1], onJumpToFinding)}
            </div>
          );
        }

        const bulletMatch = line.match(/^\s*[-*•]\s+(.+)$/);
        if (bulletMatch) {
          return (
            <div key={idx} className="flex items-start gap-2 pl-1">
              <span className="text-secondary font-bold mt-0.5">&bull;</span>
              <span className="flex-1">{renderInlineFormatted(bulletMatch[1], onJumpToFinding)}</span>
            </div>
          );
        }

        const numMatch = line.match(/^\s*(\d+\.)\s+(.+)$/);
        if (numMatch) {
          return (
            <div key={idx} className="flex items-start gap-1.5 pl-1">
              <span className="font-semibold text-secondary shrink-0">{numMatch[1]}</span>
              <span className="flex-1">{renderInlineFormatted(numMatch[2], onJumpToFinding)}</span>
            </div>
          );
        }

        return <p key={idx}>{renderInlineFormatted(line, onJumpToFinding)}</p>;
      })}
    </div>
  );
};

export const FloatingChatbot: React.FC<FloatingChatbotProps> = ({
  api,
  runId,
  projectName,
  isAuthenticated = true,
  onJumpToFinding,
}) => {
  const [open, setOpen] = useState(false);
  const [expanded, setExpanded] = useState(false);
  const [language, setLanguage] = useState<'en' | 'hi'>('en');
  const [input, setInput] = useState('');
  const [sending, setSending] = useState(false);
  const [error, setError] = useState('');
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [sessions, setSessions] = useState<ChatSessionSummary[]>([]);
  const [showSessions, setShowSessions] = useState(false);
  const [messages, setMessages] = useState<ChatTurn[]>([]);
  const [followups, setFollowups] = useState<string[]>([]);
  const [docs, setDocs] = useState<StandardDoc[]>([]);

  useEffect(() => {
    setSessionId(null);
    setMessages([]);
    setFollowups([]);
    setError('');
  }, [runId]);

  useEffect(() => {
    if (!open) return;
    api
      .standardsDocuments()
      .then((res) => setDocs(res.documents || []))
      .catch(() => {});
    api
      .chatSessions(runId || undefined, runId ? 'review' : 'home')
      .then((list) => setSessions(list || []))
      .catch(() => {});
  }, [api, open, runId]);

  const starterPrompts = runId
    ? [
        'Summarize critical & major issues in this DPR',
        'What are the files uploaded in this DPR review?',
        'Why are chainage comparisons blocked by Appendix A-IV?',
        'What are the IRC:SP:84-2019 curve & shoulder limits?',
      ]
    : [
        'What are IRC:SP:84-2019 curve radii & paved shoulder widths?',
        'Explain MoRTH Section 500 DBM/BC and Non-SOR rules',
        isAuthenticated
          ? 'Show my saved DPR reviews'
          : 'Explain HAM vs EPC Schedule A-D and Appendix A-IV mapping',
      ];

  async function sendQuestion(question: string) {
    const q = question.trim();
    if (!q || sending) return;
    setSending(true);
    setError('');
    const tempUserId = `u-${Date.now()}`;
    setMessages((prev) => [...prev, { id: tempUserId, role: 'user', content: q }]);
    setInput('');
    try {
      const resp: ChatAskResponse = await api.chatAsk({
        message: q,
        run_id: runId,
        session_id: sessionId,
        language,
      });
      setSessionId(resp.session_id);
      setFollowups(resp.suggested_followups || []);
      setMessages((prev) => [
        ...prev,
        {
          id: resp.message_id,
          role: 'assistant',
          content: resp.answer,
          citations: resp.citations,
          mode: resp.mode,
          model: resp.model,
          warnings: resp.grounding_warnings,
        },
      ]);
      api
        .chatSessions(runId || undefined, runId ? 'review' : 'home')
        .then((list) => setSessions(list || []))
        .catch(() => {});
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Assistant request failed. Please sign in or verify backend.');
    } finally {
      setSending(false);
    }
  }

  async function loadSession(sid: string) {
    setError('');
    try {
      const data = await api.chatSessionMessages(sid);
      setSessionId(sid);
      setShowSessions(false);
      setMessages(
        (data.messages || []).map((m) => ({
          id: m.message_id,
          role: m.role,
          content: m.content,
          citations: m.citations,
        }))
      );
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Unable to load chat history');
    }
  }

  async function openCitationPdf(cit: ChatCitation) {
    const docId = cit.doc_id;
    let targetDoc = docId ? docs.find((d) => d.doc_id === docId) : undefined;
    if (!targetDoc) {
      const hint = `${cit.id || ''} ${cit.clause_ref || ''} ${cit.title || ''}`.toLowerCase();
      targetDoc = docs.find((d) =>
        hint.includes('sp:84') || hint.includes('sp84')
          ? d.standard_title.includes('SP:84')
          : hint.includes('37')
            ? d.standard_title.includes('IRC:37')
            : hint.includes('morth')
              ? d.body === 'MoRTH'
              : false
      );
    }
    if (targetDoc?.pdf_url) {
      await api.openPdfInNewTab(targetDoc.pdf_url);
    }
  }

  const panelSizeCls = expanded
    ? 'w-[min(640px,92vw)] h-[min(700px,84vh)]'
    : 'w-[430px] max-w-[calc(100vw-2rem)] h-[580px] max-h-[calc(100vh-6rem)]';

  return (
    <div className="fixed bottom-5 right-5 z-50 flex flex-col items-end gap-2">
      {open && (
        <div
          role="dialog"
          aria-label="Local AI DPR & Standards Assistant"
          className={`${panelSizeCls} bg-white border border-outline-variant rounded-lg shadow-2xl flex flex-col overflow-hidden transition-all`}
        >
          {/* Header */}
          <div className="bg-primary text-on-primary px-4 py-3 flex items-center justify-between gap-2">
            <div className="min-w-0">
              <div className="flex items-center gap-2 font-semibold text-[14px]">
                <Bot className="w-4 h-4 shrink-0" aria-hidden="true" />
                <span className="truncate">
                  {runId ? `DPR AI Assistant — ${projectName || 'Active Review'}` : 'IRC & MoRTH AI Assistant'}
                </span>
              </div>
              <div className="text-[11px] opacity-85 truncate">
                {runId
                  ? 'Scoped to active DPR files, findings & IRC/MoRTH codes'
                  : 'Home mode — IRC, MoRTH & saved reviews'}
              </div>
            </div>

            <div className="flex items-center gap-1 shrink-0">
              <button
                type="button"
                onClick={() => setLanguage((l) => (l === 'en' ? 'hi' : 'en'))}
                className="px-2 py-1 rounded text-[11px] font-semibold bg-white/15 hover:bg-white/25 cursor-pointer"
                title="Switch response language"
              >
                {language === 'en' ? 'EN' : 'हिंदी'}
              </button>
              <button
                type="button"
                onClick={() => setExpanded((v) => !v)}
                className="p-1.5 rounded hover:bg-white/20 cursor-pointer"
                title={expanded ? 'Compact view' : 'Expand assistant panel'}
                aria-label={expanded ? 'Compact view' : 'Expand assistant panel'}
              >
                {expanded ? (
                  <Minimize2 className="w-4 h-4" aria-hidden="true" />
                ) : (
                  <Maximize2 className="w-4 h-4" aria-hidden="true" />
                )}
              </button>
              <button
                type="button"
                onClick={() => setShowSessions((s) => !s)}
                className="p-1.5 rounded hover:bg-white/20 cursor-pointer"
                title="Chat history"
              >
                <History className="w-4 h-4" aria-hidden="true" />
              </button>
              <button
                type="button"
                onClick={() => {
                  setSessionId(null);
                  setMessages([]);
                  setFollowups([]);
                  setShowSessions(false);
                }}
                className="p-1.5 rounded hover:bg-white/20 cursor-pointer"
                title="New chat"
              >
                <Plus className="w-4 h-4" aria-hidden="true" />
              </button>
              <button
                type="button"
                onClick={() => setOpen(false)}
                className="p-1.5 rounded hover:bg-white/20 cursor-pointer"
                aria-label="Close AI Assistant"
              >
                <X className="w-4 h-4" aria-hidden="true" />
              </button>
            </div>
          </div>

          {showSessions ? (
            <div className="flex-1 overflow-y-auto p-3 space-y-2 bg-background">
              <div className="text-[12px] font-semibold text-primary">Recent Chats ({sessions.length})</div>
              {sessions.length === 0 ? (
                <p className="text-[12px] text-on-surface-variant">No saved chat sessions for this scope yet.</p>
              ) : (
                sessions.map((s) => (
                  <button
                    key={s.session_id}
                    type="button"
                    onClick={() => void loadSession(s.session_id)}
                    className="w-full text-left border border-outline-variant rounded p-2.5 bg-white hover:bg-surface-container-low text-[12px] cursor-pointer"
                  >
                    <div className="font-semibold text-primary truncate">{s.title}</div>
                    <div className="text-[11px] text-on-surface-variant">
                      {s.scope_type === 'review' ? 'DPR Review Scope' : 'Standards Home Scope'} &middot;{' '}
                      {s.language.toUpperCase()}
                    </div>
                  </button>
                ))
              )}
            </div>
          ) : (
            <div className="flex-1 overflow-y-auto p-3 space-y-3 bg-background">
              {messages.length === 0 && (
                <div className="space-y-2.5 text-[12px]">
                  <div className="bg-white border border-outline-variant rounded p-3 text-on-surface-variant">
                    {runId
                      ? 'Ask me about uploaded files, critical/major discrepancies, Appendix A-IV chainage blocks, Excel errors, or IRC & MoRTH provisions for this DPR.'
                      : 'Ask me about IRC:SP:84, IRC:37, MoRTH 5th Revision specifications, HAM vs EPC schedules, or your saved DPR reviews.'}
                  </div>
                  <div className="space-y-1.5">
                    <div className="font-semibold text-primary text-[11px] uppercase">Quick Questions</div>
                    {starterPrompts.map((p) => (
                      <button
                        key={p}
                        type="button"
                        onClick={() => void sendQuestion(p)}
                        className="block w-full text-left px-3 py-2 rounded border border-outline-variant bg-white hover:bg-surface-container-low text-primary text-[12px] cursor-pointer"
                      >
                        {p}
                      </button>
                    ))}
                  </div>
                </div>
              )}

              {messages.map((m) => (
                <div
                  key={m.id}
                  className={`flex flex-col ${m.role === 'user' ? 'items-end' : 'items-start'}`}
                >
                  {m.role === 'user' ? (
                    <div className="max-w-[90%] rounded-lg px-3.5 py-2 text-[12.5px] leading-relaxed bg-primary text-on-primary shadow-sm">
                      {m.content}
                    </div>
                  ) : (
                    <div className="max-w-[96%] rounded-lg border border-outline-variant bg-white shadow-sm overflow-hidden">
                      <div className="px-3 py-1.5 bg-surface-container-low border-b border-outline-variant flex flex-wrap items-center justify-between gap-2 text-[10.5px] text-on-surface-variant">
                        <span className="inline-flex items-center gap-1 font-semibold text-primary">
                          <Sparkles className="w-3 h-3 text-secondary" aria-hidden="true" />
                          <span>
                            {m.mode === 'retrieval_only_fallback'
                              ? 'Instant Grounded Retrieval Summary'
                              : `Local AI Assistant${m.model ? ` (${m.model})` : ''}`}
                          </span>
                        </span>
                        <span className="inline-flex items-center gap-1 text-[10px]">
                          <ShieldAlert className="w-3 h-3 text-warning" aria-hidden="true" />
                          <span>Officer Review Required</span>
                        </span>
                      </div>
                      <div className="p-3">
                        <ChatMessageContent content={m.content} onJumpToFinding={onJumpToFinding} />
                      </div>
                    </div>
                  )}

                  {m.citations && m.citations.length > 0 && (
                    <div className="mt-1.5 flex flex-wrap gap-1.5 max-w-[96%]">
                      {m.citations.slice(0, 6).map((c, idx) => {
                        if (c.finding_id) {
                          const shortRef = formatShortFindingRef(c.finding_id);
                          const sev = humanizeEnum(c.severity || 'finding');
                          const dom = humanizeEnum(c.domain || '');
                          return (
                            <button
                              key={idx}
                              type="button"
                              title={`${c.finding_id}${c.title ? ` — ${cleanDisplayText(c.title)}` : ''}`}
                              onClick={() => onJumpToFinding?.(c.finding_id!)}
                              className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-warning-container/60 border border-warning/30 text-[10.5px] font-medium text-primary hover:underline cursor-pointer"
                            >
                              <span className="font-semibold">{shortRef}</span>
                              <span>&middot;</span>
                              <span>{sev}</span>
                              {dom && dom !== '—' && (
                                <>
                                  <span>&middot;</span>
                                  <span>{dom}</span>
                                </>
                              )}
                            </button>
                          );
                        }
                        if (c.source_type === 'dpr_document' && c.file) {
                          return (
                            <span
                              key={idx}
                              className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-surface-container-low border border-outline-variant text-[10.5px] text-primary"
                            >
                              <FileText className="w-3 h-3 text-secondary" aria-hidden="true" />
                              <span>
                                {cleanDisplayText(c.file)}
                                {c.page != null ? ` p.${c.page}` : ''}
                              </span>
                            </span>
                          );
                        }
                        return (
                          <button
                            key={idx}
                            type="button"
                            onClick={() => void openCitationPdf(c)}
                            title={c.title || c.clause_ref}
                            className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-secondary-container/60 border border-secondary/30 text-[10.5px] font-medium text-primary hover:underline cursor-pointer"
                          >
                            <BookOpen className="w-3 h-3" aria-hidden="true" />
                            <span>{c.clause_ref || c.title || c.id}</span>
                            <ExternalLink className="w-2.5 h-2.5 opacity-70" aria-hidden="true" />
                          </button>
                        );
                      })}
                    </div>
                  )}

                  {m.warnings && m.warnings.length > 0 && (
                    <div className="mt-1 text-[10.5px] text-on-surface-variant max-w-[96%]">
                      {m.warnings[0]}
                    </div>
                  )}
                </div>
              ))}

              {sending && (
                <div className="flex items-center gap-2 text-[12px] text-on-surface-variant">
                  <Loader2 className="w-4 h-4 animate-spin text-secondary" aria-hidden="true" />
                  <span>Searching local DPR &amp; IRC/MoRTH knowledge base...</span>
                </div>
              )}

              {followups.length > 0 && !sending && (
                <div className="flex flex-wrap gap-1.5 pt-1">
                  {followups.slice(0, 2).map((f) => (
                    <button
                      key={f}
                      type="button"
                      onClick={() => void sendQuestion(f)}
                      className="text-left px-2.5 py-1 rounded border border-outline-variant bg-white text-[11px] text-secondary hover:bg-surface-container-low cursor-pointer"
                    >
                      {f}
                    </button>
                  ))}
                </div>
              )}
            </div>
          )}

          {error && (
            <div className="px-3 py-1.5 bg-error-container text-error text-[11px] border-t border-error/20">
              {error}
            </div>
          )}

          {/* Input */}
          <form
            onSubmit={(e) => {
              e.preventDefault();
              void sendQuestion(input);
            }}
            className="p-2.5 bg-white border-t border-outline-variant flex items-center gap-2"
          >
            <input
              type="text"
              value={input}
              onChange={(e) => setInput(e.target.value)}
              placeholder={runId ? 'Ask about this DPR, files, or IRC/MoRTH...' : 'Ask IRC, MoRTH, or saved reviews...'}
              className="flex-1 border border-outline-variant rounded px-3 py-1.5 text-[12.5px] bg-background"
            />
            <button
              type="submit"
              disabled={sending || !input.trim()}
              className="p-2 rounded bg-primary text-on-primary disabled:opacity-50 cursor-pointer"
              aria-label="Send message"
            >
              <Send className="w-4 h-4" aria-hidden="true" />
            </button>
          </form>
        </div>
      )}

      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        className="inline-flex items-center gap-2 px-4 py-3 rounded-full bg-primary text-on-primary shadow-xl hover:opacity-95 text-[13px] font-semibold cursor-pointer"
      >
        <MessageSquare className="w-4 h-4" aria-hidden="true" />
        <span>{open ? 'Hide AI Assistant' : runId ? 'Ask DPR AI' : 'Ask IRC / MoRTH AI'}</span>
      </button>
    </div>
  );
};
