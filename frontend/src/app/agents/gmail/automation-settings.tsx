"use client";

import { useEffect, useState } from "react";
import {
  Settings2,
  BrainCircuit,
  Bell,
  ShieldCheck,
  AlertTriangle,
  LockKeyhole,
  Save,
  Zap,
} from "lucide-react";

type Preference = {
  id: string;
  title: string;
  description: string;
  enabled: boolean;
};

const DEFAULT_PREFERENCES: Preference[] = [
  {
    id: "analysis",
    title: "Automatic email analysis",
    description: "Analyze synchronized emails for priority, urgency, and action items.",
    enabled: true,
  },
  {
    id: "classification",
    title: "Smart email classification",
    description: "Organize messages into useful categories based on their content.",
    enabled: true,
  },
  {
    id: "notifications",
    title: "Important email notifications",
    description: "Notify you when an important or urgent message needs attention.",
    enabled: true,
  },
  {
    id: "reply_suggestions",
    title: "AI reply suggestions",
    description: "Prepare suggested replies for messages that need a response.",
    enabled: true,
  },
  {
    id: "autonomous_mode",
    title: "Autonomous email mode",
    description: "Future option for user-configured autonomous workflows. Not available yet.",
    enabled: false,
  },
];

const STORAGE_KEY = "omniai_gmail_preferences";

export default function GmailAutomationSettings() {
  const [preferences, setPreferences] = useState<Preference[]>(DEFAULT_PREFERENCES);
  const [loaded, setLoaded] = useState(false);
  const [saved, setSaved] = useState(false);

  useEffect(() => {
    try {
      const stored = localStorage.getItem(STORAGE_KEY);

      if (stored) {
        const parsed = JSON.parse(stored);
        const storedPreferences = Array.isArray(parsed.preferences)
          ? parsed.preferences
          : [];

        setPreferences(
          DEFAULT_PREFERENCES.map((defaultItem) => {
            const storedItem = storedPreferences.find(
              (item: Preference) => item.id === defaultItem.id
            );

            if (defaultItem.id === "autonomous_mode") {
              return { ...defaultItem, enabled: false };
            }

            return storedItem && typeof storedItem.enabled === "boolean"
              ? { ...defaultItem, enabled: storedItem.enabled }
              : defaultItem;
          })
        );
      }
    } catch {
      setPreferences(DEFAULT_PREFERENCES);
    } finally {
      setLoaded(true);
    }
  }, []);

  function updatePreference(id: string, enabled: boolean) {
    setPreferences((current) =>
      current.map((item) =>
        item.id === id ? { ...item, enabled } : item
      )
    );
    setSaved(false);
  }

  function savePreferences() {
    try {
      localStorage.setItem(
        STORAGE_KEY,
        JSON.stringify({
          preferences: preferences.map((item) =>
            item.id === "autonomous_mode"
              ? { ...item, enabled: false }
              : item
          ),
          approvalRequired: true,
        })
      );
      setSaved(true);
    } catch {
      setSaved(false);
    }
  }

  return (
    <div className="gmail-automation">
      <section className="gmail-automation-header">
        <div>
          <span className="gmail-eyebrow">PERSONALIZED WORKFLOWS</span>
          <h2>Automation Settings</h2>
          <p>
            Configure how OmniAI analyzes, organizes, and assists with your
            Gmail workflow.
          </p>
        </div>
        <div className="gmail-automation-header-icon">
          <Settings2 size={23} />
        </div>
      </section>

      <section className="gmail-automation-group">
        <div className="gmail-automation-group-heading">
          <BrainCircuit size={19} />
          <div>
            <h3>AI assistance</h3>
            <p>Choose which email assistance features you want to use.</p>
          </div>
        </div>

        <div className="gmail-automation-options">
          {preferences.filter((item) => item.id !== "autonomous_mode").map((item) => (
            <div className="gmail-automation-option" key={item.id}>
              <div>
                <h4>{item.title}</h4>
                <p>{item.description}</p>
              </div>
              <button
                type="button"
                role="switch"
                aria-checked={item.enabled}
                className={`gmail-automation-switch ${item.enabled ? "is-on" : ""}`}
                onClick={() => updatePreference(item.id, !item.enabled)}
                aria-label={`${item.title}: ${item.enabled ? "enabled" : "disabled"}`}
                disabled={!loaded}
              >
                <span />
              </button>
            </div>
          ))}
        </div>
      </section>

      <section className="gmail-automation-group">
        <div className="gmail-automation-group-heading">
          <Zap size={19} />
          <div>
            <h3>Autonomous mode</h3>
            <p>Advanced automation with explicit user-defined boundaries.</p>
          </div>
        </div>

        <div className="gmail-automation-autonomous">
          <div className="gmail-automation-autonomous-top">
            <div>
              <span className="gmail-automation-coming-soon">NOT AVAILABLE YET</span>
              <h4>Autonomous email workflows</h4>
            </div>
            <button
              type="button"
              role="switch"
              aria-checked={false}
              className="gmail-automation-switch"
              disabled
              aria-label="Autonomous email mode unavailable"
            >
              <span />
            </button>
          </div>
          <p>
            Future versions may support user-configured workflows with
            restricted permissions, activity tracking, and configurable limits.
            Autonomous sending is not currently supported.
          </p>
        </div>
      </section>

      <section className="gmail-automation-group">
        <div className="gmail-automation-group-heading">
          <ShieldCheck size={19} />
          <div>
            <h3>Approval & safety</h3>
            <p>Your account remains under your control.</p>
          </div>
        </div>

        <div className="gmail-automation-safety">
          <div className="gmail-automation-safety-icon">
            <LockKeyhole size={20} />
          </div>
          <div className="gmail-automation-safety-content">
            <h4>Require approval before sending</h4>
            <p>
              Every outgoing email must be explicitly reviewed and approved
              before the backend can execute the send operation.
            </p>
            <span className="gmail-automation-mandatory">
              <ShieldCheck size={13} />
              Mandatory · Cannot be disabled
            </span>
          </div>
        </div>

        <div className="gmail-automation-warning">
          <AlertTriangle size={17} />
          <p>
            These preferences currently affect this browser only. Backend
            enforcement and real automation controls will be implemented
            during the integration phase.
          </p>
        </div>
      </section>

      <section className="gmail-automation-group gmail-automation-storage">
        <div className="gmail-automation-group-heading">
          <Bell size={19} />
          <div>
            <h3>Configuration</h3>
            <p>Save your current local preferences.</p>
          </div>
        </div>

        <button
          type="button"
          className="gmail-automation-save"
          onClick={savePreferences}
          disabled={!loaded}
        >
          <Save size={16} />
          Save preferences
        </button>

        {saved && (
          <span className="gmail-automation-saved">
            Preferences saved in this browser.
          </span>
        )}
      </section>
    </div>
  );
}
