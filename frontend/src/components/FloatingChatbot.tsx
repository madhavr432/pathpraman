import React, { useEffect, useState } from 'react';
import {
  Bot,
  FileText,
  History,
  Loader2,
  MessageSquare,
  Plus,
  Send,
  X,
} from 'lucide-react';
import type { Api, ChatAskResponse, ChatCitation, ChatSessionSummary, StandardDoc } from '../api';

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
}

export const FloatingChatbot: React.FC<FloatingChatbotProps> = ({
  api,
  runId,
  projectName,
  isAuthenticated = true,
  onJumpToFinding,
}) => {
  const [open, setOpen] = useState(false);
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

  return (
    <div className="fixed bottom-5 right-5 z-50 flex flex-col items-end gap-2">
      {open && (
        <div
          role="dialog"
          aria-label="Local AI DPR & Standards Assistant"
          className="w-[410px] max-w-[calc(100vw-2rem)] h-[560px] max-h-[calc(100vh-6rem)] bg-white border border-outline-variant rounded-lg shadow-2xl flex flex-col overflow-hidden"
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
                {runId ? 'Scoped to this DPR review + IRC/MoRTH codes' : 'Home mode — IRC, MoRTH & saved reviews'}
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
                      {s.scope_type} &middot; {s.language.toUpperCase()}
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
                      ? 'Ask me about critical/major discrepancies, Appendix A-IV chainage blocks, Excel errors, or IRC & MoRTH provisions for this DPR.'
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
                  <div
                    className={`max-w-[92%] rounded-lg px-3 py-2 text-[12.5px] whitespace-pre-wrap leading-relaxed ${
                      m.role === 'user'
                        ? 'bg-primary text-on-primary'
                        : 'bg-white border border-outline-variant text-primary'
                    }`}
                  >
                    {m.content}
                  </div>
                  {m.citations && m.citations.length > 0 && (
                    <div className="mt-1.5 flex flex-wrap gap-1 max-w-[92%]">
                      {m.citations.slice(0, 6).map((c, idx) => {
                        if (c.finding_id) {
                          return (
                            <button
                              key={idx}
                              type="button"
                              onClick={() => onJumpToFinding?.(c.finding_id!)}
                              className="px-2 py-0.5 rounded bg-warning-container/40 border border-warning/30 text-[10.5px] font-mono text-primary hover:underline cursor-pointer"
                            >
                              {c.finding_id}
                            </button>
                          );
                        }
                        return (
                          <button
                            key={idx}
                            type="button"
                            onClick={() => void openCitationPdf(c)}
                            className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-secondary-container/60 border border-secondary/30 text-[10.5px] text-primary hover:underline cursor-pointer"
                          >
                            <FileText className="w-3 h-3" aria-hidden="true" />
                            <span>{c.clause_ref || c.title || c.id}</span>
                          </button>
                        );
                      })}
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
              placeholder={runId ? 'Ask about this DPR or IRC/MoRTH...' : 'Ask IRC, MoRTH, or saved reviews...'}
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
