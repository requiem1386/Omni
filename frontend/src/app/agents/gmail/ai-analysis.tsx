"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import {
  BrainCircuit, Sparkles, ShieldCheck, AlertTriangle,
  ListTodo, CalendarDays, Target, MailSearch, RefreshCw,
  Loader2, Search, Mail, Clock3, CheckCircle2, XCircle,
  Reply, Zap, ChevronRight,
} from "lucide-react";
import { api } from "@/lib/api";

type GmailConnection = {
  id: string;
  email: string;
  status: string;
};

type ConnectionResponse = {
  success: boolean;
  connections: GmailConnection[];
};

type MessageListResponse = {
  success: boolean;
  messages: Array<{ id: string; thread_id: string }>;
};

type MessageDetail = {
  id: string;
  thread_id: string;
  label_ids: string[];
  snippet: string;
  from: string;
  subject: string;
  date: string | null;
  is_unread: boolean;
  text_body?: string;
  plain_text?: string;
  body?: string;
};

type MessageDetailResponse = {
  success: boolean;
  message: MessageDetail;
};

type GmailMessage = {
  id: string;
  sender: string;
  senderEmail: string;
  subject: string;
  snippet: string;
  receivedAt: string;
  unread: boolean;
};

type AnalysisResult = {
  category: string;
  importance: string;
  urgency: boolean;
  needs_reply: boolean;
  summary: string;
  action_items: Array<{
    title: string;
    due_date: string | null;
  }>;
  confidence: number;
};

type AnalysisStatus = "pending" | "queued" | "processing" | "analyzed" | "failed";

type AnalysisResponse = {
  success: boolean;
  message_id: string;
  status: AnalysisStatus;
  analysis: AnalysisResult | null;
  detail?: string | null;
  analyzed_at?: string | null;
};

type StartAnalysisResponse = {
  success: boolean;
  message_id: string;
  status: AnalysisStatus;
  detail?: string;
  task_id?: string;
};

type AutoReplyResponse = {
  success: boolean;
  status: "sent" | "no_reply" | "processing" | "sending" | "send_unknown" | "failed";
  detail?: string;
  sent_message_id?: string;
  reply?: string;
};

function parseSender(value: string) {
  const match = value.match(/^(.*?)\s*<([^<>]+)>$/);

  if (match) {
    return {
      name: match[1].replace(/^"|"$/g, "").trim() || match[2],
      email: match[2].trim(),
    };
  }

  return { name: value || "Unknown sender", email: "" };
}

function formatDate(value: string) {
  if (!value) return "Date unavailable";

  const date = new Date(value);

  if (Number.isNaN(date.getTime())) return value;

  return new Intl.DateTimeFormat(undefined, {
    dateStyle: "medium",
    timeStyle: "short",
  }).format(date);
}

function titleCase(value: string) {
  return value.charAt(0).toUpperCase() + value.slice(1);
}

