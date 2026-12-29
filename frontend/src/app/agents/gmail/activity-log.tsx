"use client";

import { useMemo, useState } from "react";
import {
  Activity,
  History,
  ShieldCheck,
  Mail,
  FileEdit,
  Send,
  RefreshCw,
  Clock3,
  LockKeyhole,
  Search,
  Filter,
  CheckCircle2,
  XCircle,
  AlertCircle,
  Bot,
  User,
  ChevronDown,
} from "lucide-react";

export type GmailActivityEvent = {
  id: string;
  type: "sync" | "draft" | "send" | "analysis" | "connection" | "other";
  title: string;
  description: string;
  timestamp: string;
  status: "success" | "pending" | "failed" | "info";
  actor: "ai" | "user" | "system";
  approved?: boolean;
};

type ActivityFilter =
  | "all"
  | "sync"
  | "draft"
  | "send"
  | "analysis"
  | "connection"
  | "other";

type GmailActivityLogProps = {
  events?: GmailActivityEvent[];
  loading?: boolean;
  error?: string | null;
  onRefresh?: () => void;
};

const activityTypes = [
  {
    type: "sync",
    icon: Mail,
    title: "Email synchronization",
    description: "Mailbox synchronization and message retrieval events.",
  },
  {
    type: "draft",
    icon: FileEdit,
    title: "Draft activity",
    description: "Created, updated, and deleted Gmail drafts.",
  },
  {
    type: "send",
    icon: Send,
    title: "Email sending",
    description: "Approval requests and verified sending outcomes.",
  },
  {
    type: "analysis",
    icon: RefreshCw,
    title: "AI processing",
    description: "Email analysis, classification, and task extraction.",
  },
];

const filterOptions: { value: ActivityFilter; label: string }[] = [
  { value: "all", label: "All activity" },
  { value: "sync", label: "Synchronization" },
  { value: "draft", label: "Drafts" },
  { value: "send", label: "Sending" },
  { value: "analysis", label: "AI processing" },
  { value: "connection", label: "Connections" },
  { value: "other", label: "Other" },
];

