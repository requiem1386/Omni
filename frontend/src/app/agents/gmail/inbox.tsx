"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import {
  Inbox, Search, Mail, MailOpen, Star, Archive, AlertCircle,
  SlidersHorizontal, Link2, RefreshCw, ShieldCheck, ChevronDown,
  X, Reply, Sparkles, Loader2, FileEdit,
} from "lucide-react";
import { api } from "@/lib/api";
import DOMPurify from "dompurify";

export type GmailMessage = {
  id: string;
  threadId?: string;
  sender: string;
  senderEmail: string;
  subject: string;
  snippet: string;
  receivedAt: string;
  unread: boolean;
  starred: boolean;
  archived: boolean;
  body?: string;
  htmlBody?: string;
  labels?: string[];
};

type InboxFilter = "All" | "Unread" | "Starred" | "Archived";

type GmailInboxProps = {
  onConnect: () => void;
};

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
  next_page_token: string | null;
  result_size_estimate: number;
};

type MessageDetail = {
  id: string;
  thread_id: string;
  label_ids: string[];
  snippet: string;
  from: string;
  to?: string;
  subject: string;
  date: string | null;
  is_unread: boolean;
  text_body?: string;
  plain_text?: string;
  body?: string;
  html_body?: string;
};

type MessageDetailResponse = {
  success: boolean;
  message: MessageDetail;
};

type ReplyDraftResponse = {
  success: boolean;
  draft?: { id?: string; status?: string };
  detail?: string;
};

function parseSender(value: string) {
  const match = value.match(/^(.*?)\s*<([^<>]+)>$/);
  if (match) {
    return {
      sender: match[1].replace(/^"|"$/g, "").trim() || match[2],
      senderEmail: match[2].trim(),
    };
  }
  return {
    sender: value.trim() || "Unknown sender",
    senderEmail: "",
  };
}

async function mapWithConcurrency<T, R>(
  items: T[],
  limit: number,
  mapper: (item: T) => Promise<R>,
): Promise<R[]> {
  const results = new Array<R>(items.length);
  let nextIndex = 0;

  async function worker() {
    while (true) {
      const index = nextIndex++;
      if (index >= items.length) return;
      results[index] = await mapper(items[index]);
    }
  }

  await Promise.all(
    Array.from({ length: Math.min(limit, items.length) }, () => worker()),
  );
  return results;
}

function cleanEmailText(value: string): string {
  const decoder = document.createElement("textarea");
  decoder.innerHTML = value;

  return decoder.value
    .replace(/[\u034F\u200B-\u200F\u2060\uFEFF]/g, "")
    .replace(/\r\n?/g, "\n")
    .replace(/[ \t]+\n/g, "\n")
    .replace(/\n{3,}/g, "\n\n")
    .trim();
}

