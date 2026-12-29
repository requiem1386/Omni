"use client";

import { useCallback, useEffect, useState } from "react";
import GmailAutomationSettings from "./automation-settings";
import GmailConnections from "./connections";
import GmailActivityLog from "./activity-log";
import GmailDrafts from "./drafts";
import GmailAIAnalysis from "./ai-analysis";
import Link from "next/link";
import {
  ArrowLeft,
  Inbox,
  BrainCircuit,
  FileText,
  Activity,
  Settings,
  Link2,
  ShieldCheck,
  Sparkles,
  RefreshCw,
  Send,
  AlertCircle,
  LockKeyhole,
  ChevronRight,
  CheckCircle2,
} from "lucide-react";
import { WorkspaceShell } from "@/components/workspace-shell";
import GmailInbox from "./inbox";
import { api } from "@/lib/api";

type GmailConnection = {
  id: string;
  email: string;
  status: string;
  connected_at: string;
  updated_at: string;
};

type ConnectionResponse = {
  success: boolean;
  count: number;
  connections: GmailConnection[];
};

const sections = [
  { name: "Overview", icon: BrainCircuit },
  { name: "Inbox", icon: Inbox },
  { name: "AI Analysis", icon: Sparkles },
  { name: "Drafts & Replies", icon: FileText },
  { name: "Activity Log", icon: Activity },
  { name: "Connections", icon: Link2 },
  { name: "Automation Settings", icon: Settings },
];

function GmailMark() {
  return (
    <svg viewBox="0 0 48 36" width="38" height="30" fill="none" aria-label="Gmail">
      <path d="M3 33V5.5C3 2.7 6.2 1.2 8.4 2.9L24 15.2 39.6 2.9C41.8 1.2 45 2.7 45 5.5V33"
        stroke="#EA4335" strokeWidth="5" strokeLinecap="round" strokeLinejoin="round" />
      <path d="M3 8V33" stroke="#4285F4" strokeWidth="5" strokeLinecap="round" />
      <path d="M45 8V33" stroke="#34A853" strokeWidth="5" strokeLinecap="round" />
      <path d="M3 33H45" stroke="#FBBC04" strokeWidth="5" strokeLinecap="round" />
    </svg>
  );
}

