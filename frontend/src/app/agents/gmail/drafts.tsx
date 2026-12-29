"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import {
  FileEdit, Plus, Search, Send, ShieldCheck, Trash2,
  Edit3, Save, Mail, X, Loader2, LockKeyhole,
} from "lucide-react";
import { api } from "@/lib/api";

type Connection = {
  id: string;
  email: string;
  status: string;
};

type ApiDraft = {
  id: string;
  status: string;
  source_message_id?: string;
  payload?: {
    to?: string[];
    cc?: string[];
    bcc?: string[];
    subject?: string;
    body?: string;
  };
  created_at: string;
  updated_at: string;
};

type Draft = {
  id: string;
  recipient: string;
  subject: string;
  body: string;
  status: string;
  createdAt: string;
  updatedAt: string;
};

type ConnectionsResponse = {
  success: boolean;
  connections: Connection[];
};

type DraftListResponse = {
  success: boolean;
  drafts: ApiDraft[];
};

type DraftResponse = {
  success: boolean;
  draft: ApiDraft;
};

type SendRequestResponse = {
  success: boolean;
  confirmation_id?: string;
  expires_at?: string;
  detail?: string;
};

function mapDraft(item: ApiDraft): Draft {
  const payload = item.payload ?? {};
  return {
    id: item.id,
    recipient: (payload.to ?? []).join(", "),
    subject: payload.subject ?? "",
    body: payload.body ?? "",
    status: item.status,
    createdAt: item.created_at,
    updatedAt: item.updated_at,
  };
}