function formatDate(value: string) {
  const date = new Date(value);

  if (Number.isNaN(date.getTime())) return "Unknown date";

  return date.toLocaleString(undefined, {
    month: "short",
    day: "numeric",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

function StatusIcon({ status }: { status: GmailActivityEvent["status"] }) {
  if (status === "success") return <CheckCircle2 size={15} />;
  if (status === "failed") return <XCircle size={15} />;
  if (status === "pending") return <Clock3 size={15} />;
  return <AlertCircle size={15} />;
}

export default function GmailActivityLog({
  events = [],
  loading = false,
  error = null,
  onRefresh,
}: GmailActivityLogProps) {
  const [filter, setFilter] = useState<ActivityFilter>("all");
  const [search, setSearch] = useState("");
  const [showFilters, setShowFilters] = useState(false);

  const filteredEvents = useMemo(() => {
    const query = search.trim().toLowerCase();

    return events
      .filter((event) => {
        const matchesFilter = filter === "all" || event.type === filter;
        const searchable = [
          event.title,
          event.description,
          event.actor,
          event.status,
          event.type,
        ]
          .join(" ")
          .toLowerCase();

        return matchesFilter && (!query || searchable.includes(query));
      })
      .sort(
        (a, b) =>
          new Date(b.timestamp).getTime() -
          new Date(a.timestamp).getTime()
      );
  }, [events, filter, search]);

  const successfulCount = events.filter(
    (event) => event.status === "success"
  ).length;

  const pendingCount = events.filter(
    (event) => event.status === "pending"
  ).length;

  const failedCount = events.filter(
    (event) => event.status === "failed"
  ).length;

  return (
    <div className="gmail-activity">
      <section className="gmail-activity-header">
        <div>
          <span className="gmail-eyebrow">TRANSPARENCY & AUDIT</span>
          <h2>Activity Log</h2>
          <p>
            Review Gmail-related operations, AI processing, and account activity
            in one place.
          </p>
        </div>
        <span className="gmail-activity-live">
          <span />
          {loading ? "Updating" : events.length ? "Activity available" : "Awaiting events"}
        </span>
      </section>

      {events.length > 0 && (
        <section className="gmail-activity-stats">
          <div>
            <CheckCircle2 size={17} />
            <span>Successful</span>
            <strong>{successfulCount}</strong>
          </div>
          <div>
            <Clock3 size={17} />
            <span>Pending</span>
            <strong>{pendingCount}</strong>
          </div>
          <div>
            <XCircle size={17} />
            <span>Failed</span>
            <strong>{failedCount}</strong>
          </div>
        </section>
      )}

      <section className="gmail-activity-toolbar">
        <div className="gmail-activity-search">
          <Search size={16} />
          <input
            value={search}
            onChange={(event) => setSearch(event.target.value)}
            placeholder="Search activity..."
            aria-label="Search activity"
          />
        </div>

        <button
          type="button"
          className="gmail-activity-filter-button"
          onClick={() => setShowFilters((value) => !value)}
          aria-expanded={showFilters}
        >
          <Filter size={15} />
          Filter
          <ChevronDown size={14} />
        </button>

        {onRefresh && (
          <button
            type="button"
            className="gmail-activity-filter-button"
            onClick={onRefresh}
            disabled={loading}
          >
            <RefreshCw size={15} />
            Refresh
          </button>
        )}
      </section>

      {showFilters && (
        <div className="gmail-activity-filter-panel">
          {filterOptions.map((option) => (
            <button
              type="button"
              key={option.value}
              className={filter === option.value ? "active" : ""}
              onClick={() => {
                setFilter(option.value);
                setShowFilters(false);
              }}
            >
              {option.label}
            </button>
          ))}
        </div>
      )}

      {error && (
        <div className="gmail-activity-error">
          <AlertCircle size={16} />
          {error}
        </div>
      )}

      <section className="gmail-activity-timeline">
        <div className="gmail-activity-section-heading">
          <div>
            <span className="gmail-eyebrow">AUDIT HISTORY</span>
            <h3>Recent activity</h3>
          </div>
          <span>{filteredEvents.length} records</span>
        </div>

        {loading ? (
          <div className="gmail-activity-overview">
            <RefreshCw size={23} className="gmail-activity-spinning" />
            <div>
              <h3>Loading activity</h3>
              <p>Retrieving available audit records...</p>
            </div>
          </div>
        ) : filteredEvents.length === 0 ? (
          <div className="gmail-activity-overview">
            <div className="gmail-activity-overview-icon">
              <History size={25} />
            </div>
            <div>
              <h3>
                {events.length ? "No matching activity" : "Your activity history will appear here"}
              </h3>
              <p>
                {events.length
                  ? "Try changing your search or filter."
                  : "No activity records are available yet. Connect Gmail and start using the workspace to build a real, verifiable history."}
              </p>
            </div>
          </div>
        ) : (
          <div className="gmail-activity-records">
            {filteredEvents.map((event) => {
              const ActorIcon =
                event.actor === "ai"
                  ? Bot
                  : event.actor === "user"
                    ? User
                    : Activity;

              return (
                <article className="gmail-activity-record" key={event.id}>
                  <div className={`gmail-activity-record-icon type-${event.type}`}>
                    {event.type === "sync" && <Mail size={17} />}
                    {event.type === "draft" && <FileEdit size={17} />}
                    {event.type === "send" && <Send size={17} />}
                    {event.type === "analysis" && <RefreshCw size={17} />}
                    {event.type === "connection" && <ShieldCheck size={17} />}
                    {event.type === "other" && <Activity size={17} />}
                  </div>

                  <div className="gmail-activity-record-content">
                    <h4>{event.title}</h4>
                    <p>{event.description}</p>
                    <div className="gmail-activity-record-meta">
                      <span>
                        <ActorIcon size={13} />
                        {event.actor === "ai"
                          ? "AI"
                          : event.actor === "user"
                            ? "User"
                            : "System"}
                      </span>
                      <time>{formatDate(event.timestamp)}</time>
                      {event.approved && (
                        <span className="gmail-activity-approved">
                          <ShieldCheck size={12} />
                          Approved
                        </span>
                      )}
                    </div>
                  </div>

                  <span className={`gmail-activity-status status-${event.status}`}>
                    <StatusIcon status={event.status} />
                    {event.status}
                  </span>
                </article>
              );
            })}
          </div>
        )}
      </section>

      <section className="gmail-activity-events">
        <div className="gmail-activity-section-heading">
          <div>
            <span className="gmail-eyebrow">TRACKED OPERATIONS</span>
            <h3>What gets recorded</h3>
          </div>
          <span>4 event categories</span>
        </div>

        <div className="gmail-activity-grid">
          {activityTypes.map((item) => {
            const Icon = item.icon;

            return (
              <article className="gmail-activity-card" key={item.title}>
                <div className="gmail-activity-card-icon">
                  <Icon size={18} />
                </div>
                <div>
                  <h4>{item.title}</h4>
                  <p>{item.description}</p>
                </div>
              </article>
            );
          })}
        </div>
      </section>

      <section className="gmail-activity-integrity">
        <ShieldCheck size={19} />
        <div>
          <h3>Accountability by design</h3>
          <p>
            Activity history distinguishes AI-generated suggestions,
            user-approved actions, and completed operations. Only verified
            backend records should be supplied to this view.
          </p>
        </div>
      </section>

      <div className="gmail-activity-footer">
        <LockKeyhole size={14} />
        <span>
          Real audit records require Gmail and backend activity-log integration.
        </span>
        <Clock3 size={14} />
      </div>
    </div>
  );
}
