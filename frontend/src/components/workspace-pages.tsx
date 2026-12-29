"use client";

import Link from "next/link";
import Image from "next/image";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { useCallback, useEffect, useRef, useState } from "react";
import {
  Activity, ArrowRight, ArrowUpRight, Bot, Brain, Command, Mail,
  Check, CheckCircle2, Clock3, Code2, Layers3,
  LoaderCircle, MessageSquare, Plus, RefreshCw, Search, Send,
  ShieldAlert, Sparkles, Trash2, Workflow, X, XCircle, Zap, Wrench,
} from "lucide-react";
import { api } from "@/lib/api";
import { agents } from "@/lib/agents";
import { WorkspaceShell } from "@/components/workspace-shell";

type ChatResponse = {
  user_message: ApiRecord;
  assistant_message: ApiRecord;
};

type ApiRecord = {
  id: string;
  title?: string;
  description?: string;
  goal?: string;
  status?: string;
  agent_type?: string;
  priority?: string;
  created_at?: string;
  updated_at?: string;
  error_message?: string;
  step_count?: number;
  steps?: ApiRecord[];
  workflow_title?: string;
  memory_type?: string;
  content?: string;
  importance?: number;
  is_active?: boolean;
  name?: string;
  display_name?: string;
  category?: string;
  risk_level?: string;
  tool_name?: string;
  tool_display_name?: string;
  expires_at?: string;
  execution_time_ms?: number;
  email?: string;
  username?: string;
  first_name?: string;
  last_name?: string;
  messages?: ApiRecord[];
  user_message?: ApiRecord;
  assistant_message?: ApiRecord;
  results?: ApiRecord[];
  role?: string;
  provider?: string;
  model_name?: string;
  latency_ms?: number;
  input_tokens?: number;
  output_tokens?: number;
};

function ErrorNote({ message }: { message: string }) {
  return <div className="notice notice-error"><XCircle size={17} />{message}</div>;
}
function EmptyState({ title, text, action }: { title: string; text: string; action?: React.ReactNode }) {
  return <div className="empty-state"><div className="empty-icon"><Layers3 size={22} /></div><h3>{title}</h3><p>{text}</p>{action}</div>;
}
function StatusPill({ value }: { value?: string }) {
  const normalized = (value || "unknown").toLowerCase();
  return <span className={`status-pill status-${normalized.replaceAll("_", "-")}`}>{(value || "Unknown").replaceAll("_", " ")}</span>;
}
function LoadingLine() { return <div className="loading-line"><LoaderCircle size={17} className="spin" /> Loading workspace dataÃƒÆ’Ã‚Â¢ÃƒÂ¢Ã¢â‚¬Å¡Ã‚Â¬Ãƒâ€šÃ‚Â¦</div>; }
function formatDate(value?: string) {
  if (!value) return "ÃƒÆ’Ã‚Â¢ÃƒÂ¢Ã¢â‚¬Å¡Ã‚Â¬ÃƒÂ¢Ã¢â€šÂ¬Ã‚Â";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString();
}
function getError(error: unknown) {
  return error instanceof Error ? error.message : "Something went wrong. Please try again.";
}


function AgentStatus({
  agentId,
  tasks,
  available,
}: {
  agentId: string;
  tasks: ApiRecord[];
  available: boolean | null;
}) {
  const status =
    available === null
      ? "checking"
      : !available
        ? "offline"
        : tasks.some(
            (task) =>
              String(task.agent_type || "").toLowerCase() === agentId &&
              String(task.status || "").toLowerCase() === "running"
          )
          ? "working"
          : "idle";

  const labels = {
    checking: "Checking",
    working: "Working",
    idle: "Idle",
    offline: "Offline",
  };

  return (
    <span
      className={`dashboard-agent-status agent-status-${status}`}
      aria-label={`${agentId}: ${labels[status]}`}
    >
      <span className="dashboard-agent-status-dot" />
      {labels[status]}
    </span>
  );
}
function AgentLogo({ agentId }: { agentId: string }) {
  const logoMap: Record<string, { icon: React.ReactNode; label: string }> = {
    general: { icon: <Sparkles size={17} />, label: "General" },
    creative_studio: { icon: <Layers3 size={17} />, label: "Creative Studio" },
    coding: { icon: <Code2 size={17} />, label: "Coding" },
    social_media: { icon: <Mail size={17} />, label: "Gmail" },

    automation: { icon: <Zap size={17} />, label: "Automation" },
  };

  const item = logoMap[agentId] || logoMap.general;

  if (agentId === "coding") {
    return (
      <span className="agent-avatar-brand agent-avatar-brand-coding" title="Coding Agent" aria-label="Coding Agent">
        <Image
          src="/agents/coding-agent-logo.png"
          alt="Coding Agent"
          width={96}
          height={96}
          priority
        />
      </span>
    );
  }

  return (
    <span className="agent-avatar-brand" title={item.label} aria-label={item.label}>
      {item.icon}
    </span>
  );
}
function trackAgentCardPointer(event: React.MouseEvent<HTMLElement>) {
  const card = event.currentTarget;
  const rect = card.getBoundingClientRect();

  if (!rect.width || !rect.height) return;

  const x = Math.max(0, Math.min(1, (event.clientX - rect.left) / rect.width));
  const y = Math.max(0, Math.min(1, (event.clientY - rect.top) / rect.height));

  card.style.setProperty("--card-rotate-x", `${(0.5 - y) * 12}deg`);
  card.style.setProperty("--card-rotate-y", `${(x - 0.5) * 12}deg`);
  card.style.setProperty("--pointer-x", `${x * 100}%`);
  card.style.setProperty("--pointer-y", `${y * 100}%`);
}