export default function GmailDrafts() {
  const [drafts, setDrafts] = useState<Draft[]>([]);
  const [connectionId, setConnectionId] = useState("");
  const [connectionEmail, setConnectionEmail] = useState("");
  const [search, setSearch] = useState("");
  const [showEditor, setShowEditor] = useState(false);
  const [activeDraftId, setActiveDraftId] = useState<string | null>(null);
  const [recipient, setRecipient] = useState("");
  const [subject, setSubject] = useState("");
  const [body, setBody] = useState("");
  const [loaded, setLoaded] = useState(false);
  const [saving, setSaving] = useState(false);
  const [sendingRequest, setSendingRequest] = useState(false);
  const [saveMessage, setSaveMessage] = useState("");
  const [error, setError] = useState("");

  const loadDrafts = useCallback(async (id: string) => {
    const result = await api<DraftListResponse>(
      `/gmail/drafts/?connection_id=${encodeURIComponent(id)}&limit=50`
    );

    const metadata = result.drafts ?? [];
    const details = await Promise.all(
      metadata.map(async (item) => {
        try {
          const detail = await api<DraftResponse>(
            `/gmail/drafts/${encodeURIComponent(item.id)}/`
          );
          return mapDraft(detail.draft);
        } catch {
          return mapDraft(item);
        }
      })
    );

    setDrafts(details);
  }, []);

  const initialize = useCallback(async () => {
    setLoaded(false);
    setError("");

    try {
      const result = await api<ConnectionsResponse>("/gmail/connections/");
      const connected = (result.connections ?? []).find(
        (item) => item.status === "connected"
      );

      if (!connected) {
        setConnectionId("");
        setConnectionEmail("");
        setDrafts([]);
        return;
      }

      setConnectionId(connected.id);
      setConnectionEmail(connected.email);
      await loadDrafts(connected.id);
    } catch {
      setError("Could not load your Gmail drafts. Please try again.");
    } finally {
      setLoaded(true);
    }
  }, [loadDrafts]);

  useEffect(() => {
    void initialize();
  }, [initialize]);

  function resetEditor() {
    setActiveDraftId(null);
    setRecipient("");
    setSubject("");
    setBody("");
    setSaveMessage("");
  }

  function openEditor() {
    resetEditor();
    setError("");
    setShowEditor(true);
  }

  function openDraft(draft: Draft) {
    setActiveDraftId(draft.id);
    setRecipient(draft.recipient);
    setSubject(draft.subject);
    setBody(draft.body);
    setSaveMessage("");
    setError("");
    setShowEditor(true);
  }

  async function saveDraft(): Promise<Draft | null> {
    if (!connectionId) {
      setError("Connect a Gmail account before saving drafts.");
      return null;
    }

    if (!recipient.trim() || !body.trim()) {
      setError("A recipient and message body are required.");
      return null;
    }

    const payload = {
      to: recipient.split(",").map((value) => value.trim()).filter(Boolean),
      subject: subject.trim(),
      body,
    };

    setSaving(true);
    setError("");
    setSaveMessage("");

    try {
      let result: DraftResponse;

      if (activeDraftId) {
        result = await api<DraftResponse>(
          `/gmail/drafts/${encodeURIComponent(activeDraftId)}/`,
          {
            method: "PATCH",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ payload }),
          }
        );
      } else {
        result = await api<DraftResponse>("/gmail/drafts/", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            connection_id: connectionId,
            payload,
          }),
        });
      }

      const saved = mapDraft(result.draft);
      setActiveDraftId(saved.id);
      await loadDrafts(connectionId);
      setSaveMessage("Draft saved securely to your Gmail workspace.");
      return saved;
    } catch {
      setError("Draft could not be saved. Please try again.");
      return null;
    } finally {
      setSaving(false);
    }
  }

  async function closeEditor() {
    if (recipient.trim() || subject.trim() || body.trim()) {
      const saved = await saveDraft();
      if (!saved) return;
    }

    setShowEditor(false);
    resetEditor();
  }

  async function deleteDraft(id: string) {
    const confirmed = window.confirm(
      "Delete this draft? This action cannot be undone."
    );
    if (!confirmed) return;

    setError("");
    try {
      await api(`/gmail/drafts/${encodeURIComponent(id)}/`, {
        method: "DELETE",
      });

      setDrafts((current) => current.filter((draft) => draft.id !== id));

      if (activeDraftId === id) {
        setShowEditor(false);
        resetEditor();
      }
    } catch {
      setError("Could not delete this draft.");
    }
  }

  async function requestSendConfirmation() {
    let draftId = activeDraftId;

    if (!draftId) {
      const saved = await saveDraft();
      if (!saved) return;
      draftId = saved.id;
    } else {
      const saved = await saveDraft();
      if (!saved) return;
      draftId = saved.id;
    }

    setSendingRequest(true);
    setError("");
    setSaveMessage("");

    try {
      const result = await api<SendRequestResponse>(
        `/gmail/drafts/${encodeURIComponent(draftId)}/send/request/`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({}),
        }
      );

      setSaveMessage(
        result.confirmation_id
          ? `Approval requested. Confirmation ID: ${result.confirmation_id}. Review it in Tools & approvals. No email has been sent yet.`
          : "Approval requested. Review the pending operation in Tools & approvals. No email has been sent yet."
      );

      await loadDrafts(connectionId);
    } catch {
      setError("Could not request send approval. Your draft remains saved.");
    } finally {
      setSendingRequest(false);
    }
  }

  const filteredDrafts = useMemo(() => {
    const query = search.trim().toLowerCase();
    if (!query) return drafts;

    return drafts.filter((draft) =>
      [draft.recipient, draft.subject, draft.body, draft.status]
        .some((value) => value.toLowerCase().includes(query))
    );
  }, [drafts, search]);

  function formatDate(value: string) {
    const date = new Date(value);
    if (Number.isNaN(date.getTime())) return "Recently";
    return date.toLocaleDateString(undefined, {
      month: "short",
      day: "numeric",
      year: "numeric",
    });
  }

  return (
    <div className="gmail-drafts">
      <section className="gmail-drafts-header">
        <div>
          <span className="gmail-eyebrow">EMAIL COMPOSITION</span>
          <h2>Drafts & Replies</h2>
          <p>Create, manage and prepare email drafts with OmniAI.</p>
          {connectionEmail && (
            <span className="gmail-drafts-account">
              <Mail size={13} /> {connectionEmail}
            </span>
          )}
        </div>

        <button
          className="gmail-drafts-primary"
          onClick={openEditor}
          disabled={!connectionId}
        >
          <Plus size={17} />
          New draft
        </button>
      </section>

      {error && (
        <div className="gmail-drafts-notice gmail-drafts-error" role="alert">
          {error}
        </div>
      )}

      {saveMessage && (
        <div className="gmail-drafts-notice" role="status">
          {saveMessage}
        </div>
      )}

      <section className="gmail-drafts-toolbar">
        <div className="gmail-drafts-search">
          <Search size={17} />
          <input
            value={search}
            onChange={(event) => setSearch(event.target.value)}
            placeholder="Search drafts..."
            aria-label="Search drafts"
          />
        </div>
        <span className="gmail-drafts-count">
          {drafts.length} {drafts.length === 1 ? "draft" : "drafts"}
        </span>
      </section>

      {!loaded ? (
        <section className="gmail-drafts-empty">
          <Loader2 size={22} />
          <p>Loading your Gmail drafts...</p>
        </section>
      ) : !connectionId ? (
        <section className="gmail-drafts-empty">
          <div className="gmail-drafts-empty-icon">
            <LockKeyhole size={27} />
          </div>
          <h3>Gmail connection required</h3>
          <p>Connect your Gmail account to create and manage server-side drafts.</p>
        </section>
      ) : filteredDrafts.length === 0 ? (
        <section className="gmail-drafts-empty">
          <div className="gmail-drafts-empty-icon">
            <FileEdit size={27} />
          </div>
          <h3>{search ? "No matching drafts" : "No drafts available yet"}</h3>
          <p>
            {search
              ? "Try another search term."
              : "Create your first draft. It will be securely stored by OmniAI."}
          </p>
          {!search && (
            <button className="gmail-drafts-secondary" onClick={openEditor}>
              <Plus size={16} />
              Compose a draft
            </button>
          )}
        </section>
      ) : (
        <section className="gmail-drafts-list">
          {filteredDrafts.map((draft) => (
            <article className="gmail-draft-card" key={draft.id}>
              <button
                type="button"
                className="gmail-draft-card-main"
                onClick={() => openDraft(draft)}
              >
                <div className="gmail-draft-card-icon">
                  <Mail size={18} />
                </div>
                <div className="gmail-draft-card-content">
                  <h3>{draft.subject || "No subject"}</h3>
                  <p>{draft.recipient || "No recipient"}</p>
                  <span>
                    {draft.body.slice(0, 130) || "No message content"}
                    {draft.body.length > 130 ? "..." : ""}
                  </span>
                </div>
                <time>{formatDate(draft.updatedAt)}</time>
              </button>

              <div className="gmail-draft-card-actions">
                <button
                  type="button"
                  onClick={() => openDraft(draft)}
                  aria-label="Edit draft"
                  title="Edit draft"
                >
                  <Edit3 size={15} />
                </button>
                <button
                  type="button"
                  onClick={() => void deleteDraft(draft.id)}
                  aria-label="Delete draft"
                  title="Delete draft"
                >
                  <Trash2 size={15} />
                </button>
              </div>
            </article>
          ))}
        </section>
      )}

      <section className="gmail-drafts-safety">
        <div className="gmail-drafts-safety-icon">
          <ShieldCheck size={19} />
        </div>
        <div>
          <h3>You stay in control</h3>
          <p>
            Drafts are saved through the backend. Sending requires a separate
            approval and an approved operation. Saving never sends an email.
          </p>
        </div>
      </section>

      {showEditor && (
        <div className="gmail-drafts-modal-backdrop">
          <section
            className="gmail-drafts-editor"
            role="dialog"
            aria-modal="true"
            aria-labelledby="gmail-drafts-editor-title"
          >
            <div className="gmail-drafts-editor-header">
              <div>
                <span className="gmail-eyebrow">COMPOSE MESSAGE</span>
                <h3 id="gmail-drafts-editor-title">
                  {activeDraftId ? "Edit email draft" : "New email draft"}
                </h3>
              </div>
              <button
                type="button"
                onClick={() => void closeEditor()}
                aria-label="Close editor"
                title="Close"
              >
                <X size={19} />
              </button>
            </div>

            <div className="gmail-drafts-editor-fields">
              <label>
                To
                <input
                  value={recipient}
                  onChange={(event) => setRecipient(event.target.value)}
                  placeholder="name@example.com"
                  type="text"
                />
              </label>

              <label>
                Subject
                <input
                  value={subject}
                  onChange={(event) => setSubject(event.target.value)}
                  placeholder="Email subject"
                />
              </label>

              <label>
                Message
                <textarea
                  value={body}
                  onChange={(event) => setBody(event.target.value)}
                  placeholder="Write your email..."
                  rows={10}
                />
              </label>
            </div>

            {error && (
              <p className="gmail-drafts-editor-error" role="alert">{error}</p>
            )}
            {saveMessage && (
              <p className="gmail-drafts-editor-message" role="status">{saveMessage}</p>
            )}

            <div className="gmail-drafts-editor-actions">
              <button
                type="button"
                className="gmail-drafts-secondary"
                onClick={() => void closeEditor()}
                disabled={saving || sendingRequest}
              >
                Close
              </button>

              <button
                type="button"
                className="gmail-drafts-secondary"
                onClick={() => void saveDraft()}
                disabled={saving || sendingRequest}
              >
                {saving ? <Loader2 size={16} className="animate-spin" /> : <Save size={16} />}
                Save draft
              </button>

              <button
                type="button"
                className="gmail-drafts-primary"
                onClick={() => void requestSendConfirmation()}
                disabled={saving || sendingRequest || !recipient.trim() || !body.trim()}
              >
                {sendingRequest
                  ? <Loader2 size={16} className="animate-spin" />
                  : <Send size={16} />}
                Request approval
              </button>
            </div>
          </section>
        </div>
      )}
    </div>
  );
}