function formatEmailBody(htmlBody?: string, plainBody?: string): string {
  if (!htmlBody?.trim()) {
    return cleanEmailText(plainBody || "");
  }

  const parsed = new DOMParser().parseFromString(htmlBody, "text/html");

  parsed.querySelectorAll(
    "script, style, head, iframe, object, embed, svg, canvas, noscript"
  ).forEach((element) => element.remove());

  const blockTags = new Set([
    "address", "article", "blockquote", "br", "div", "dl", "fieldset",
    "figcaption", "figure", "footer", "form", "h1", "h2", "h3", "h4",
    "h5", "h6", "header", "hr", "li", "main", "ol", "p", "pre",
    "section", "table", "tr", "ul"
  ]);

  function extract(node: Node): string {
    if (node.nodeType === Node.TEXT_NODE) {
      return node.textContent || "";
    }

    if (!(node instanceof HTMLElement)) {
      return "";
    }

    const tag = node.tagName.toLowerCase();

    if (tag === "img") return "";

    const content = Array.from(node.childNodes)
      .map(extract)
      .join("");

    if (tag === "td" || tag === "th") {
      return `${content} | `;
    }

    return blockTags.has(tag) ? `\n${content}\n` : content;
  }

  const extracted = Array.from(parsed.body.childNodes)
    .map(extract)
    .join("");

  return cleanEmailText(extracted || plainBody || "");
}
export default function GmailInbox({ onConnect }: GmailInboxProps) {
  const [filter, setFilter] = useState<InboxFilter>("All");
  const [search, setSearch] = useState("");
  const [showFilters, setShowFilters] = useState(false);
  const [messages, setMessages] = useState<GmailMessage[]>([]);
  const [selectedMessage, setSelectedMessage] = useState<GmailMessage | null>(null);
  const [connectionId, setConnectionId] = useState("");
  const [connected, setConnected] = useState(false);
  const [accountEmail, setAccountEmail] = useState("");
  const [loading, setLoading] = useState(true);
  const [replyLoading, setReplyLoading] = useState(false);
  const [error, setError] = useState("");
  const [replyNotice, setReplyNotice] = useState("");
  const [totalEstimate, setTotalEstimate] = useState(0);
  const [nextPageToken, setNextPageToken] = useState<string | null>(null);
  const [loadingMore, setLoadingMore] = useState(false);


  const loadInbox = useCallback(async () => {
    setLoading(true);
    setError("");
    setNextPageToken(null);

    try {
      const connectionData = await api<ConnectionResponse>("/gmail/connections/");

      if (!connectionData.success || !Array.isArray(connectionData.connections)) {
        throw new Error("Could not retrieve Gmail connections.");
      }

      const connection = connectionData.connections.find(
        (item) => item.status === "connected",
      );

      if (!connection) {
        setConnected(false);
        setConnectionId("");
        setAccountEmail("");
        setMessages([]);
        setSelectedMessage(null);
        setTotalEstimate(0);
        setNextPageToken(null);
        return;
      }

      setConnected(true);
      setConnectionId(connection.id);
      setAccountEmail(connection.email);

      const encodedConnectionId = encodeURIComponent(connection.id);
      const listData = await api<MessageListResponse>(
        `/gmail/messages/?connection_id=${encodedConnectionId}&max_results=25`,
      );

      if (!listData.success || !Array.isArray(listData.messages)) {
        throw new Error("Could not retrieve Gmail message list.");
      }

      setTotalEstimate(listData.result_size_estimate ?? 0);
      setNextPageToken(listData.next_page_token ?? null);
      let failedCount = 0;

      const loadedMessages = await mapWithConcurrency(
        listData.messages,
        5,
        async (item): Promise<GmailMessage | null> => {
          try {
            const detailData = await api<MessageDetailResponse>(
              `/gmail/messages/${encodeURIComponent(item.id)}/?connection_id=${encodedConnectionId}`,
            );

            if (!detailData.success || !detailData.message) {
              throw new Error("Invalid message response.");
            }

            const message = detailData.message;
            const sender = parseSender(message.from || "");
            const labels = Array.isArray(message.label_ids) ? message.label_ids : [];

            return {
              id: message.id,
              threadId: message.thread_id,
              sender: sender.sender,
              senderEmail: sender.senderEmail,
              subject: message.subject || "",
              snippet: message.snippet || "",
              receivedAt: message.date || "",
              unread: Boolean(message.is_unread),
              starred: labels.includes("STARRED"),
              archived: !labels.includes("INBOX"),
              body: message.text_body || message.plain_text || message.body || "",
              htmlBody: message.html_body || "",
              labels,
            };
          } catch {
            failedCount += 1;
            return null;
          }
        },
      );

      const validMessages = loadedMessages.filter(
        (message): message is GmailMessage => message !== null,
      );

      setMessages(validMessages);
      setSelectedMessage((current) =>
        current ? validMessages.find((item) => item.id === current.id) ?? null : null
      );

      if (failedCount > 0) {
        setError(
          `${failedCount} message${failedCount > 1 ? "s" : ""} could not be loaded. You can refresh to try again.`,
        );
      }
    } catch (err) {
      setMessages([]);
      setSelectedMessage(null);
      setNextPageToken(null);
      setError(err instanceof Error ? err.message : "Could not load your Gmail inbox.");
    } finally {
      setLoading(false);
    }
  }, []);



  useEffect(() => {
    void loadInbox();
  }, [loadInbox]);

  const loadMoreMessages = useCallback(async () => {
    if (!connectionId || !nextPageToken || loadingMore) return;

    setLoadingMore(true);
    setError("");

    try {
      const params = new URLSearchParams({
        connection_id: connectionId,
        max_results: "25",
        page_token: nextPageToken,
      });

      const listData = await api<MessageListResponse>(
        `/gmail/messages/?${params.toString()}`,
      );

      if (!listData.success || !Array.isArray(listData.messages)) {
        throw new Error("Could not retrieve the next Gmail page.");
      }

      let failedCount = 0;

      const loadedMessages = await mapWithConcurrency(
        listData.messages,
        5,
        async (item): Promise<GmailMessage | null> => {
          try {
            const detailData = await api<MessageDetailResponse>(
              `/gmail/messages/${encodeURIComponent(item.id)}/?connection_id=${encodeURIComponent(connectionId)}`,
            );

            if (!detailData.success || !detailData.message) {
              throw new Error("Invalid message response.");
            }

            const message = detailData.message;
            const labels = Array.isArray(message.label_ids) ? message.label_ids : [];
            const sender = parseSender(message.from || "");

            return {
              id: message.id,
              threadId: message.thread_id,
              sender: sender.sender,
              senderEmail: sender.senderEmail,
              subject: message.subject || "",
              snippet: message.snippet || "",
              receivedAt: message.date || "",
              unread: Boolean(message.is_unread),
              starred: labels.includes("STARRED"),
              archived: !labels.includes("INBOX"),
              body: message.text_body || message.plain_text || message.body || "",
              htmlBody: message.html_body || "",
              labels,
            };
          } catch {
            failedCount += 1;
            return null;
          }
        },
      );

      const validMessages = loadedMessages.filter(
        (message): message is GmailMessage => message !== null,
      );

      setMessages((current) => {
        const existingIds = new Set(current.map((message) => message.id));
        return [
          ...current,
          ...validMessages.filter((message) => !existingIds.has(message.id)),
        ];
      });

      setNextPageToken(listData.next_page_token ?? null);

      if (failedCount > 0) {
        setError(
          `${failedCount} additional message${failedCount > 1 ? "s" : ""} could not be loaded.`,
        );
      }
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Could not load more Gmail messages.",
      );
    } finally {
      setLoadingMore(false);
    }
  }, [connectionId, nextPageToken, loadingMore]);

  const filters: { name: InboxFilter; icon: typeof Inbox }[] = [
    { name: "All", icon: Inbox },
    { name: "Unread", icon: MailOpen },
    { name: "Starred", icon: Star },
    { name: "Archived", icon: Archive },
  ];

  const filteredMessages = useMemo(() => {
    const query = search.trim().toLowerCase();

    return messages.filter((message) => {
      const matchesFilter =
        filter === "All" ||
        (filter === "Unread" && message.unread) ||
        (filter === "Starred" && message.starred) ||
        (filter === "Archived" && message.archived);

      const searchableText = [
        message.sender, message.senderEmail, message.subject,
        message.snippet, ...(message.labels ?? []),
      ].join(" ").toLowerCase();

      return matchesFilter && (!query || searchableText.includes(query));
    });
  }, [messages, filter, search]);

  async function createReplyDraft() {
    if (!selectedMessage || !connectionId) return;

    setReplyLoading(true);
    setError("");
    setReplyNotice("");

    try {
      const result = await api<ReplyDraftResponse>(
        `/gmail/messages/${encodeURIComponent(selectedMessage.id)}/reply-draft/`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ connection_id: connectionId }),
        },
      );

      if (!result.success) {
        throw new Error(result.detail || "Reply draft could not be created.");
      }

      setReplyNotice(
        "AI reply draft created successfully. Open Drafts & Replies to review and edit it before requesting send approval.",
      );
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Could not create an AI reply draft.",
      );
    } finally {
      setReplyLoading(false);
    }
  }

  function formatDate(value: string) {
    if (!value) return "Unknown date";
    const date = new Date(value);
    if (Number.isNaN(date.getTime())) return "Unknown date";
    return date.toLocaleDateString(undefined, { month: "short", day: "numeric" });
  }

  return (
    <section className="gm-inbox">
      <div className="gm-inbox-header">
        <div>
          <span className="eyebrow">EMAIL MANAGEMENT</span>
          <h2>Your Inbox</h2>
          <p>
            {accountEmail
              ? `Messages from ${accountEmail}`
              : "Search, organize, and review your email conversations."}
          </p>
        </div>

        <span className={`gm-inbox-status ${connected ? "is-connected" : ""}`}>
          <span />
          {loading ? "Loading Gmail" : connected ? "Gmail connected" : "Account not connected"}
        </span>
      </div>

      <div className="gm-inbox-toolbar">
        <div className="gm-inbox-search">
          <Search size={17} />
          <input
            type="search"
            value={search}
            onChange={(event) => setSearch(event.target.value)}
            placeholder="Search loaded emails, senders, or keywords..."
            aria-label="Search emails"
            disabled={!connected}
          />
        </div>

        <button
          type="button"
          className="gm-inbox-filter-button"
          aria-expanded={showFilters}
          onClick={() => setShowFilters((value) => !value)}
        >
          <SlidersHorizontal size={16} />
          Filters
          <ChevronDown size={14} />
        </button>

        {connected && (
          <button
            type="button"
            className="gm-inbox-filter-button"
            onClick={() => void loadInbox()}
            disabled={loading}
          >
            <RefreshCw size={15} className={loading ? "gm-inbox-spinning" : ""} />
            Refresh
          </button>
        )}
      </div>

      {showFilters && (
        <div className="gm-inbox-filter-panel">
          <span>VIEW MESSAGES</span>
          <div>
            {filters.map(({ name, icon: Icon }) => (
              <button
                type="button"
                key={name}
                className={filter === name ? "active" : ""}
                onClick={() => {
                  setFilter(name);
                  setShowFilters(false);
                }}
              >
                <Icon size={15} />
                {name}
              </button>
            ))}
          </div>
        </div>
      )}

      {error && connected && (
        <div className="gm-inbox-error" role="alert">
          <AlertCircle size={16} />
          <span>{error}</span>
        </div>
      )}

      {replyNotice && (
        <div className="gm-inbox-error" role="status">
          <ShieldCheck size={16} />
          <span>{replyNotice}</span>
          <button type="button" onClick={() => setReplyNotice("")} aria-label="Dismiss">
            <X size={15} />
          </button>
        </div>
      )}

      <div className="gm-inbox-layout">
        <aside className="gm-inbox-sidebar">
          <span className="gm-inbox-sidebar-label">MAILBOX</span>

          {filters.map(({ name, icon: Icon }) => (
            <button
              type="button"
              key={name}
              className={`gm-inbox-filter ${filter === name ? "active" : ""}`}
              onClick={() => setFilter(name)}
            >
              <Icon size={17} />
              <span>{name}</span>
              {name === "All" && connected && <small>{messages.length}</small>}
            </button>
          ))}

          <div className="gm-inbox-sidebar-note">
            <ShieldCheck size={17} />
            <span>Your email data is handled through your secure Gmail connection.</span>
          </div>
        </aside>

        <div className="gm-inbox-main">
          <div className="gm-inbox-list-header">
            <div>
              <strong>{filter} messages</strong>
              <small>
                {connected ? `${filteredMessages.length} loaded messages` : "Waiting for Gmail connection"}
              </small>
            </div>
            <span className="gm-inbox-count">
              {connected ? `${totalEstimate} available` : "Not connected"}
            </span>
          </div>

          {loading ? (
            <div className="gm-inbox-empty">
              <RefreshCw size={25} className="gm-inbox-spinning" />
              <h3>Loading your messages</h3>
              <p>Retrieving your Gmail conversations...</p>
            </div>
          ) : !connected ? (
            <div className="gm-inbox-empty">
              <div className="gm-inbox-empty-icon"><Inbox size={31} /></div>
              <h3>Your inbox is waiting</h3>
              <p>Connect your Gmail account to securely load your conversations.</p>
              <button type="button" className="gm-primary-button" onClick={onConnect}>
                <Link2 size={16} />
                Connect Gmail account
              </button>
            </div>
          ) : filteredMessages.length === 0 ? (
            <div className="gm-inbox-empty">
              <div className="gm-inbox-empty-icon"><MailOpen size={29} /></div>
              <h3>{search ? "No matching messages" : "No messages found"}</h3>
              <p>
                {search ? "Try another search term or change your filters." : "There are no messages to display in this mailbox view."}
              </p>
            </div>
          ) : (
            <div className="gm-inbox-message-list">
              {filteredMessages.map((message) => (
                <button
                  type="button"
                  key={message.id}
                  className={`gm-inbox-message ${message.unread ? "is-unread" : ""} ${selectedMessage?.id === message.id ? "is-selected" : ""}`}
                  onClick={() => {
                    setSelectedMessage(message);
                    setReplyNotice("");
                  }}
                  aria-pressed={selectedMessage?.id === message.id}
                >
                  <span className="gm-inbox-message-status">
                    {message.unread ? <Mail size={16} /> : <MailOpen size={16} />}
                  </span>
                  <span className="gm-inbox-message-content">
                    <strong>{message.sender}</strong>
                    <span className="gm-inbox-message-subject">{message.subject || "(No subject)"}</span>
                    <small>{cleanEmailText(message.snippet)}</small>
                  </span>
                  <span className="gm-inbox-message-meta">
                    {message.starred && <Star size={14} />}
                    <time>{formatDate(message.receivedAt)}</time>
                  </span>
                </button>
              ))}
            </div>
          )}

          {connected && nextPageToken && (
            <div className="gm-inbox-load-more">
              <button
                type="button"
                className="gm-primary-button"
                onClick={() => void loadMoreMessages()}
                disabled={loadingMore || loading}
              >
                {loadingMore ? (
                  <>
                    <Loader2 size={16} className="gm-inbox-spinning" />
                    Loading more messages...
                  </>
                ) : (
                  <>
                    <RefreshCw size={16} />
                    Load more messages
                  </>
                )}
              </button>
              <span>
                Showing {messages.length} of approximately {totalEstimate} messages
              </span>
            </div>
          )}

          {selectedMessage && connected && (
            <section className="gm-inbox-detail">
              <div className="gm-inbox-detail-header">
                <div>
                  <span className="eyebrow">MESSAGE DETAILS</span>
                  <h3>{selectedMessage.subject || "(No subject)"}</h3>
                </div>
                <button
                  type="button"
                  className="gm-inbox-filter-button"
                  onClick={() => setSelectedMessage(null)}
                  aria-label="Close message"
                >
                  <X size={16} />
                </button>
              </div>

              <div className="gm-inbox-detail-meta">
                <strong>{selectedMessage.sender}</strong>
                {selectedMessage.senderEmail && <span>{selectedMessage.senderEmail}</span>}
                <time>{formatDate(selectedMessage.receivedAt)}</time>
              </div>

              <div className="gm-inbox-detail-body gm-inbox-html">
  {selectedMessage.htmlBody?.trim() ? (
    <div
      dangerouslySetInnerHTML={{
        __html: DOMPurify.sanitize(selectedMessage.htmlBody, {
          USE_PROFILES: { html: true },
          FORBID_TAGS: [
            "script",
            "iframe",
            "object",
            "embed",
            "form",
            "input",
            "button",
            "video",
            "audio",
            "style",
            "link",
            "meta",
            "base",
          ],
        }),
      }}
    />
  ) : (
    formatEmailBody("", selectedMessage.body || selectedMessage.snippet) ||
    "The message body is not available in the loaded response."
  )}
</div>

              <div className="gm-inbox-detail-actions">
                <button
                  type="button"
                  className="gm-primary-button"
                  onClick={() => void createReplyDraft()}
                  disabled={replyLoading}
                >
                  {replyLoading ? <Loader2 size={16} className="gm-inbox-spinning" /> : <Sparkles size={16} />}
                  Create AI reply draft
                </button>
                <span>
                  <ShieldCheck size={14} />
                  Review the draft before requesting send approval.
                </span>
              </div>
            </section>
          )}


          <div className="gm-inbox-footer">
            <AlertCircle size={14} />
            Messages are retrieved directly from Gmail.
          </div>
        </div>
      </div>
    </section>
  );
}