function resetAgentCardPointer(event: React.MouseEvent<HTMLElement>) {
  const card = event.currentTarget;
  card.style.setProperty("--card-rotate-x", "0deg");
  card.style.setProperty("--card-rotate-y", "0deg");
  card.style.setProperty("--pointer-x", "50%");
  card.style.setProperty("--pointer-y", "50%");
}
function AgentAvatar({ agentId }: { agentId: string }) {
  const [look, setLook] = useState({ x: 0, y: 0 });

  function trackPointer(event: React.MouseEvent<HTMLDivElement>) {
    const rect = event.currentTarget.getBoundingClientRect();
    const x = ((event.clientX - rect.left) / rect.width - 0.5) * 2;
    const y = ((event.clientY - rect.top) / rect.height - 0.5) * 2;

    setLook({
      x: Math.max(-1, Math.min(1, x)),
      y: Math.max(-1, Math.min(1, y)),
    });
  }

  const avatarStyle = {
    "--look-x": String(look.x),
    "--look-y": String(look.y),
  } as React.CSSProperties;

  return (
    <div
      className="agent-avatar"
      data-agent={agentId}
      style={avatarStyle}
      onMouseMove={trackPointer}
      onMouseLeave={() => setLook({ x: 0, y: 0 })}
      role="img"
      aria-label={`${agentId} interactive AI avatar`}
    >
      <div className="agent-avatar-aura" />
      <div className="agent-avatar-head">
        <div className="agent-avatar-antenna"><span /></div>
        <div className="agent-avatar-ear agent-avatar-ear-left" />
        <div className="agent-avatar-ear agent-avatar-ear-right" />
        <div className="agent-avatar-face">
          <div className="agent-avatar-brow" />
          <div className="agent-avatar-eyes">
            <span className="agent-avatar-eye"><i /></span>
            <span className="agent-avatar-eye"><i /></span>
          </div>
          <div className="agent-avatar-mouth" />
          <div className="agent-avatar-cheek agent-avatar-cheek-left" />
          <div className="agent-avatar-cheek agent-avatar-cheek-right" />
        </div>
      </div>
      <div className="agent-avatar-shadow" />
    </div>
  );
}
export function DashboardPage() {
  const [tasks, setTasks] = useState<ApiRecord[]>([]);
  const [tasksAvailable, setTasksAvailable] = useState<boolean | null>(null);
  const [workflows, setWorkflows] = useState<ApiRecord[]>([]);
  const [conversations, setConversations] = useState<ApiRecord[]>([]);
  const [memories, setMemories] = useState<ApiRecord[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [lastUpdated, setLastUpdated] = useState<Date | null>(null);
  const [connectionStatus, setConnectionStatus] = useState<"live" | "degraded" | "offline" | "checking">("checking");
  const inFlightRef = useRef(false);
  const hasLoadedRef = useRef(false);

  const load = useCallback(async () => {
    if (inFlightRef.current) return;

    inFlightRef.current = true;

    if (!hasLoadedRef.current) {
      setLoading(true);
      setConnectionStatus("checking");
    }

    try {
      const results = await Promise.allSettled([
        api<ApiRecord>("/tasks/"),
        api<ApiRecord>("/workflows/"),
        api<ApiRecord>("/ai/conversations/"),
        api<ApiRecord>("/memory/"),
      ]);

      const [t, w, c, m] = results;
      const successful = results.filter((r) => r.status === "fulfilled").length;
      const failed = results.find((r) => r.status === "rejected");

      if (t.status === "fulfilled") {
        setTasks(Array.isArray(t.value) ? t.value : t.value?.results || []);
        setTasksAvailable(true);
      } else {
        setTasksAvailable(false);
      }
      if (w.status === "fulfilled") setWorkflows(Array.isArray(w.value) ? w.value : w.value?.results || []);
      if (c.status === "fulfilled") setConversations(Array.isArray(c.value) ? c.value : c.value?.results || []);
      if (m.status === "fulfilled") setMemories(Array.isArray(m.value) ? m.value : m.value?.results || []);

      if (successful === 0) {
        setConnectionStatus("offline");
        setError(failed?.status === "rejected" ? getError(failed.reason) : "Unable to connect to the workspace.");
      } else {
        setConnectionStatus(successful === results.length ? "live" : "degraded");
        setError(failed?.status === "rejected" ? getError(failed.reason) : "");
        setLastUpdated(new Date());
      }

      hasLoadedRef.current = true;
    } finally {
      setLoading(false);
      inFlightRef.current = false;
    }
  }, []);

  useEffect(() => {
    void load();

    const interval = window.setInterval(() => {
      if (document.visibilityState === "visible") {
        void load();
      }
    }, 30000);

    const handleVisibility = () => {
      if (document.visibilityState === "visible") {
        void load();
      }
    };

    document.addEventListener("visibilitychange", handleVisibility);

    return () => {
      window.clearInterval(interval);
      document.removeEventListener("visibilitychange", handleVisibility);
    };
  }, [load]);

  const completed = tasks.filter((x) => x.status === "completed").length;
  const running = tasks.filter((x) =>
    ["running", "pending", "awaiting_confirmation"].includes(String(x.status))
  ).length;

  const activeWorkflows = workflows.filter((x) => x.status === "active").length;

  return (
    <WorkspaceShell
      title="Overview"
      subtitle="Your command center for intelligent work and agent operations."
    >
      {error && <ErrorNote message={error} />}

      <section className="dashboard-hero">
        <div className="dashboard-hero-content">
          <span className="eyebrow">
            <Sparkles size={13} /> OMNIAI WORKFORCE CONTROL CENTER
          </span>

          <h2>
            Your ideas.
            <br />
            <em>Put into motion.</em>
          </h2>

          <p>
            Bring your goals to OmniAI. Coordinate specialized agents,
            manage operations, and turn complex work into meaningful results.
          </p>

          <div className="dashboard-hero-actions">
            <Link href="/chat" className="button button-primary">
              <MessageSquare size={16} /> Start a conversation
            </Link>
            <Link href="/tasks" className="button button-ghost-light">
              Create a task <ArrowRight size={15} />
            </Link>
          </div>

          <div className="dashboard-hero-meta">
            <span><Bot size={14} /> 10 specialized agents</span>
            <span><Workflow size={14} /> Intelligent workflows</span>
            <span><Brain size={14} /> Shared memory</span>
          </div>
        </div>

        <div className="dashboard-hero-visual" aria-hidden="true">
          <div className="dashboard-visual-orbit orbit-a" />
          <div className="dashboard-visual-orbit orbit-b" />
          <div className="dashboard-visual-core">
            <Command size={39} />
          </div>
          <div className="dashboard-visual-node visual-node-a"><Brain size={19} /></div>
          <div className="dashboard-visual-node visual-node-b"><Code2 size={19} /></div>
          <div className="dashboard-visual-node visual-node-c"><Workflow size={19} /></div>
          <div className="dashboard-visual-node visual-node-d"><Bot size={19} /></div>
        </div>
      </section>

      <div className="dashboard-section-heading">
        <div>
          <span className="eyebrow">WORKSPACE OVERVIEW</span>
          <h3>Your operations at a glance</h3>
        </div>
        <div className="dashboard-live-controls">
          <div className={`dashboard-live-status status-${connectionStatus}`}>
            <span className="dashboard-live-dot" />
            {connectionStatus === "checking" ? "Connecting" :
             connectionStatus === "live" ? "Live" :
             connectionStatus === "degraded" ? "Partial connection" : "Offline"}
          </div>
          <span className="dashboard-last-updated">
            {lastUpdated ? `Updated ${lastUpdated.toLocaleTimeString()}` : "Waiting for data"}
          </span>
          <button
            className="button button-secondary button-small"
            onClick={() => void load()}
            disabled={loading}
          >
            <RefreshCw size={14} className={loading ? "spin" : ""} />
            Refresh data
          </button>
        </div>
      </div>

      <div className="dashboard-stats">
        <StatCard
          label="Total tasks"
          value={loading ? "ÃƒÆ’Ã‚Â¢ÃƒÂ¢Ã¢â‚¬Å¡Ã‚Â¬ÃƒÂ¢Ã¢â€šÂ¬Ã‚Â" : tasks.length}
          icon={<Activity />}
          hint={`${completed} completed`}
        />
        <StatCard
          label="Active operations"
          value={loading ? "ÃƒÆ’Ã‚Â¢ÃƒÂ¢Ã¢â‚¬Å¡Ã‚Â¬ÃƒÂ¢Ã¢â€šÂ¬Ã‚Â" : running}
          icon={<Zap />}
          hint="Pending and running tasks"
        />
        <StatCard
          label="Workflows"
          value={loading ? "ÃƒÆ’Ã‚Â¢ÃƒÂ¢Ã¢â‚¬Å¡Ã‚Â¬ÃƒÂ¢Ã¢â€šÂ¬Ã‚Â" : workflows.length}
          icon={<Workflow />}
          hint={`${activeWorkflows} active workflows`}
        />
        <StatCard
          label="Saved memories"
          value={loading ? "ÃƒÆ’Ã‚Â¢ÃƒÂ¢Ã¢â‚¬Å¡Ã‚Â¬ÃƒÂ¢Ã¢â€šÂ¬Ã‚Â" : memories.length}
          icon={<Brain />}
          hint="Shared AI context"
        />
      </div>

      <section className="dashboard-section">
        <div className="dashboard-section-heading">
          <div>
            <span className="eyebrow">YOUR SPECIALIST TEAM</span>
            <h3>Meet your AI workforce</h3>
            <p>Six specialized agents working together through OmniAI.</p>
          </div>
          <Link href="/agents" className="text-link">
            Explore all agents <ArrowUpRight size={14} />
          </Link>
        </div>

        <div className="dashboard-agent-grid">
          {agents.map((agent) => (
            <Link
              href={agent.id === "general" ? "/chat" : agent.id === "creative_studio" ? "/agents/creative-studio" : agent.id === "social_media" ? "/agents/gmail" : agent.id === "coding" ? "/agents/coding" : agent.id === "automation" ? "/agents/automation" : "/tasks"}
              target={agent.id === "coding" ? "_blank" : undefined}
              rel={agent.id === "coding" ? "noopener noreferrer" : undefined}
              className="dashboard-agent-card"
              onMouseMove={trackAgentCardPointer}
              onMouseLeave={resetAgentCardPointer}
              key={agent.id}
            >
              <div className="dashboard-agent-top">
                <span className="dashboard-agent-number">{agent.number}</span>
                <div className="dashboard-agent-identity">
                <AgentAvatar agentId={agent.id} />
                <AgentLogo agentId={agent.id} />
              </div>
              </div>
              <strong>{agent.name}</strong>
              <p>{agent.description}</p>
              <span className="dashboard-agent-skill">{agent.skills[0]}</span>
              <AgentStatus
                agentId={agent.id}
                tasks={tasks}
                available={tasksAvailable}
              />
              <span className="dashboard-agent-link">
                Create task <ArrowUpRight size={13} />
              </span>
            </Link>
          ))}
        </div>
      </section>

      <div className="dashboard-lower-grid">
        <section className="panel dashboard-panel">
          <div className="panel-heading">
            <div>
              <span className="eyebrow">LATEST OPERATIONS</span>
              <h3>Recent tasks</h3>
            </div>
            <Link href="/tasks" className="text-link">
              View all <ArrowUpRight size={14} />
            </Link>
          </div>

          {loading ? <LoadingLine /> : tasks.length ? (
            <div className="item-list">
              {tasks.slice(0, 6).map((task) => (
                <div className="list-row" key={task.id}>
                  <div className="list-icon"><Activity size={17} /></div>
                  <div className="list-main">
                    <strong>{task.title || "Untitled task"}</strong>
                    <span>{task.agent_type || "general"} ÃƒÆ’Ã¢â‚¬Å¡Ãƒâ€šÃ‚Â· {formatDate(task.created_at)}</span>
                  </div>
                  <StatusPill value={task.status} />
                </div>
              ))}
            </div>
          ) : (
            <EmptyState
              title="No tasks yet"
              text="Create your first task and let your AI workforce get started."
              action={
                <Link href="/tasks" className="text-link">
                  Create your first task <ArrowRight size={14} />
                </Link>
              }
            />
          )}
        </section>

        <section className="panel dashboard-panel">
          <div className="panel-heading">
            <div>
              <span className="eyebrow">CONVERSATION HISTORY</span>
              <h3>Recent chats</h3>
            </div>
            <Link href="/chat" className="text-link">
              Open chat <ArrowUpRight size={14} />
            </Link>
          </div>

          {loading ? <LoadingLine /> : conversations.length ? (
            <div className="item-list">
              {conversations.slice(0, 5).map((conversation) => (
                <div className="list-row" key={conversation.id}>
                  <div className="list-icon"><MessageSquare size={16} /></div>
                  <div className="list-main">
                    <strong>{conversation.title || "New conversation"}</strong>
                    <span>{formatDate(conversation.updated_at)}</span>
                  </div>
                </div>
              ))}
            </div>
          ) : (
            <EmptyState
              title="No conversations yet"
              text="Start a conversation and let OmniAI coordinate your work."
              action={<Link href="/chat" className="text-link">Start chatting <ArrowRight size={14} /></Link>}
            />
          )}
        </section>
      </div>

      <section className="dashboard-section">
        <div className="dashboard-section-heading">
          <div>
            <span className="eyebrow">QUICK ACCESS</span>
            <h3>Workspace shortcuts</h3>
            <p>Jump directly into the tools you use to get work done.</p>
          </div>
        </div>

        <div className="dashboard-shortcuts">
          <Link href="/chat" className="dashboard-shortcut">
            <span className="shortcut-icon"><MessageSquare size={19} /></span>
            <span><strong>AI Chat</strong><small>Plan and delegate work</small></span>
            <ArrowUpRight size={16} />
          </Link>
          <Link href="/tasks" className="dashboard-shortcut">
            <span className="shortcut-icon"><Activity size={19} /></span>
            <span><strong>Task Manager</strong><small>Create and track tasks</small></span>
            <ArrowUpRight size={16} />
          </Link>
          <Link href="/workflows" className="dashboard-shortcut">
            <span className="shortcut-icon"><Workflow size={19} /></span>
            <span><strong>Workflows</strong><small>Automate repeatable work</small></span>
            <ArrowUpRight size={16} />
          </Link>
          <Link href="/memory" className="dashboard-shortcut">
            <span className="shortcut-icon"><Brain size={19} /></span>
            <span><strong>Shared Memory</strong><small>Manage AI context</small></span>
            <ArrowUpRight size={16} />
          </Link>
          <Link href="/tools" className="dashboard-shortcut">
            <span className="shortcut-icon"><ShieldAlert size={19} /></span>
            <span><strong>Tools & Approvals</strong><small>Review sensitive actions</small></span>
            <ArrowUpRight size={16} />
          </Link>
        </div>
      </section>
    </WorkspaceShell>
  );
}


function StatCard({ label, value, icon, hint }: { label: string; value: React.ReactNode; icon: React.ReactNode; hint: string }) {
  return <div className="stat-card"><div className="stat-top"><span>{label}</span><div className="stat-icon">{icon}</div></div><strong className="stat-value">{value}</strong><small>{hint}</small></div>;
}

export function AgentsPage() {
  const getAgentHref = (agentId: string) => {
    if (agentId === "general") return "/chat";
    if (agentId === "creative_studio") return "/agents/creative-studio";
    if (agentId === "coding") return "/agents/coding";
    if (agentId === "social_media") return "/agents/gmail";
    return `/tasks?agent=${agentId}`;
  };

  const getAgentAction = (agentId: string) => {
    if (agentId === "general") return "Open Main Agent";
    if (agentId === "creative_studio") return "Open Creative Studio";
    if (agentId === "coding") return "Open Coding Agent";
    if (agentId === "social_media") return "Open Gmail";
    return "Create a task";
  };

  return (
    <WorkspaceShell
      title="AI agents"
      subtitle="Six specialized agents designed to collaborate on meaningful work."
    >
      <div className="section-intro">
        <div>
          <span className="eyebrow">THE OMNIAI WORKFORCE</span>
          <h2>Specialists, working as one.</h2>
          <p>
            Choose an agent for a focused task, or start in Chat and let
            OmniAI coordinate the right team.
          </p>
        </div>
        <Link href="/chat" className="button button-primary">
          <MessageSquare size={16} /> Start with AI
        </Link>
      </div>

      <div className="agents-grid">
        {agents.map((agent) => (
          <article
            className="agent-card"
            onMouseMove={trackAgentCardPointer}
            onMouseLeave={resetAgentCardPointer}
            key={agent.id}
          >
            <div className="agent-card-top">
              <span className="agent-number">{agent.number}</span>
              <span className="agent-ready"><span /> AVAILABLE</span>
            </div>

            <div className={`agent-symbol ${agent.id === "coding" ? "agent-symbol-coding" : ""}`}>
              {agent.id === "coding" ? (
                <Image
                  src="/agents/coding-agent-logo.png"
                  alt="Coding Agent"
                  width={96}
                  height={96}
                />
              ) : (
                <AgentLogo agentId={agent.id} />
              )}
            </div>

            <h3>{agent.name}</h3>
            <p>{agent.description}</p>

            <div className="skill-tags">
              {agent.skills.map((skill) => (
                <span key={skill}>{skill}</span>
              ))}
            </div>

            <Link
              href={getAgentHref(agent.id)}
              className="agent-card-link"
            >
              {getAgentAction(agent.id)} <ArrowUpRight size={15} />
            </Link>
          </article>
        ))}
      </div>
    </WorkspaceShell>
  );
}
export function TasksPage() {
  const [items, setItems] = useState<ApiRecord[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [lastUpdated, setLastUpdated] = useState<Date | null>(null);
  const [connectionStatus, setConnectionStatus] = useState<"live" | "degraded" | "offline" | "checking">("checking");
  const inFlightRef = useRef(false);
  const hasLoadedRef = useRef(false);
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [agentFilter, setAgentFilter] = useState("");
  const [showForm, setShowForm] = useState(false);
  const [saving, setSaving] = useState(false);
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [agent, setAgent] = useState("general");
  const [priority, setPriority] = useState("medium");

  const load = useCallback(async () => {
    setLoading(true); setError("");
    try {
      const params = new URLSearchParams();
      if (search) params.set("search", search);
      if (statusFilter) params.set("status", statusFilter);
      if (agentFilter) params.set("agent_type", agentFilter);
      const data = await api<ApiRecord>(`/tasks/${params.size ? `?${params}` : ""}`);
      setItems(Array.isArray(data) ? data : data?.results || []);
    } catch (e) { setError(getError(e)); } finally { setLoading(false); }
  }, [search, statusFilter, agentFilter]);
  useEffect(() => { void Promise.resolve().then(() => load()); }, [load]);

  async function createTask(e: React.FormEvent) {
    e.preventDefault(); setSaving(true); setError("");
    try {
      await api("/tasks/", { method: "POST", body: JSON.stringify({ title, description, agent_type: agent, priority }) });
      setTitle(""); setDescription(""); setShowForm(false); await load();
    } catch (e) { setError(getError(e)); } finally { setSaving(false); }
  }
  async function cancelTask(id: string) {
    if (!window.confirm("Cancel this task?")) return;
    try { await api(`/tasks/${id}/status/`, { method: "PATCH", body: JSON.stringify({ status: "cancelled" }) }); await load(); }
    catch (e) { setError(getError(e)); }
  }

  return <WorkspaceShell title="Tasks" subtitle="Create, track, and manage work assigned to your AI agents.">
    <div className="toolbar"><div className="search-box"><Search size={16} /><input value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Search tasksÃƒÆ’Ã‚Â¢ÃƒÂ¢Ã¢â‚¬Å¡Ã‚Â¬Ãƒâ€šÃ‚Â¦" /></div><select value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)}><option value="">All statuses</option>{["pending","running","awaiting_confirmation","completed","partially_completed","failed","cancelled"].map((s) => <option key={s} value={s}>{s.replaceAll("_"," ")}</option>)}</select><select value={agentFilter} onChange={(e) => setAgentFilter(e.target.value)}><option value="">All agents</option>{agents.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}</select><button className="button button-primary" onClick={() => setShowForm(!showForm)}><Plus size={16} /> New task</button><button className="icon-button bordered" onClick={() => void load()} title="Refresh"><RefreshCw size={16} /></button></div>
    {error && <ErrorNote message={error} />}
    {showForm && <form className="panel form-panel" onSubmit={createTask}><div className="panel-heading"><h3>Create a task</h3><button type="button" className="icon-button" onClick={() => setShowForm(false)}><X size={17} /></button></div><div className="form-grid"><label className="field field-wide">Task title<input required value={title} onChange={(e) => setTitle(e.target.value)} placeholder="What should your agent accomplish?" /></label><label className="field field-wide">Description<textarea value={description} onChange={(e) => setDescription(e.target.value)} rows={3} placeholder="Add context and requirementsÃƒÆ’Ã‚Â¢ÃƒÂ¢Ã¢â‚¬Å¡Ã‚Â¬Ãƒâ€šÃ‚Â¦" /></label><label className="field">Agent<select value={agent} onChange={(e) => setAgent(e.target.value)}>{agents.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}</select></label><label className="field">Priority<select value={priority} onChange={(e) => setPriority(e.target.value)}>{["low","medium","high","urgent"].map((p) => <option key={p}>{p}</option>)}</select></label></div><button className="button button-primary" disabled={saving}>{saving ? "CreatingÃƒÆ’Ã‚Â¢ÃƒÂ¢Ã¢â‚¬Å¡Ã‚Â¬Ãƒâ€šÃ‚Â¦" : "Create and dispatch task"} <ArrowRight size={15} /></button></form>}
    <div className="panel table-panel"><div className="panel-heading"><div><span className="eyebrow">TASK QUEUE</span><h3>All tasks <span className="count-badge">{items.length}</span></h3></div><span className="muted-copy">Updates from your agents</span></div>{loading ? <LoadingLine /> : items.length ? <div className="table-scroll"><table><thead><tr><th>Task</th><th>Agent</th><th>Priority</th><th>Status</th><th>Created</th><th /></tr></thead><tbody>{items.map((item) => <tr key={item.id}><td><strong>{item.title}</strong><small className="table-subtitle">{item.description || "No description"}</small>{item.error_message && <small className="error-text">{item.error_message}</small>}</td><td>{item.agent_type || "ÃƒÆ’Ã‚Â¢ÃƒÂ¢Ã¢â‚¬Å¡Ã‚Â¬ÃƒÂ¢Ã¢â€šÂ¬Ã‚Â"}</td><td><span className={`priority priority-${item.priority}`}>{item.priority}</span></td><td><StatusPill value={item.status} /></td><td>{formatDate(item.created_at)}</td><td>{!["completed","failed","cancelled","partially_completed"].includes(String(item.status)) && <button className="text-button danger-text" onClick={() => void cancelTask(item.id)}>Cancel</button>}</td></tr>)}</tbody></table></div> : <EmptyState title="Your task queue is clear" text="Create a task to put your AI workforce to work." action={<button className="button button-primary" onClick={() => setShowForm(true)}><Plus size={15} /> Create task</button>} />}</div>
  </WorkspaceShell>;
}

export function WorkflowsPage() {
  const [items, setItems] = useState<ApiRecord[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [lastUpdated, setLastUpdated] = useState<Date | null>(null);
  const [connectionStatus, setConnectionStatus] = useState<"live" | "degraded" | "offline" | "checking">("checking");
  const inFlightRef = useRef(false);
  const hasLoadedRef = useRef(false);
  const [showForm, setShowForm] = useState(false);
  const [title, setTitle] = useState("");
  const [goal, setGoal] = useState("");
  const [description, setDescription] = useState("");
  const [saving, setSaving] = useState(false);
  const [runs, setRuns] = useState<Record<string, ApiRecord[]>>({});
  const load = useCallback(async () => {
    setLoading(true); setError("");
    try { const d = await api<ApiRecord>("/workflows/"); setItems(Array.isArray(d) ? d : d?.results || []); }
    catch (e) { setError(getError(e)); } finally { setLoading(false); }
  }, []);
  useEffect(() => { void Promise.resolve().then(() => load()); }, [load]);
  async function create(e: React.FormEvent) {
    e.preventDefault(); setSaving(true); setError("");
    try { await api("/workflows/", { method: "POST", body: JSON.stringify({ title, goal, description, priority: "medium", configuration: {} }) }); setTitle(""); setGoal(""); setDescription(""); setShowForm(false); await load(); }
    catch (e) { setError(getError(e)); } finally { setSaving(false); }
  }
  async function runWorkflow(id: string) {
    try { const run = await api<ApiRecord>(`/workflows/${id}/runs/`, { method: "POST", body: JSON.stringify({ context: {} }) }); setRuns((old) => ({ ...old, [id]: [run, ...(old[id] || [])] })); }
    catch (e) { setError(getError(e)); }
  }
  async function loadRuns(id: string) {
    try { const data = await api<ApiRecord>(`/workflows/${id}/runs/`); setRuns((old) => ({ ...old, [id]: Array.isArray(data) ? data : data?.results || [] })); }
    catch (e) { setError(getError(e)); }
  }
  async function toggleStatus(item: ApiRecord) {
    try { await api(`/workflows/${item.id}/status/`, { method: "POST", body: JSON.stringify({ status: item.status === "active" ? "paused" : "active" }) }); await load(); }
    catch (e) { setError(getError(e)); }
  }
  return <WorkspaceShell title="Workflows" subtitle="Design repeatable processes and coordinate multi-step agent execution.">
    <div className="section-intro"><div><span className="eyebrow">AUTOMATION STUDIO</span><h2>Make complex work repeatable.</h2><p>Create a workflow, define its steps, then run it or schedule it for later.</p></div><button className="button button-primary" onClick={() => setShowForm(!showForm)}><Plus size={16} /> New workflow</button></div>
    {error && <ErrorNote message={error} />}
    {showForm && <form className="panel form-panel" onSubmit={create}><div className="panel-heading"><h3>New workflow</h3><button type="button" className="icon-button" onClick={() => setShowForm(false)}><X size={17} /></button></div><div className="form-grid"><label className="field field-wide">Workflow name<input required value={title} onChange={(e) => setTitle(e.target.value)} placeholder="e.g. Weekly market research" /></label><label className="field field-wide">Goal<input required value={goal} onChange={(e) => setGoal(e.target.value)} placeholder="What outcome should this workflow produce?" /></label><label className="field field-wide">Description<textarea rows={3} value={description} onChange={(e) => setDescription(e.target.value)} placeholder="Optional workflow contextÃƒÆ’Ã‚Â¢ÃƒÂ¢Ã¢â‚¬Å¡Ã‚Â¬Ãƒâ€šÃ‚Â¦" /></label></div><button className="button button-primary" disabled={saving}>{saving ? "CreatingÃƒÆ’Ã‚Â¢ÃƒÂ¢Ã¢â‚¬Å¡Ã‚Â¬Ãƒâ€šÃ‚Â¦" : "Create workflow"}</button></form>}
    <div className="workflow-list">{loading ? <LoadingLine /> : items.length ? items.map((item) => <article className="panel workflow-card" key={item.id}><div className="workflow-card-head"><div className="workflow-symbol"><Workflow size={20} /></div><div className="workflow-card-title"><h3>{item.title}</h3><p>{item.description || item.goal}</p></div><StatusPill value={item.status} /></div><div className="workflow-meta"><span><Layers3 size={14} /> {item.step_count ?? item.steps?.length ?? 0} steps</span><span><Clock3 size={14} /> Updated {formatDate(item.updated_at)}</span></div><div className="workflow-actions"><button className="button button-primary button-small" onClick={() => void runWorkflow(item.id)}><Zap size={14} /> Run now</button><button className="button button-secondary button-small" onClick={() => void loadRuns(item.id)}>Execution history</button><button className="text-button" onClick={() => void toggleStatus(item)}>{item.status === "active" ? "Pause" : "Activate"}</button></div>{runs[item.id] && <div className="run-history"><strong>Recent executions</strong>{runs[item.id].length ? runs[item.id].slice(0,4).map((run) => <div className="run-row" key={run.id}><span>{formatDate(run.created_at)}</span><StatusPill value={run.status} /><span>{run.error_message || run.workflow_title || "Execution"}</span></div>) : <p className="muted-copy">No executions yet.</p>}</div>}</article>) : <EmptyState title="No workflows created" text="Start with a repeatable process and let your agents coordinate the steps." action={<button className="button button-primary" onClick={() => setShowForm(true)}><Plus size={15} /> Create workflow</button>} />}</div>
    <div className="notice notice-info"><ShieldAlert size={17} /><span>Workflow creation and execution are connected. Step design and schedule controls are available through the API and will be expanded in the workflow builder.</span></div>
  </WorkspaceShell>;
}

export function MemoryPage() {
  const [items, setItems] = useState<ApiRecord[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [lastUpdated, setLastUpdated] = useState<Date | null>(null);
  const [connectionStatus, setConnectionStatus] = useState<"live" | "degraded" | "offline" | "checking">("checking");
  const inFlightRef = useRef(false);
  const hasLoadedRef = useRef(false);
  const [showForm, setShowForm] = useState(false);
  const [title, setTitle] = useState("");
  const [content, setContent] = useState("");
  const [type, setType] = useState("fact");
  const [saving, setSaving] = useState(false);
  const load = useCallback(async () => { setLoading(true); try { const d = await api<ApiRecord>("/memory/"); setItems(Array.isArray(d) ? d : d?.results || []); setError(""); } catch (e) { setError(getError(e)); } finally { setLoading(false); } }, []);
  useEffect(() => { void Promise.resolve().then(() => load()); }, [load]);
  async function create(e: React.FormEvent) {
    e.preventDefault(); setSaving(true);
    try { await api("/memory/", { method: "POST", body: JSON.stringify({ title, content, memory_type: type, category: "general", source: "user", confidence: 1, importance: 3 }) }); setTitle(""); setContent(""); setShowForm(false); await load(); }
    catch (e) { setError(getError(e)); } finally { setSaving(false); }
  }
  async function remove(id: string) {
    if (!window.confirm("Delete this memory?")) return;
    try { await api(`/memory/${id}/`, { method: "DELETE" }); await load(); } catch (e) { setError(getError(e)); }
  }
  return <WorkspaceShell title="Memory" subtitle="Manage the context your AI workforce can use across conversations.">
    <div className="section-intro"><div><span className="eyebrow">SHARED CONTEXT</span><h2>Knowledge that stays useful.</h2><p>Review saved facts, preferences, goals, projects, and instructions.</p></div><button className="button button-primary" onClick={() => setShowForm(!showForm)}><Plus size={16} /> Add memory</button></div>
    {error && <ErrorNote message={error} />}
    {showForm && <form className="panel form-panel" onSubmit={create}><div className="panel-heading"><h3>Add a memory</h3><button type="button" className="icon-button" onClick={() => setShowForm(false)}><X size={17} /></button></div><div className="form-grid"><label className="field field-wide">Title<input required value={title} onChange={(e) => setTitle(e.target.value)} /></label><label className="field">Type<select value={type} onChange={(e) => setType(e.target.value)}>{["fact","preference","goal","project","instruction"].map((x) => <option key={x}>{x}</option>)}</select></label><label className="field field-wide">Memory<textarea required rows={4} value={content} onChange={(e) => setContent(e.target.value)} placeholder="Write the information you want OmniAI to retainÃƒÆ’Ã‚Â¢ÃƒÂ¢Ã¢â‚¬Å¡Ã‚Â¬Ãƒâ€šÃ‚Â¦" /></label></div><button className="button button-primary" disabled={saving}>{saving ? "SavingÃƒÆ’Ã‚Â¢ÃƒÂ¢Ã¢â‚¬Å¡Ã‚Â¬Ãƒâ€šÃ‚Â¦" : "Save memory"}</button></form>}
    <div className="memory-grid">{loading ? <LoadingLine /> : items.length ? items.map((item) => <article className="panel memory-card" key={item.id}><div className="memory-card-top"><span className="memory-type">{item.memory_type || "memory"}</span><button className="icon-button danger-icon" onClick={() => void remove(item.id)} title="Delete memory"><Trash2 size={15} /></button></div><h3>{item.title}</h3><p>{item.content}</p><div className="memory-footer"><span>Importance {item.importance ?? "ÃƒÆ’Ã‚Â¢ÃƒÂ¢Ã¢â‚¬Å¡Ã‚Â¬ÃƒÂ¢Ã¢â€šÂ¬Ã‚Â"}</span><span>{item.is_active ? "Active" : "Inactive"}</span></div></article>) : <EmptyState title="No saved memories" text="Add context that helps OmniAI understand your preferences and ongoing work." action={<button className="button button-primary" onClick={() => setShowForm(true)}>Add first memory</button>} />}</div>
  </WorkspaceShell>;
}

export function ToolsPage() {
  const [tools, setTools] = useState<ApiRecord[]>([]);
  const [confirmations, setConfirmations] = useState<ApiRecord[]>([]);
  const [history, setHistory] = useState<ApiRecord[]>([]);
  const [selected, setSelected] = useState("");
  const [input, setInput] = useState("{}");
  const [result, setResult] = useState<ApiRecord | null>(null);
  const [error, setError] = useState("");
  const [lastUpdated, setLastUpdated] = useState<Date | null>(null);
  const [connectionStatus, setConnectionStatus] = useState<"live" | "degraded" | "offline" | "checking">("checking");
  const inFlightRef = useRef(false);
  const hasLoadedRef = useRef(false);
  const [loading, setLoading] = useState(true);
  const [executing, setExecuting] = useState(false);
  const load = useCallback(async () => {
    setLoading(true);
    const [t,c,h] = await Promise.allSettled([api<ApiRecord>("/tools/"),api<ApiRecord>("/tools/confirmations/"),api<ApiRecord>("/tools/executions/")]);
    if (t.status === "fulfilled") setTools(Array.isArray(t.value) ? t.value : t.value?.results || []);
    if (c.status === "fulfilled") setConfirmations(Array.isArray(c.value) ? c.value : c.value?.results || []);
    if (h.status === "fulfilled") setHistory(Array.isArray(h.value) ? h.value : h.value?.results || []);
    const bad = [t,c,h].find((x) => x.status === "rejected");
    if (bad?.status === "rejected") setError(getError(bad.reason));
    setLoading(false);
  }, []);
  useEffect(() => { void Promise.resolve().then(() => load()); }, [load]);
  async function execute(e: React.FormEvent) {
    e.preventDefault(); setExecuting(true); setError(""); setResult(null);
    try {
      const parsed = JSON.parse(input);
      const data = await api<ApiRecord>("/tools/execute/", { method: "POST", body: JSON.stringify({ tool_name: selected, input_data: parsed }) });
      setResult(data); await load();
    } catch (e) { setError(e instanceof SyntaxError ? "Input must be valid JSON." : getError(e)); }
    finally { setExecuting(false); }
  }
  async function decide(id: string, decision: "approve" | "reject") {
    try { await api(`/tools/confirmations/${id}/decision/`, { method: "POST", body: JSON.stringify({ decision }) }); await load(); }
    catch (e) { setError(getError(e)); }
  }
  return <WorkspaceShell title="Tools & approvals" subtitle="Explore available tools, execute permitted actions, and review sensitive operations.">
    {error && <ErrorNote message={error} />}
    <div className="tool-layout">
      <section className="panel"><div className="panel-heading"><div><span className="eyebrow">TOOL REGISTRY</span><h3>Available tools</h3></div><span className="count-badge">{tools.length}</span></div>{loading ? <LoadingLine /> : tools.length ? <div className="tool-list">{tools.map((tool) => <button className={`tool-choice ${selected === tool.name ? "tool-choice-active" : ""}`} key={tool.id} onClick={() => { setSelected(tool.name || ""); setResult(null); }}><div className="list-icon"><Wrench size={16} /></div><span><strong>{tool.display_name || tool.name}</strong><small>{tool.description || tool.category}</small></span><span className={`risk-tag risk-${tool.risk_level}`}>{tool.risk_level}</span></button>)}</div> : <EmptyState title="No enabled tools" text="Enabled tools registered by the backend will appear here." />}</section>
      <section className="panel"><div className="panel-heading"><div><span className="eyebrow">EXECUTION CONSOLE</span><h3>Run a tool</h3></div><Zap size={18} /></div>{selected ? <form onSubmit={execute}><div className="selected-tool"><strong>{tools.find((x) => x.name === selected)?.display_name || selected}</strong><span>{selected}</span></div><label className="field">Input data (JSON)<textarea className="code-input" rows={9} value={input} onChange={(e) => setInput(e.target.value)} spellCheck={false} /></label><button className="button button-primary" disabled={executing}>{executing ? "ExecutingÃƒÆ’Ã‚Â¢ÃƒÂ¢Ã¢â‚¬Å¡Ã‚Â¬Ãƒâ€šÃ‚Â¦" : "Execute tool"} <ArrowRight size={15} /></button></form> : <EmptyState title="Select a tool" text="Choose a tool from the registry to configure its input and run it." />}{result && <div className="result-box"><strong>Execution response</strong><pre>{JSON.stringify(result, null, 2)}</pre></div>}</section>
    </div>
    <section className="panel table-panel"><div className="panel-heading"><div><span className="eyebrow">ACTION REQUIRED</span><h3>Pending confirmations <span className="count-badge">{confirmations.length}</span></h3></div></div>{confirmations.length ? <div className="item-list">{confirmations.map((c) => <div className="confirmation-row" key={c.id}><div className="list-icon warning-icon"><ShieldAlert size={17} /></div><div className="list-main"><strong>{c.tool_display_name || c.tool_name}</strong><span>Expires {formatDate(c.expires_at)} ÃƒÆ’Ã¢â‚¬Å¡Ãƒâ€šÃ‚Â· {c.status}</span></div><div className="inline-actions"><button className="button button-primary button-small" onClick={() => void decide(c.id,"approve")}><Check size={14} /> Approve</button><button className="button button-danger button-small" onClick={() => void decide(c.id,"reject")}>Reject</button></div></div>)}</div> : <p className="muted-copy">No pending confirmations. Sensitive actions will appear here for review.</p>}</section>
    <section className="panel table-panel"><div className="panel-heading"><div><span className="eyebrow">AUDIT TRAIL</span><h3>Recent executions</h3></div></div>{history.length ? <div className="table-scroll"><table><thead><tr><th>Tool</th><th>Status</th><th>Duration</th><th>Time</th></tr></thead><tbody>{history.slice(0,10).map((h) => <tr key={h.id}><td>{h.tool_display_name || h.tool_name || "Unknown tool"}</td><td><StatusPill value={h.status} /></td><td>{h.execution_time_ms ?? "ÃƒÆ’Ã‚Â¢ÃƒÂ¢Ã¢â‚¬Å¡Ã‚Â¬ÃƒÂ¢Ã¢â€šÂ¬Ã‚Â"} ms</td><td>{formatDate(h.created_at)}</td></tr>)}</tbody></table></div> : <p className="muted-copy">Execution history will appear here.</p>}</section>
  </WorkspaceShell>;
}

export function SettingsPage() {
  const [profile, setProfile] = useState<Partial<ApiRecord>>({});
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [lastUpdated, setLastUpdated] = useState<Date | null>(null);
  const [connectionStatus, setConnectionStatus] = useState<"live" | "degraded" | "offline" | "checking">("checking");
  const inFlightRef = useRef(false);
  const hasLoadedRef = useRef(false);
  const [success, setSuccess] = useState("");
  const [passwords, setPasswords] = useState({ old_password: "", new_password: "", confirm_password: "" });
  const load = useCallback(async () => { try { setProfile(await api("/auth/profile/")); } catch (e) { setError(getError(e)); } finally { setLoading(false); } }, []);
  useEffect(() => { void Promise.resolve().then(() => load()); }, [load]);
  async function saveProfile(e: React.FormEvent) {
    e.preventDefault(); setSaving(true); setError(""); setSuccess("");
    try { const updated = await api<ApiRecord>("/auth/profile/update/", { method: "PATCH", body: JSON.stringify({ email: profile.email, display_name: profile.display_name, first_name: profile.first_name, last_name: profile.last_name }) }); setProfile((old) => ({ ...old, ...updated })); setSuccess("Profile updated successfully."); }
    catch (e) { setError(getError(e)); } finally { setSaving(false); }
  }
  async function changePassword(e: React.FormEvent) {
    e.preventDefault(); setSaving(true); setError(""); setSuccess("");
    try { await api("/auth/change-password/", { method: "POST", body: JSON.stringify(passwords) }); setPasswords({ old_password: "", new_password: "", confirm_password: "" }); setSuccess("Password changed successfully."); }
    catch (e) { setError(getError(e)); } finally { setSaving(false); }
  }
  return <WorkspaceShell title="Settings" subtitle="Manage your account profile and security preferences.">
    {error && <ErrorNote message={error} />}{success && <div className="notice notice-success"><CheckCircle2 size={17} />{success}</div>}
    {loading ? <LoadingLine /> : <div className="settings-grid"><form className="panel form-panel" onSubmit={saveProfile}><div className="panel-heading"><div><span className="eyebrow">ACCOUNT</span><h3>Profile details</h3></div><div className="settings-avatar">P</div></div><label className="field">Username<input value={profile.username || ""} disabled /></label><label className="field">Email<input type="email" value={profile.email || ""} onChange={(e) => setProfile({ ...profile, email: e.target.value })} /></label><label className="field">Display name<input value={profile.display_name || ""} onChange={(e) => setProfile({ ...profile, display_name: e.target.value })} /></label><div className="form-grid"><label className="field">First name<input value={profile.first_name || ""} onChange={(e) => setProfile({ ...profile, first_name: e.target.value })} /></label><label className="field">Last name<input value={profile.last_name || ""} onChange={(e) => setProfile({ ...profile, last_name: e.target.value })} /></label></div><button className="button button-primary" disabled={saving}>Save profile</button></form>
      <form className="panel form-panel" onSubmit={changePassword}><div className="panel-heading"><div><span className="eyebrow">SECURITY</span><h3>Change password</h3></div><ShieldAlert size={19} /></div><label className="field">Current password<input type="password" required value={passwords.old_password} onChange={(e) => setPasswords({ ...passwords, old_password: e.target.value })} /></label><label className="field">New password<input type="password" required minLength={8} value={passwords.new_password} onChange={(e) => setPasswords({ ...passwords, new_password: e.target.value })} /></label><label className="field">Confirm new password<input type="password" required value={passwords.confirm_password} onChange={(e) => setPasswords({ ...passwords, confirm_password: e.target.value })} /></label><button className="button button-secondary" disabled={saving}>Update password</button><div className="security-note"><ShieldAlert size={15} /> Use a unique password with at least 8 characters.</div></form></div>}
  </WorkspaceShell>;
}

export function ChatPage() {
  const [conversations, setConversations] = useState<ApiRecord[]>([]);
  const [activeId, setActiveId] = useState<string | null>(null);
  const [messages, setMessages] = useState<ApiRecord[]>([]);
  const [draft, setDraft] = useState("");
  const [loading, setLoading] = useState(true);
  const [sending, setSending] = useState(false);
  const [error, setError] = useState("");
  const [provider, setProvider] = useState("");
  const [historyOpen, setHistoryOpen] = useState(false);
  const messagesEndRef = useRef<HTMLDivElement | null>(null);

  const loadConversations = useCallback(async () => {
    try {
      const data = await api<ApiRecord>("/ai/conversations/");
      const list = Array.isArray(data) ? data : data?.results || [];
      setConversations(list);
      if (!activeId && list.length) setActiveId(list[0].id);
    } catch (e) {
      setError(getError(e));
    } finally {
      setLoading(false);
    }
  }, [activeId]);

  useEffect(() => {
    void Promise.resolve().then(() => loadConversations());
  }, [loadConversations]);

  useEffect(() => {
    if (!activeId) {
      void Promise.resolve().then(() => setMessages([]));
      return;
    }

    let cancelled = false;

    api<ApiRecord>(`/ai/conversations/${activeId}/`)
      .then((data) => {
        if (!cancelled) setMessages(data.messages || []);
      })
      .catch((e) => {
        if (!cancelled) setError(getError(e));
      });

    return () => {
      cancelled = true;
    };
  }, [activeId]);

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({
      behavior: sending ? "smooth" : "auto",
      block: "end",
    });
  }, [messages, sending]);

  async function newConversation() {
    if (sending) return;

    setError("");

    try {
      const conversation = await api<ApiRecord>("/ai/conversations/", {
        method: "POST",
        body: JSON.stringify({ title: "New conversation" }),
      });

      setConversations((old) => [conversation, ...old]);
      setActiveId(conversation.id);
      setMessages([]);
      setDraft("");
      setHistoryOpen(false);
    } catch (e) {
      setError(getError(e));
    }
  }

  async function sendMessage(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();

    const content = draft.trim();
    if (!content || sending) return;

    setSending(true);
    setError("");
    setDraft("");

    let conversationId = activeId;

    try {
      if (!conversationId) {
        const created = await api<ApiRecord>("/ai/conversations/", {
          method: "POST",
          body: JSON.stringify({ title: content.slice(0, 60) }),
        });

        conversationId = created.id;
        setActiveId(created.id);
        setConversations((old) => [created, ...old]);
      }

      setMessages((old) => [
        ...old,
        {
          id: `temp-${Date.now()}`,
          role: "user",
          content,
          created_at: new Date().toISOString(),
        },
      ]);

      const result = await api<ChatResponse>(
        `/ai/conversations/${conversationId}/chat/`,
        {
          method: "POST",
          body: JSON.stringify({
            content,
            ...(provider ? { provider } : {}),
          }),
        },
      );

      setMessages((old) => [
        ...old.filter((message) => !String(message.id).startsWith("temp-")),
        result.user_message,
        result.assistant_message,
      ]);

      await loadConversations();
    } catch (e) {
      setError(getError(e));
      setDraft(content);
    } finally {
      setSending(false);
    }
  }

  async function archiveConversation(id: string) {
    if (sending) return;

    try {
      await api(`/ai/conversations/${id}/archive/`, { method: "POST" });

      setConversations((old) => old.filter((item) => item.id !== id));

      if (activeId === id) {
        setActiveId(null);
        setMessages([]);
      }
    } catch (e) {
      setError(getError(e));
    }
  }

  return (
    <WorkspaceShell
      title="Main agent chat"
      subtitle="A focused workspace for thinking, building, and solving problems with OmniAI."
    >
      {error && <ErrorNote message={error} />}

      <div className="chat-layout">
        {historyOpen && (
          <button
            className="chat-history-scrim"
            aria-label="Close conversation history"
            onClick={() => setHistoryOpen(false)}
          />
        )}

        <aside className={`chat-sidebar ${historyOpen ? "chat-sidebar-open" : ""}`}>
          <div className="chat-sidebar-head">
            <div>
              <span className="eyebrow">YOUR SPACE</span>
              <strong>Conversations</strong>
            </div>
            <button
              className="icon-button bordered"
              onClick={() => void newConversation()}
              title="New conversation"
              aria-label="New conversation"
              disabled={sending}
            >
              <Plus size={16} />
            </button>
          </div>

          <button
            className="new-chat-button"
            onClick={() => void newConversation()}
            disabled={sending}
          >
            <Plus size={15} />
            New conversation
          </button>

          <div className="conversation-list">
            {loading ? (
              <LoadingLine />
            ) : conversations.length ? (
              conversations.map((conversation, index) => (
                <div
                  key={`conversation-${String(conversation.id ?? "missing")}-${index}`}
                  className={`conversation-item ${activeId === conversation.id ? "conversation-active" : ""}`}
                >
                  <button
                    onClick={() => {
                      setActiveId(conversation.id);
                      setHistoryOpen(false);
                    }}
                  >
                    <MessageSquare size={15} />
                    <span>{conversation.title || "New conversation"}</span>
                  </button>
                  <button
                    className="conversation-archive"
                    onClick={() => void archiveConversation(conversation.id)}
                    title="Archive conversation"
                    aria-label="Archive conversation"
                    disabled={sending}
                  >
                    <X size={13} />
                  </button>
                </div>
              ))
            ) : (
              <p className="chat-history-empty">
                Your conversations will appear here.
              </p>
            )}
          </div>

          <div className="chat-sidebar-foot">
            <span className="online-dot" />
            Private workspace
          </div>
        </aside>

        <section className="chat-main">
          <div className="chat-topline">
            <div className="chat-agent-identity">
              <button
                className="chat-history-toggle"
                onClick={() => setHistoryOpen((open) => !open)}
                aria-label="Toggle conversation history"
                aria-expanded={historyOpen}
              >
                <MessageSquare size={16} />
              </button>

              <div className="chat-agent-mark">
                <Sparkles size={16} />
              </div>

              <div className="chat-agent-copy">
                <strong>OmniAI Assistant</strong>
                <span><i className="online-dot" /> Ready to help</span>
              </div>
            </div>

            <label className="chat-provider-control">
              <span>MODEL</span>
              <select
                aria-label="AI provider"
                value={provider}
                onChange={(event) => setProvider(event.target.value)}
              >
                <option value="">Default</option>
                <option value="ollama">Ollama</option>
                <option value="cloudflare">Cloudflare</option>
              </select>
            </label>
          </div>

          <div className="chat-messages">
            {messages.length ? (
              messages.map((message, index) => (
                <div
                  className={`message-row ${message.role === "user" ? "message-user" : "message-assistant"}`}
                  key={`message-${String(message.id ?? "missing")}-${index}`}
                >
                  <div className="message-avatar">
                    {message.role === "user" ? "P" : <Sparkles size={16} />}
                  </div>

                  <div className="message-content">
                    <div className="message-meta">
                      {message.role === "user" ? "You" : "OmniAI"}
                      <span>
                        {message.created_at ? formatDate(message.created_at) : ""}
                      </span>
                    </div>

                    <div className="message-bubble" dir="auto">
                      <ReactMarkdown remarkPlugins={[remarkGfm]}>
                        {String(message.content ?? "")}
                      </ReactMarkdown>
                    </div>
                  </div>
                </div>
              ))
            ) : (
              <div className="chat-empty">
                <div className="chat-empty-orbit">
                  <div className="chat-empty-icon">
                    <Sparkles size={25} />
                  </div>
                </div>

                <span className="eyebrow">YOUR AI WORKSPACE</span>
                <h2>What would you like to work on?</h2>
                <p>
                  Bring an idea, a question, or a challenge.
                  OmniAI is ready to help you move forward.
                </p>

                <div className="prompt-suggestions">
                  {[
                    "Help me plan a software project",
                    "Explain a complex technical concept",
                    "Review code and suggest improvements",
                  ].map((suggestion) => (
                    <button
                      key={suggestion}
                      onClick={() => setDraft(suggestion)}
                    >
                      {suggestion}
                      <ArrowUpRight size={13} />
                    </button>
                  ))}
                </div>
              </div>
            )}

            {sending && (
              <div className="typing-indicator">
                <span />
                <span />
                <span />
                OmniAI is thinkingâ€¦
              </div>
            )}

            <div ref={messagesEndRef} />
          </div>

          <form className="chat-composer" onSubmit={sendMessage}>
            <textarea
              value={draft}
              onChange={(event) => setDraft(event.target.value)}
              placeholder="Message OmniAIâ€¦"
              rows={2}
              dir="auto"
              onKeyDown={(event) => {
                if (event.key === "Enter" && !event.shiftKey) {
                  event.preventDefault();
                  event.currentTarget.form?.requestSubmit();
                }
              }}
            />

            <div className="composer-footer">
              <span>
                <Command size={13} />
                Enter to send
                <span className="composer-divider">Â·</span>
                Shift + Enter for a new line
              </span>

              <button
                className="send-button"
                type="submit"
                disabled={!draft.trim() || sending}
                aria-label="Send message"
              >
                {sending ? (
                  <LoaderCircle size={17} className="spin" />
                ) : (
                  <Send size={17} />
                )}
              </button>
            </div>
          </form>
        </section>
      </div>
    </WorkspaceShell>
  );
}