export default function GmailWorkspacePage() {
  const [activeSection, setActiveSection] = useState("Overview");
  const [connections, setConnections] = useState<GmailConnection[]>([]);
  const [connectionLoading, setConnectionLoading] = useState(true);
  const [connectionError, setConnectionError] = useState("");
  const [oauthNotice, setOauthNotice] = useState("");

  const loadConnections = useCallback(async () => {
    setConnectionLoading(true);
    setConnectionError("");

    try {
      const data = await api<ConnectionResponse>("/gmail/connections/");

      if (!data.success || !Array.isArray(data.connections)) {
        throw new Error("Could not retrieve Gmail connection status.");
      }

      setConnections(data.connections);
    } catch (error) {
      setConnectionError(
        error instanceof Error
          ? error.message
          : "Could not retrieve Gmail connection status.",
      );
    } finally {
      setConnectionLoading(false);
    }
  }, []);

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const oauthResult = params.get("gmail_oauth");

    if (oauthResult === "success") {
      setOauthNotice(
        "Google authorization succeeded. Your Gmail account has been connected.",
      );
      setActiveSection("Connections");
      window.history.replaceState({}, "", window.location.pathname);
    } else if (oauthResult === "error") {
      setOauthNotice(
        "Google authorization could not be completed. Please try connecting again.",
      );
      setActiveSection("Connections");
      window.history.replaceState({}, "", window.location.pathname);
    }

    void loadConnections();
  }, [loadConnections]);

  const activeConnections = connections.filter(
    (connection) => connection.status === "connected",
  );
  const isConnected = activeConnections.length > 0;
  const primaryEmail = activeConnections[0]?.email;

  return (
    <WorkspaceShell
      title="Gmail Workspace"
      subtitle="Understand your inbox, prepare replies, and manage email workflows with AI."
    >
      <div className="gm-workspace">
        <Link href="/agents" className="gm-back-link">
          <ArrowLeft size={16} />
          Back to all agents
        </Link>

        <section className="gm-hero">
          <div className="gm-hero-brand">
            <div className="gm-logo-wrap"><GmailMark /></div>
            <div>
              <span className="eyebrow">GMAIL AGENT · 05</span>
              <h2>Gmail <em>Workspace</em></h2>
              <p>Your intelligent command center for email and communication workflows.</p>
              {isConnected && primaryEmail && (
                <span className="gm-connected-email">{primaryEmail}</span>
              )}
            </div>
          </div>

          <div className={`gm-connection-status ${isConnected ? "is-connected" : ""}`}>
            <span className="gm-status-dot" />
            {connectionLoading
              ? "Checking connection..."
              : connectionError
                ? "Status unavailable"
                : isConnected
                  ? "Connected"
                  : "Not connected"}
          </div>
        </section>

        {oauthNotice && (
          <div
            className={`gm-oauth-notice ${oauthNotice.includes("succeeded") ? "is-success" : "is-error"}`}
            role="status"
          >
            {oauthNotice.includes("succeeded")
              ? <CheckCircle2 size={17} />
              : <AlertCircle size={17} />}
            <span>{oauthNotice}</span>
            <button
              type="button"
              onClick={() => setOauthNotice("")}
              aria-label="Dismiss notification"
            >
              ×
            </button>
          </div>
        )}

        {connectionError && (
          <div className="gm-oauth-notice is-error" role="alert">
            <AlertCircle size={17} />
            <span>{connectionError}</span>
            <button type="button" onClick={() => void loadConnections()}>
              Retry
            </button>
          </div>
        )}

        <nav className="gm-section-nav" aria-label="Gmail workspace sections">
          {sections.map((section) => {
            const Icon = section.icon;

            return (
              <button
                type="button"
                key={section.name}
                className={`gm-nav-item ${activeSection === section.name ? "active" : ""}`}
                onClick={() => setActiveSection(section.name)}
              >
                <Icon size={17} />
                <span>{section.name}</span>
              </button>
            );
          })}
        </nav>

        {activeSection === "Overview" && (
          <>
            <div className="gm-welcome-row">
              <div>
                <span className="eyebrow">WORKSPACE OVERVIEW</span>
                <h3>
                  {isConnected
                    ? "Your Gmail workspace is connected"
                    : "Your inbox, intelligently managed"}
                </h3>
                <p>
                  {isConnected
                    ? `OmniAI is connected to ${primaryEmail}. Open your inbox to work with your email.`
                    : "Connect your Gmail account to organize messages, discover priorities, and prepare thoughtful replies."}
                </p>
              </div>
              <button
                type="button"
                className="gm-primary-button"
                onClick={() => setActiveSection("Connections")}
              >
                <Link2 size={16} />
                {isConnected ? "Manage connection" : "Connect Gmail"}
              </button>
            </div>

            <div className="gm-stat-grid">
              {[
                ["Inbox messages", "—", isConnected ? "Open Inbox to load messages" : "Available after connection"],
                ["Priority emails", "—", "AI classification"],
                ["Pending replies", "—", "Messages needing attention"],
                ["Saved drafts", "—", "Your email drafts"],
              ].map(([label, value, hint]) => (
                <article className="gm-stat-card" key={label}>
                  <span>{label}</span>
                  <strong>{value}</strong>
                  <small>{hint}</small>
                </article>
              ))}
            </div>

            <div className="gm-content-grid">
              <article className="gm-panel gm-quick-panel">
                <div className="gm-panel-heading">
                  <div>
                    <span className="eyebrow">EMAIL MANAGEMENT</span>
                    <h3>Workspace tools</h3>
                  </div>
                  <Sparkles size={20} />
                </div>

                {[
                  {
                    name: "Inbox",
                    description: "Browse and organize your email conversations",
                    icon: Inbox,
                  },
                  {
                    name: "AI Analysis",
                    description: "Identify priorities, tasks, and important dates",
                    icon: BrainCircuit,
                  },
                  {
                    name: "Drafts & Replies",
                    description: "Prepare responses with AI assistance",
                    icon: FileText,
                  },
                ].map((item) => {
                  const Icon = item.icon;

                  return (
                    <button
                      type="button"
                      className="gm-action-row"
                      key={item.name}
                      onClick={() => setActiveSection(item.name)}
                    >
                      <span className="gm-action-icon"><Icon size={19} /></span>
                      <span>
                        <strong>{item.name}</strong>
                        <small>{item.description}</small>
                      </span>
                      <ChevronRight size={17} />
                    </button>
                  );
                })}
              </article>

              <article className="gm-panel gm-security-panel">
                <div className="gm-panel-heading">
                  <div>
                    <span className="eyebrow">PRIVACY & CONTROL</span>
                    <h3>Your email stays under your control</h3>
                  </div>
                  <ShieldCheck size={21} />
                </div>

                <div className="gm-security-item">
                  <LockKeyhole size={18} />
                  <div>
                    <strong>Secure account connection</strong>
                    <small>Google OAuth securely authorizes account access.</small>
                  </div>
                </div>

                <div className="gm-security-item">
                  <Send size={18} />
                  <div>
                    <strong>Human approval for sending</strong>
                    <small>Emails require your explicit confirmation before sending.</small>
                  </div>
                </div>

                <div className="gm-security-item">
                  <Settings size={18} />
                  <div>
                    <strong>Configurable automation</strong>
                    <small>Choose which tasks OmniAI may perform.</small>
                  </div>
                </div>

                <button
                  type="button"
                  className="gm-secondary-button"
                  onClick={() => setActiveSection("Automation Settings")}
                >
                  Review automation controls
                  <ChevronRight size={16} />
                </button>
              </article>
            </div>

            <div className="gm-bottom-notice">
              <RefreshCw size={16} />
              <span>
                {connectionLoading
                  ? "Checking Gmail connection with the OmniAI backend..."
                  : isConnected
                    ? `Gmail is connected${primaryEmail ? ` as ${primaryEmail}` : ""}. Message statistics will be available when the inbox data is loaded.`
                    : "Gmail is not connected. Connect an account to begin using live email features."}
              </span>
            </div>
          </>
        )}

        {activeSection === "Inbox" && (
          <GmailInbox onConnect={() => setActiveSection("Connections")} />
        )}

        {activeSection === "AI Analysis" && <GmailAIAnalysis />}

        {activeSection === "Drafts & Replies" && <GmailDrafts />}

        {activeSection === "Activity Log" && <GmailActivityLog />}

        {activeSection === "Connections" && <GmailConnections />}

        {activeSection === "Automation Settings" && <GmailAutomationSettings />}
      </div>
    </WorkspaceShell>
  );
}
