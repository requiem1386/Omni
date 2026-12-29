"use client";

import { useCallback, useEffect, useState } from "react";
import {
  Mail,
  ShieldCheck,
  LockKeyhole,
  RefreshCw,
  CheckCircle2,
  AlertCircle,
  KeyRound,
  Unplug,
  ExternalLink,
} from "lucide-react";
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

type OAuthStartResponse = {
  success: boolean;
  authorization_url: string;
  expires_in_seconds: number;
};

const permissions = [
  {
    title: "Read email messages",
    description: "Access messages to organize and analyze your inbox.",
  },
  {
    title: "Manage email drafts",
    description: "Create and update drafts and suggested replies.",
  },
  {
    title: "Send emails with approval",
    description: "Execute sending only through an explicitly approved operation.",
  },
];

export default function GmailConnections() {
  const [connections, setConnections] = useState<GmailConnection[]>([]);
  const [loading, setLoading] = useState(true);
  const [connecting, setConnecting] = useState(false);
  const [disconnecting, setDisconnecting] = useState<string | null>(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const loadConnections = useCallback(async () => {
    setLoading(true);
    setError("");

    try {
      const data = await api<ConnectionResponse>("/gmail/connections/");

      if (!data.success || !Array.isArray(data.connections)) {
        throw new Error("Could not load Gmail connections.");
      }

      setConnections(data.connections);
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Could not load Gmail connections.",
      );
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadConnections();
  }, [loadConnections]);

  const connectGmail = async () => {
    setConnecting(true);
    setError("");
    setNotice("");

    try {
      const data = await api<OAuthStartResponse>("/gmail/oauth/start/");

      if (!data.success || !data.authorization_url) {
        throw new Error("Could not start Google authorization.");
      }

      window.location.assign(data.authorization_url);
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Could not start Gmail connection.",
      );
      setConnecting(false);
    }
  };

  const disconnectGmail = async (connection: GmailConnection) => {
    const approved = window.confirm(
      `Disconnect ${connection.email} from OmniAI?`,
    );

    if (!approved) return;

    setDisconnecting(connection.id);
    setError("");
    setNotice("");

    try {
      await api(
        `/gmail/connections/${encodeURIComponent(connection.id)}/disconnect/`,
        { method: "POST" },
      );

      setNotice(`${connection.email} has been disconnected.`);
      await loadConnections();
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Could not disconnect this Gmail account.",
      );
    } finally {
      setDisconnecting(null);
    }
  };

  const activeConnections = connections.filter(
    (connection) => connection.status === "connected",
  );

  return (
    <div className="gmail-connections">
      <section className="gmail-connections-header">
        <div>
          <span className="gmail-eyebrow">ACCOUNT INTEGRATIONS</span>
          <h2>Gmail Connections</h2>
          <p>
            Connect your Google account to unlock real email workflows inside
            your Gmail Agent.
          </p>
        </div>

        <span
          className={`gmail-connections-status ${
            activeConnections.length > 0 ? "is-connected" : ""
          }`}
        >
          <span />
          {loading
            ? "Checking connection"
            : activeConnections.length > 0
              ? "Connected"
              : "Not connected"}
        </span>
      </section>

      {error && (
        <div className="gmail-connections-message is-error" role="alert">
          <AlertCircle size={17} />
          <span>{error}</span>
        </div>
      )}

      {notice && (
        <div className="gmail-connections-message is-success" role="status">
          <CheckCircle2 size={17} />
          <span>{notice}</span>
        </div>
      )}

      <section className="gmail-connections-account">
        <div className="gmail-connections-brand">
          <Mail size={27} />
        </div>

        <div className="gmail-connections-account-info">
          <span className="gmail-eyebrow">EMAIL PROVIDER</span>
          <h3>Google Gmail</h3>
          <p>
            {loading
              ? "Checking your connected accounts..."
              : activeConnections.length > 0
                ? `${activeConnections.length} active Gmail account${activeConnections.length > 1 ? "s" : ""} connected.`
                : "Connect your Gmail account to get started."}
          </p>
        </div>

        <button
          type="button"
          className="gm-primary-button gmail-connect-button"
          onClick={connectGmail}
          disabled={connecting || loading}
        >
          {connecting ? (
            <RefreshCw size={15} className="gmail-spin" />
          ) : (
            <ExternalLink size={15} />
          )}
          {connecting ? "Connecting..." : "Connect Gmail"}
        </button>
      </section>

      {connections.length > 0 && (
        <section className="gmail-connections-list">
          <div className="gmail-connections-section-heading">
            <div>
              <span className="gmail-eyebrow">CONNECTED ACCOUNTS</span>
              <h3>Your Gmail accounts</h3>
            </div>
            <button
              type="button"
              className="gmail-refresh-button"
              onClick={() => void loadConnections()}
              disabled={loading}
              aria-label="Refresh Gmail connections"
            >
              <RefreshCw size={16} className={loading ? "gmail-spin" : ""} />
            </button>
          </div>

          {connections.map((connection) => {
            const connected = connection.status === "connected";

            return (
              <div className="gmail-connection-row" key={connection.id}>
                <div className="gmail-connection-avatar">
                  <Mail size={19} />
                </div>

                <div className="gmail-connection-details">
                  <strong>{connection.email}</strong>
                  <span>
                    {connected ? "Active connection" : connection.status}
                  </span>
                </div>

                <span
                  className={`gmail-connection-state ${
                    connected ? "is-connected" : ""
                  }`}
                >
                  {connected ? "Connected" : connection.status}
                </span>

                <button
                  type="button"
                  className="gmail-disconnect-button"
                  onClick={() => void disconnectGmail(connection)}
                  disabled={disconnecting === connection.id}
                  aria-label={`Disconnect ${connection.email}`}
                >
                  {disconnecting === connection.id ? (
                    <RefreshCw size={15} className="gmail-spin" />
                  ) : (
                    <Unplug size={15} />
                  )}
                  Disconnect
                </button>
              </div>
            );
          })}
        </section>
      )}

      <section className="gmail-connections-permissions">
        <div className="gmail-connections-section-heading">
          <div>
            <span className="gmail-eyebrow">ACCESS CONTROL</span>
            <h3>Requested permissions</h3>
          </div>
          <ShieldCheck size={19} />
        </div>

        <div className="gmail-connections-permission-list">
          {permissions.map((permission) => (
            <div className="gmail-connections-permission" key={permission.title}>
              <div className="gmail-connections-check">
                <CheckCircle2 size={17} />
              </div>
              <div>
                <h4>{permission.title}</h4>
                <p>{permission.description}</p>
              </div>
            </div>
          ))}
        </div>

        <p className="gmail-connections-permission-note">
          Final access depends on the OAuth scopes configured in the backend
          and the permissions approved in your Google account.
        </p>
      </section>

      <section className="gmail-connections-security">
        <div className="gmail-connections-security-icon">
          <LockKeyhole size={21} />
        </div>
        <div>
          <h3>Security and privacy</h3>
          <p>
            Google OAuth handles account authorization. Your password is never
            requested or stored by OmniAI. You can revoke access from your
            Google account at any time.
          </p>
        </div>
      </section>

      <section className="gmail-connections-setup">
        <div className="gmail-connections-section-heading">
          <div>
            <span className="gmail-eyebrow">SETUP CHECKLIST</span>
            <h3>Connection requirements</h3>
          </div>
          <KeyRound size={19} />
        </div>

        <div className="gmail-connections-setup-item">
          <span>01</span>
          <div>
            <h4>Google OAuth configuration</h4>
            <p>OAuth client credentials and redirect URI must be configured.</p>
          </div>
        </div>

        <div className="gmail-connections-setup-item">
          <span>02</span>
          <div>
            <h4>Backend authorization</h4>
            <p>Authorization requests require an authenticated OmniAI session.</p>
          </div>
        </div>

        <div className="gmail-connections-setup-item">
          <span>03</span>
          <div>
            <h4>Account synchronization</h4>
            <p>Messages are synchronized after successful Google authorization.</p>
          </div>
        </div>
      </section>

      <div className="gmail-connections-footer">
        <RefreshCw size={14} />
        <span>
          {loading
            ? "Refreshing connection status..."
            : "Connection status is retrieved directly from the OmniAI backend."}
        </span>
      </div>
    </div>
  );
}