export default function GmailAIAnalysis() {
  const [connections, setConnections] = useState<GmailConnection[]>([]);
  const [connectionId, setConnectionId] = useState("");
  const [messages, setMessages] = useState<GmailMessage[]>([]);
  const [selectedId, setSelectedId] = useState("");
  const [analysis, setAnalysis] = useState<AnalysisResult | null>(null);
  const [analysisStatus, setAnalysisStatus] = useState<AnalysisStatus>("pending");
  const [analyzedAt, setAnalyzedAt] = useState<string | null>(null);
  const [search, setSearch] = useState("");
  const [loading, setLoading] = useState(true);
  const [analysisLoading, setAnalysisLoading] = useState(false);
  const [autoReplyStatus, setAutoReplyStatus] = useState<
    "idle" | "processing" | "sent" | "no_reply" | "failed" | "send_unknown"
  >("idle");
  const [autoReplyDetail, setAutoReplyDetail] = useState("");
  const [autoReplyBody, setAutoReplyBody] = useState("");
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const connectedAccount = connections.find(
    (item) => item.id === connectionId
  );

  const selectedMessage = messages.find(
    (item) => item.id === selectedId
  );

  const filteredMessages = useMemo(() => {
    const query = search.trim().toLowerCase();

    if (!query) return messages;

    return messages.filter((message) =>
      [
        message.sender,
        message.senderEmail,
        message.subject,
        message.snippet,
      ].some((value) => value.toLowerCase().includes(query))
    );
  }, [messages, search]);

  const loadAnalysis = useCallback(async (messageId: string, id: string) => {
    const result = await api<AnalysisResponse>(
      `/gmail/messages/${encodeURIComponent(messageId)}/analysis/?connection_id=${encodeURIComponent(id)}`
    );

    if (!result.success) {
      throw new Error(result.detail || "Could not retrieve email analysis.");
    }

    setAnalysisStatus(result.status);
    setAnalysis(result.analysis ?? null);
    setAnalyzedAt(result.analyzed_at ?? null);

    return result;
  }, []);

  const loadGmail = useCallback(async (showRefresh = false, requestedConnectionId?: string) => {
    if (showRefresh) setRefreshing(true);
    else setLoading(true);

    setError("");
    setNotice("");

    try {
      const connectionData = await api<ConnectionResponse>(
        "/gmail/connections/"
      );

      if (!connectionData.success || !Array.isArray(connectionData.connections)) {
        throw new Error("Could not retrieve Gmail connections.");
      }

      const activeConnections = connectionData.connections.filter(
        (item) => item.status === "connected"
      );

      setConnections(activeConnections);

      if (activeConnections.length === 0) {
        setConnectionId("");
        setMessages([]);
        setSelectedId("");
        setAnalysis(null);
        return;
      }

      const currentConnection = activeConnections.find(
        (item) => item.id === requestedConnectionId
      ) ?? activeConnections.find(
        (item) => item.id === connectionId
      ) ?? activeConnections[0];

      setConnectionId(currentConnection.id);

      const listData = await api<MessageListResponse>(
        `/gmail/messages/?connection_id=${encodeURIComponent(currentConnection.id)}&max_results=25`
      );

      if (!listData.success || !Array.isArray(listData.messages)) {
        throw new Error("Could not retrieve Gmail messages.");
      }

      const details = await Promise.all(
        listData.messages.map(async (item): Promise<GmailMessage | null> => {
          try {
            const response = await api<MessageDetailResponse>(
              `/gmail/messages/${encodeURIComponent(item.id)}/?connection_id=${encodeURIComponent(currentConnection.id)}`
            );

            if (!response.success || !response.message) return null;

            const message = response.message;
            const sender = parseSender(message.from || "");

            return {
              id: message.id,
              sender: sender.name,
              senderEmail: sender.email,
              subject: message.subject || "(No subject)",
              snippet: message.snippet || "",
              receivedAt: message.date || "",
              unread: message.is_unread,
            };
          } catch {
            return null;
          }
        })
      );

      const validMessages = details.filter(
        (item): item is GmailMessage => item !== null
      );

      setMessages(validMessages);

      setSelectedId((current) =>
        current && validMessages.some((item) => item.id === current)
          ? current
          : validMessages[0]?.id ?? ""
      );

      if (validMessages.length === 0) {
        setAnalysis(null);
        setAnalysisStatus("pending");
      }
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Could not load Gmail data."
      );
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }, [connectionId]);

  useEffect(() => {
    void loadGmail();
    // Initial account and inbox load.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    if (!selectedId || !connectionId) {
      setAnalysis(null);
      setAnalyzedAt(null);
      setAnalysisStatus("pending");
      return;
    }

    let active = true;

    setAnalysis(null);
    setAnalyzedAt(null);
    setAnalysisStatus("pending");
    setError("");

    api<AnalysisResponse>(
      `/gmail/messages/${encodeURIComponent(selectedId)}/analysis/?connection_id=${encodeURIComponent(connectionId)}`
    )
      .then((result) => {
        if (!active) return;

        if (result.success) {
          setAnalysisStatus(result.status);
          setAnalysis(result.analysis ?? null);
          setAnalyzedAt(result.analyzed_at ?? null);
        }
      })
      .catch((err) => {
        if (active) {
          setError(
            err instanceof Error
              ? err.message
              : "Could not retrieve analysis status."
          );
        }
      });

    return () => {
      active = false;
    };
  }, [selectedId, connectionId]);

  useEffect(() => {
    if (
      !selectedId ||
      !connectionId ||
      !["queued", "processing"].includes(analysisStatus)
    ) {
      return;
    }

    const timer = window.setInterval(async () => {
      try {
        await loadAnalysis(selectedId, connectionId);
      } catch {
        // Keep polling; a temporary request failure should not stop the task UI.
      }
    }, 3000);

    return () => window.clearInterval(timer);
  }, [selectedId, connectionId, analysisStatus, loadAnalysis]);

  const startAnalysis = async () => {
    if (
      !selectedId ||
      !connectionId ||
      analysisLoading ||
      autoReplyStatus === "processing" ||
      autoReplyStatus === "sent" ||
      autoReplyStatus === "no_reply" ||
      autoReplyStatus === "send_unknown"
    ) return;

    setAnalysisLoading(true);
    setAutoReplyStatus("processing");
    setAutoReplyDetail("");
    setAutoReplyBody("");
    setError("");
    setNotice("");

    try {
      const result = await api<AutoReplyResponse>(
        `/gmail/messages/${encodeURIComponent(selectedId)}/auto-reply/`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ connection_id: connectionId }),
        }
      );

      setAutoReplyStatus(
        result.status === "sent" ||
        result.status === "no_reply" ||
        result.status === "send_unknown"
          ? result.status
          : result.success
            ? "idle"
            : "failed"
      );
      setAutoReplyDetail(
        result.detail || "The email processing request has completed."
      );
      setAutoReplyBody(result.reply || "");

      if (!result.success && result.status !== "send_unknown") {
        setError(result.detail || "AI auto-reply could not be completed.");
      }
    } catch (err) {
      setAutoReplyStatus("failed");
      setError(
        err instanceof Error ? err.message : "AI auto-reply failed."
      );
    } finally {
      setAnalysisLoading(false);
    }
  };

  useEffect(() => {
    setAutoReplyStatus("idle");
    setAutoReplyDetail("");
    setAutoReplyBody("");
  }, [selectedId, connectionId]);

  const isBusy =
    analysisLoading ||
    autoReplyStatus === "processing" ||
    analysisStatus === "queued" ||
    analysisStatus === "processing";

  const importanceClass = analysis?.importance
    ? `is-${analysis.importance}`
    : "";

  return (
    <div className="gmail-analysis">
      <section className="gmail-analysis-hero">
        <div className="gmail-analysis-icon">
          <BrainCircuit size={25} />
        </div>

        <div className="gmail-analysis-heading">
          <span className="gmail-eyebrow">INTELLIGENT EMAIL PROCESSING</span>
          <h2>AI Email Analysis</h2>
          <p>
            Turn your inbox into actionable intelligence. Analyze real Gmail
            messages, detect priorities and extract meaningful next steps.
          </p>
        </div>

        <span className="gmail-analysis-status">
          <span />
          {connectedAccount ? connectedAccount.email : "Awaiting connection"}
        </span>
      </section>

      {error && (
        <div className="gmail-analysis-notice is-error" role="alert">
          <AlertTriangle size={17} />
          <span>{error}</span>
        </div>
      )}

      {notice && (
        <div className="gmail-analysis-notice is-success" role="status">
          <CheckCircle2 size={17} />
          <span>{notice}</span>
        </div>
      )}

      {!loading && connections.length === 0 ? (
        <section className="gmail-analysis-empty">
          <div className="gmail-analysis-empty-icon">
            <MailSearch size={30} />
          </div>
          <h3>Connect your Gmail account</h3>
          <p>
            Connect Gmail first to retrieve your messages and run private,
            read-only AI analysis.
          </p>
        </section>
      ) : (
        <>
          <section className="gmail-analysis-workspace">
            <div className="gmail-analysis-sidebar">
              <div className="gmail-analysis-panel-heading">
                <div>
                  <span className="gmail-eyebrow">YOUR MAILBOX</span>
                  <h3>Messages</h3>
                </div>

                <button
                  type="button"
                  className="gmail-analysis-icon-button"
                  onClick={() => void loadGmail(true)}
                  disabled={refreshing || loading}
                  aria-label="Refresh messages"
                >
                  {refreshing ? (
                    <Loader2 size={17} className="gmail-spin" />
                  ) : (
                    <RefreshCw size={17} />
                  )}
                </button>
              </div>

              {connections.length > 1 && (
                <select
                  className="gmail-analysis-account-select"
                  value={connectionId}
                  onChange={(event) => {
                    const nextConnectionId = event.target.value;

                    setMessages([]);
                    setConnectionId(nextConnectionId);
                    setSelectedId("");
                    setAnalysis(null);
                    setAnalyzedAt(null);
                    setAnalysisStatus("pending");
                    setError("");
                    setNotice("");

                    void loadGmail(false, nextConnectionId);
                  }}
                >
                  {connections.map((item) => (
                    <option key={item.id} value={item.id}>
                      {item.email}
                    </option>
                  ))}
                </select>
              )}

              <div className="gmail-analysis-search">
                <Search size={16} />
                <input
                  value={search}
                  onChange={(event) => setSearch(event.target.value)}
                  placeholder="Search emails..."
                  aria-label="Search emails"
                />
              </div>

              {loading ? (
                <div className="gmail-analysis-loading">
                  <Loader2 size={20} className="gmail-spin" />
                  <span>Loading Gmail messages...</span>
                </div>
              ) : filteredMessages.length === 0 ? (
                <div className="gmail-analysis-list-empty">
                  <Mail size={23} />
                  <span>
                    {messages.length === 0
                      ? "No messages found in this mailbox."
                      : "No matching messages."}
                  </span>
                </div>
              ) : (
                <div className="gmail-analysis-message-list">
                  {filteredMessages.map((message) => (
                    <button
                      type="button"
                      key={message.id}
                      className={`gmail-analysis-message ${
                        selectedId === message.id ? "is-selected" : ""
                      }`}
                      onClick={() => {
                        setSelectedId(message.id);
                        setNotice("");
                      }}
                    >
                      <span className="gmail-analysis-message-top">
                        <span className="gmail-analysis-sender">
                          {message.sender}
                        </span>
                        {message.unread && (
                          <span className="gmail-analysis-unread-dot" />
                        )}
                      </span>

                      <span className="gmail-analysis-subject">
                        {message.subject}
                      </span>

                      <span className="gmail-analysis-snippet">
                        {message.snippet}
                      </span>

                      <span className="gmail-analysis-message-date">
                        {formatDate(message.receivedAt)}
                      </span>
                    </button>
                  ))}
                </div>
              )}
            </div>

            <div className="gmail-analysis-main">
              {!selectedMessage ? (
                <div className="gmail-analysis-empty">
                  <MailSearch size={30} />
                  <h3>Select an email to analyze</h3>
                  <p>
                    Choose a message from your mailbox to inspect its AI
                    analysis.
                  </p>
                </div>
              ) : (
                <>
                  <div className="gmail-analysis-selected-header">
                    <div>
                      <span className="gmail-eyebrow">SELECTED MESSAGE</span>
                      <h3>{selectedMessage.subject}</h3>
                      <p>
                        {selectedMessage.sender}
                        {selectedMessage.senderEmail
                          ? ` · ${selectedMessage.senderEmail}`
                          : ""}
                      </p>
                    </div>

                    <span className="gmail-analysis-date">
                      <Clock3 size={14} />
                      {formatDate(selectedMessage.receivedAt)}
                    </span>
                  </div>

                  <div className="gmail-analysis-action-row">
                    <div className="gmail-analysis-current-status">
                      {autoReplyStatus === "sent" ? (
                        <><CheckCircle2 size={16} /> AI reply sent</>
                      ) : autoReplyStatus === "no_reply" ? (
                        <><ShieldCheck size={16} /> No reply needed</>
                      ) : autoReplyStatus === "send_unknown" ? (
                        <><AlertTriangle size={16} /> Send outcome unknown</>
                      ) : autoReplyStatus === "failed" ? (
                        <><XCircle size={16} /> Auto reply failed</>
                      ) : isBusy ? (
                        <><Loader2 size={16} className="gmail-spin" /> Processing email and thread</>
                      ) : (
                        <><ShieldCheck size={16} /> Ready for AI reply</>
                      )}
                    </div>

                    <button
                      type="button"
                      className="gmail-analysis-run-button"
                      onClick={startAnalysis}
                      disabled={
                        isBusy ||
                        autoReplyStatus === "sent" ||
                        autoReplyStatus === "no_reply" ||
                        autoReplyStatus === "send_unknown"
                      }
                    >
                      {isBusy ? (
                        <Loader2 size={16} className="gmail-spin" />
                      ) : analysisStatus === "failed" ? (
                        <RefreshCw size={16} />
                      ) : analysisStatus === "analyzed" ? (
                        <CheckCircle2 size={16} />
                      ) : (
                        <Sparkles size={16} />
                      )}

                      {isBusy
                        ? "Generating and sending..."
                        : autoReplyStatus === "sent"
                          ? "Reply sent"
                          : autoReplyStatus === "no_reply"
                            ? "No reply needed"
                            : autoReplyStatus === "send_unknown"
                              ? "Send status unknown"
                              : autoReplyStatus === "failed"
                                ? "Retry AI reply"
                                : "Analyze & Reply"}
                    </button>
                  </div>

                  {autoReplyDetail && (
                    <div className="gmail-analysis-transparency">
                      {autoReplyStatus === "sent" ? (
                        <CheckCircle2 size={17} />
                      ) : autoReplyStatus === "send_unknown" ||
                        autoReplyStatus === "failed" ? (
                        <AlertTriangle size={17} />
                      ) : (
                        <ShieldCheck size={17} />
                      )}
                      <div>
                        <strong>
                          {autoReplyStatus === "sent"
                            ? "AI reply sent successfully"
                            : autoReplyStatus === "no_reply"
                              ? "No response required"
                              : autoReplyStatus === "send_unknown"
                                ? "Sending could not be verified"
                                : "Auto reply result"}
                        </strong>
                        <p>{autoReplyDetail}</p>
                        {autoReplyBody && (
                          <p className="gmail-analysis-reply-preview">
                            {autoReplyBody}
                          </p>
                        )}
                      </div>
                    </div>
                  )}

                  {isBusy && (
                    <div className="gmail-analysis-progress">
                      <span />
                    </div>
                  )}

                  {analysisStatus === "failed" && (
                    <div className="gmail-analysis-notice is-error">
                      <AlertTriangle size={17} />
                      <span>
                        Analysis could not be completed. You can safely retry.
                      </span>
                    </div>
                  )}

                  {analysis ? (
                    <div className="gmail-analysis-results">
                      <div className="gmail-analysis-result-heading">
                        <div>
                          <span className="gmail-eyebrow">AI INSIGHTS</span>
                          <h3>Analysis results</h3>
                        </div>
                        <span className="gmail-analysis-confidence">
                          {Math.round(analysis.confidence * 100)}% confidence
                        </span>
                      </div>

                      <div className="gmail-analysis-metrics">
                        <div className="gmail-analysis-metric">
                          <span className="gmail-analysis-metric-icon">
                            <Target size={18} />
                          </span>
                          <span className="gmail-analysis-metric-label">
                            Category
                          </span>
                          <strong>{titleCase(analysis.category)}</strong>
                        </div>

                        <div className="gmail-analysis-metric">
                          <span className="gmail-analysis-metric-icon">
                            <Zap size={18} />
                          </span>
                          <span className="gmail-analysis-metric-label">
                            Importance
                          </span>
                          <strong className={importanceClass}>
                            {titleCase(analysis.importance)}
                          </strong>
                        </div>

                        <div className="gmail-analysis-metric">
                          <span className="gmail-analysis-metric-icon">
                            <AlertTriangle size={18} />
                          </span>
                          <span className="gmail-analysis-metric-label">
                            Urgency
                          </span>
                          <strong>
                            {analysis.urgency ? "Urgent" : "Not urgent"}
                          </strong>
                        </div>

                        <div className="gmail-analysis-metric">
                          <span className="gmail-analysis-metric-icon">
                            <Reply size={18} />
                          </span>
                          <span className="gmail-analysis-metric-label">
                            Response
                          </span>
                          <strong>
                            {analysis.needs_reply
                              ? "Reply needed"
                              : "No reply needed"}
                          </strong>
                        </div>
                      </div>

                      <section className="gmail-analysis-result-card">
                        <div className="gmail-analysis-result-card-title">
                          <Sparkles size={17} />
                          <h4>AI Summary</h4>
                        </div>
                        <p>{analysis.summary}</p>
                      </section>

                      <section className="gmail-analysis-result-card">
                        <div className="gmail-analysis-result-card-title">
                          <ListTodo size={17} />
                          <h4>Extracted action items</h4>
                          <span>{analysis.action_items.length}</span>
                        </div>

                        {analysis.action_items.length > 0 ? (
                          <div className="gmail-analysis-action-items">
                            {analysis.action_items.map((item, index) => (
                              <div
                                className="gmail-analysis-action-item"
                                key={`${item.title}-${index}`}
                              >
                                <span className="gmail-analysis-action-check">
                                  <CheckCircle2 size={16} />
                                </span>
                                <div>
                                  <strong>{item.title}</strong>
                                  {item.due_date && (
                                    <span>
                                      <CalendarDays size={13} />
                                      {item.due_date}
                                    </span>
                                  )}
                                </div>
                              </div>
                            ))}
                          </div>
                        ) : (
                          <p className="gmail-analysis-no-actions">
                            No specific action items were identified.
                          </p>
                        )}
                      </section>

                      <div className="gmail-analysis-transparency">
                        <ShieldCheck size={17} />
                        <div>
                          <strong>AI-powered email response</strong>
                          <p>
                            OmniAI reviews the conversation history and may
                            send a contextual reply when a response is clearly
                            needed. Clicking Analyze & Reply authorizes sending
                            that reply from your connected Gmail account.
                          </p>
                          {analyzedAt && (
                            <span>
                              Analyzed {formatDate(analyzedAt)}
                            </span>
                          )}
                        </div>
                      </div>
                    </div>
                  ) : (
                    !isBusy && (
                      <div className="gmail-analysis-empty gmail-analysis-awaiting">
                        <div className="gmail-analysis-empty-icon">
                          <BrainCircuit size={28} />
                        </div>
                        <h3>
                          {autoReplyStatus === "send_unknown"
                            ? "Send outcome needs verification"
                            : autoReplyStatus === "failed"
                              ? "AI reply needs another attempt"
                              : "Ready to analyze and reply"}
                        </h3>
                        <p>
                          OmniAI reviews the full email thread, checks whether
                          a reply is necessary, and sends a contextual response
                          when the recipient and required information are clear.
                          Otherwise, no email is sent.
                        </p>
                      </div>
                    )
                  )}
                </>
              )}
            </div>
          </section>
        </>
      )}

      <section className="gmail-analysis-capabilities">
        <div className="gmail-analysis-capability">
          <Target size={19} />
          <div>
            <strong>Priority Detection</strong>
            <p>Identify important emails and distinguish urgent messages.</p>
          </div>
        </div>

        <div className="gmail-analysis-capability">
          <AlertTriangle size={19} />
          <div>
            <strong>Urgency Analysis</strong>
            <p>Detect time-sensitive messages that need your attention.</p>
          </div>
        </div>

        <div className="gmail-analysis-capability">
          <ListTodo size={19} />
          <div>
            <strong>Action Extraction</strong>
            <p>Extract tasks, requests and follow-ups from your emails.</p>
          </div>
        </div>

        <div className="gmail-analysis-capability">
          <CalendarDays size={19} />
          <div>
            <strong>Deadline Detection</strong>
            <p>Identify dates and deadlines explicitly mentioned in emails.</p>
          </div>
        </div>
      </section>

      <section className="gmail-analysis-output">
        <ShieldCheck size={18} />
        <div>
          <strong>Privacy and execution boundaries</strong>
          <p>
            Email content is treated as untrusted input. Analysis is
            read-only; sending messages and other external actions remain
            behind their separate approval workflows.
          </p>
        </div>
        <ChevronRight size={16} />
      </section>
    </div>
  );
}
