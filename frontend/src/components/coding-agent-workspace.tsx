"use client";

import Image from "next/image";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { AnimatePresence, motion } from "framer-motion";
import {
  Activity, ArrowDown, ArrowUp, CheckCircle2, CircleAlert,
  Clock3, Code2, Download, FolderKanban, LoaderCircle, Play, Plus,
  RefreshCw, ShieldCheck, Sparkles, Terminal, Wifi, WifiOff, X,
} from "lucide-react";
import {
  useCallback, useEffect, useRef, useState,
  type FormEvent, type KeyboardEvent,
} from "react";
import { api, getAccessToken, logout } from "@/lib/api";
import { consumeVoiceAgentCommand, announceVoiceResponse } from "@/lib/voice-command";


type ProjectRecord = {
  id: string;
  name: string;
  description?: string;
};
type ProjectListResponse = ProjectRecord[] | { results?: ProjectRecord[] };
type ExecutionResponse = {
  job_id: string;
  status: string;
  summary?: string;
  file_count?: number;
  runtime?: string;
  action?: string;
};
type JobRecord = {
  id: string;
  status: string;
  result?: {
    artifact?: {
      name?: string;
      format?: string;
      file_count?: number;
      archive_size?: number;
    };
    generation?: {
      summary?: string;
      file_count?: number;
      target_platform?: string;
      target_runtime?: string;
      language?: string;
      framework?: string;
    };
    execution?: unknown;
  } | null;
  error_code?: string;
  error_message?: string;
  started_at?: string | null;
  finished_at?: string | null;
};
type TerminalSession = { id: string; status: string };
type TerminalTicket = { ticket: string; expires_in: number };
type ChatMessage = {
  id: string;
  role: "user" | "assistant";
  content: string;
};

const TERMINAL_STATES = new Set([
  "succeeded", "failed", "timed_out", "cancelled",
]);

function inferMode(text: string): "guided" | "autonomous" {
  const guided =
    /step[\s-]?by[\s-]?step|one step at a time|show me each step|before each change|review each|مرحله به مرحله|گام به گام|قدم به قدم|قبل از هر تغییر|هر مرحله/i;
  return guided.test(text) ? "guided" : "autonomous";
}

function statusLabel(status: string) {
  const labels: Record<string, string> = {
    queued: "Queued",
    preparing: "Preparing environment",
    running: "Running",
    waiting_for_input: "Waiting for input",
    waiting_for_approval: "Waiting for approval",
    succeeded: "Completed",
    failed: "Failed",
    timed_out: "Timed out",
    cancelled: "Cancelled",
  };
  return labels[status] || status.replaceAll("_", " ");
}

function decodeBase64(value: string) {
  const binary = window.atob(value);
  const bytes = Uint8Array.from(binary, (char) => char.charCodeAt(0));
  return new TextDecoder().decode(bytes);
}

export function CodingAgentWorkspace() {
  const router = useRouter();
  const [authReady, setAuthReady] = useState(false);
  const [projects, setProjects] = useState<ProjectRecord[]>([]);
  const [projectId, setProjectId] = useState<string | null>(null);
  const [projectsLoading, setProjectsLoading] = useState(false);
  const [projectsError, setProjectsError] = useState("");
  const [showProjectCreate, setShowProjectCreate] = useState(false);
  const [newProjectName, setNewProjectName] = useState("");
  const [creatingProject, setCreatingProject] = useState(false);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [prompt, setPrompt] = useState("");
  const [busy, setBusy] = useState(false);
  const [job, setJob] = useState<JobRecord | null>(null);
  const [jobSummary, setJobSummary] = useState("");
  const [jobError, setJobError] = useState("");
  const [terminalStatus, setTerminalStatus] = useState<
    "disconnected" | "connecting" | "connected" | "error"
  >("disconnected");
  const [terminalOutput, setTerminalOutput] = useState(
    "OmniAI isolated terminal\nPython 3.14 sandbox · Local execution\n\nConnect to start a secure terminal session.\n",
  );
  const [terminalInput, setTerminalInput] = useState("");
  const [terminalSessionId, setTerminalSessionId] = useState<string | null>(null);
  const [terminalError, setTerminalError] = useState("");
  const [downloading, setDownloading] = useState(false);

  const socketRef = useRef<WebSocket | null>(null);
  const outputRef = useRef<HTMLDivElement | null>(null);
  const terminalInputRef = useRef<HTMLTextAreaElement | null>(null);
  const loadProjects = useCallback(async () => {
    setProjectsLoading(true);
    setProjectsError("");

    try {
      const response = await api<ProjectListResponse>("/projects/");
      const list = Array.isArray(response) ? response : response.results ?? [];

      setProjects(list);
      setProjectId((current) => {
        if (current && list.some((project) => project.id === current)) {
          return current;
        }
        return list[0]?.id ?? null;
      });
    } catch (error) {
      setProjectsError(
        error instanceof Error ? error.message : "Could not load your projects.",
      );
    } finally {
      setProjectsLoading(false);
    }
  }, []);

  useEffect(() => {
    if (!getAccessToken()) {
      router.replace("/login");
      return;
    }

    setAuthReady(true);
  }, [router]);

  useEffect(() => {
    if (authReady) void loadProjects();
  }, [authReady, loadProjects]);

  useEffect(() => {
    const node = outputRef.current;
    if (node) node.scrollTop = node.scrollHeight;
  }, [terminalOutput]);

  useEffect(() => {
    return () => {
      socketRef.current?.close();
      socketRef.current = null;
    };
  }, []);

  useEffect(() => {
    if (!job?.id || TERMINAL_STATES.has(job.status)) return;

    let active = true;
    const poll = async () => {
      try {
        const latest = await api<JobRecord>(`/sandbox/jobs/${job.id}/`);
        if (!active) return;
        setJob(latest);

        if (latest.status === "succeeded") {
          setMessages((current) => [
            ...current,
            {
              id: `job-${latest.id}`,
              role: "assistant",
              content: "The sandbox job completed successfully. Your project artifact is ready to download.",
            },
          ]);
        } else if (
          ["failed", "timed_out", "cancelled"].includes(latest.status)
        ) {
          setJobError(latest.error_message || latest.error_code || statusLabel(latest.status));
        }
      } catch (error) {
        if (active) {
          setJobError(error instanceof Error ? error.message : "Could not refresh job status.");
        }
      }
    };

    const timer = window.setInterval(poll, 1800);
    void poll();

    return () => {
      active = false;
      window.clearInterval(timer);
    };
  }, [job?.id, job?.status]);

  const connectTerminal = useCallback(async () => {
    if (terminalStatus === "connecting" || terminalStatus === "connected") return;

    if (!projectId) {
      setTerminalStatus("error");
      setTerminalError("Select or create a project before connecting the terminal.");
      return;
    }

    setTerminalStatus("connecting");
    setTerminalError("");
    setTerminalOutput((value) => `${value}\nConnecting to isolated sandbox...\n`);

    try {
      let activeSessionId = terminalSessionId;

      if (!activeSessionId) {
        const session = await api<TerminalSession>("/sandbox/terminal/sessions/", {
          method: "POST",
          body: JSON.stringify({ project_id: projectId }),
        });

        if (!session?.id) throw new Error("Terminal session was not created.");

        activeSessionId = session.id;
        setTerminalSessionId(activeSessionId);
      }

      const ticketData = await api<TerminalTicket>(
        `/sandbox/terminal/sessions/${activeSessionId}/ticket/`,
        { method: "POST" },
      );

      if (!ticketData?.ticket) throw new Error("Terminal ticket was not issued.");

      const scheme = window.location.protocol === "https:" ? "wss:" : "ws:";
      const backendHost = `${window.location.hostname}:8000`;
      const socket = new WebSocket(
        `${scheme}//${backendHost}/ws/sandbox/terminal/${activeSessionId}/`,
        ["omniai.terminal.v1", `omniai.ticket.${ticketData.ticket}`],
      );

      socketRef.current = socket;

      socket.onopen = () => {
        setTerminalStatus("connected");
        setTerminalOutput((value) => `${value}Connected. Secure terminal is ready.\n`);
        socket.send(JSON.stringify({ type: "resize", cols: 100, rows: 28 }));
      };

      socket.onmessage = (event) => {
        try {
          const data = JSON.parse(event.data) as {
            type: string;
            data?: string;
            encoding?: string;
            exit_code?: number;
            code?: string;
          };

          if (data.type === "ready") {
            setTerminalOutput((value) => `${value}Sandbox shell ready.\n`);
          } else if (data.type === "output" && data.data) {
            const decoded = data.encoding === "base64"
              ? decodeBase64(data.data)
              : data.data;
            setTerminalOutput((value) => value + decoded);
          } else if (data.type === "exit") {
            setTerminalOutput((value) => `${value}\nProcess exited (${data.exit_code ?? "unknown"}).\n`);
          } else if (data.type === "error") {
            setTerminalError(data.code || "Terminal connection error.");
            setTerminalStatus("error");
          }
        } catch {
          setTerminalOutput((value) => `${value}\n[Unable to decode terminal event]\n`);
        }
      };

      socket.onerror = () => {
        setTerminalStatus("error");
        setTerminalError("WebSocket connection failed. Check that Django and the terminal services are running.");
      };

      socket.onclose = () => {
        setTerminalStatus((current) =>
          current === "error" ? "error" : "disconnected",
        );
        socketRef.current = null;
      };
    } catch (error) {
      setTerminalStatus("error");
      setTerminalError(error instanceof Error ? error.message : "Terminal connection failed.");
    }
  }, [projectId, terminalStatus, terminalSessionId]);

  const stopTerminal = useCallback(async () => {
    const activeSessionId = terminalSessionId;

    if (activeSessionId) {
      try {
        await api(
          `/sandbox/terminal/sessions/${activeSessionId}/stop/`,
          { method: "POST" },
        );
      } catch (error) {
        setTerminalStatus("error");
        setTerminalError(
          error instanceof Error
            ? error.message
            : "Failed to stop terminal session.",
        );
        return;
      }
    }

    const socket = socketRef.current;
    socketRef.current = null;
    socket?.close();

    setTerminalStatus("disconnected");
    setTerminalOutput((value) => `${value}
Terminal session closed.
`);
    setTerminalSessionId(null);
  }, [terminalSessionId]);

  const createProject = async (event: FormEvent) => {
    event.preventDefault();
    const name = newProjectName.trim();

    if (!name || creatingProject) return;

    setCreatingProject(true);
    setProjectsError("");

    try {
      const project = await api<ProjectRecord>("/projects/", {
        method: "POST",
        body: JSON.stringify({
          name,
          description: "Created from the OmniAI Coding Agent workspace.",
        }),
      });

      if (!project?.id) {
        throw new Error("Project creation returned no project ID.");
      }

      setProjects((current) => [
        project,
        ...current.filter((item) => item.id !== project.id),
      ]);
      setProjectId(project.id);
      setNewProjectName("");
      setShowProjectCreate(false);
      setJob(null);
      setJobSummary("");
      setJobError("");
      setTerminalError("");
      setTerminalOutput(
        `OmniAI isolated terminal\\nProject: ${project.name}\\n\\nConnect to start a secure terminal session.\\n`,
      );
    } catch (error) {
      setProjectsError(
        error instanceof Error ? error.message : "Could not create the project.",
      );
    } finally {
      setCreatingProject(false);
    }
  };

  const handleProjectChange = (nextProjectId: string) => {
    if (!nextProjectId || nextProjectId === projectId) return;

    socketRef.current?.close();
    socketRef.current = null;
    setTerminalSessionId(null);
    setTerminalStatus("disconnected");
    setTerminalError("");
    setTerminalInput("");
    setTerminalOutput(
      "OmniAI isolated terminal\\nProject changed. Connect to start a new secure session.\\n",
    );

    setProjectId(nextProjectId);
    setJob(null);
    setJobSummary("");
    setJobError("");
  };

  const sendTerminalCommand = useCallback(() => {
    const socket = socketRef.current;
    const command = terminalInput;
    if (!command.trim() || !socket || socket.readyState !== WebSocket.OPEN) return;

    socket.send(JSON.stringify({ type: "input", data: `${command}\r` }));
    setTerminalOutput((value) => `${value}\n$ ${command}\n`);
    setTerminalInput("");
  }, [terminalInput]);

  const submitPrompt = async (
    event?: FormEvent,
    voiceCommand?: string,
  ) => {
    event?.preventDefault();
    const content = (voiceCommand ?? prompt).trim();
    if (!content || busy) return;

    let activeProjectId = projectId;

    if (!activeProjectId && voiceCommand) {
      try {
        const createdProject = await api<ProjectRecord>("/projects/", {
          method: "POST",
          body: JSON.stringify({
            name: "Voice Coding Project",
            description: "Created automatically for a voice coding request.",
          }),
        });

        if (!createdProject?.id) {
          throw new Error("Project creation returned no project ID.");
        }

        activeProjectId = createdProject.id;
        setProjects((current) => [createdProject, ...current]);
        setProjectId(createdProject.id);
      } catch (error) {
        const message = error instanceof Error ? error.message : "Project creation failed.";
        setJobError(message);
        announceVoiceResponse(`???? ????? ?????? ???: ${message}`);
        return;
      }
    }

    if (!activeProjectId) {
      setJobError("Select or create a project before sending a coding request.");
      announceVoiceResponse("????? ?? ????? ?? ????? ????? ?????? ?? ????? ??.");
      return;
    }

    const userMessage: ChatMessage = {
      id: crypto.randomUUID(),
      role: "user",
      content,
    };
    setMessages((current) => [...current, userMessage]);
    setPrompt("");
    setBusy(true);
    setJobError("");
    setJob(null);
    setJobSummary("");

    try {
      const mode = inferMode(content);

      const response = await api<ExecutionResponse>(
        `/ai/coding/projects/${activeProjectId}/execute/`,
        {
          method: "POST",
          body: JSON.stringify({
            goal: content,
            mode,
            constraints: [
              "Use safe relative file paths only.",
              "Do not perform deployment or external destructive operations.",
              "Infer the appropriate platform and runtime from the request.",
              "Generate a complete, coherent multi-file source project.",
              "Use safe relative file paths only.",
            ],
          }),
        },
      );

      setJobSummary(response.summary || "The Coding Agent prepared a sandbox execution job.");
      setJob({
        id: response.job_id,
        status: response.status || "queued",
      });

      if (voiceCommand) {
        announceVoiceResponse(
          "??????? ???????????? ??? ?? ? ?? ?? ????? ???? ?????? ???? ????.",
        );
      }

      setMessages((current) => [
        ...current,
        {
          id: crypto.randomUUID(),
          role: "assistant",
          content: `${response.summary || "Your project generation and packaging request has been queued."}\n\nGenerated files: ${response.file_count ?? "—"} · Runtime: ${response.runtime || "Python"} · Workflow: ${mode === "guided" ? "Step-by-step" : "Autonomous"}.`,
        },
      ]);
    } catch (error) {
      const message = error instanceof Error ? error.message : "The request could not be executed.";
      setJobError(message);
      if (voiceCommand) {
        announceVoiceResponse(`??? ??????? ??????? ?????? ???: ${message}`);
      }
      setMessages((current) => [
        ...current,
        { id: crypto.randomUUID(), role: "assistant", content: `I couldn't start this execution: ${message}` },
      ]);
    } finally {
      setBusy(false);
    }
  };

  useEffect(() => {
    if (!authReady || projectsLoading || busy) return;

    const command = consumeVoiceAgentCommand("coding");
    if (!command) return;

    void submitPrompt(undefined, command.prompt);
  }, [authReady, projectsLoading]);

  const downloadArtifact = async () => {
    if (!job?.id) return;
    setDownloading(true);

    try {
      const token = getAccessToken();
      const response = await fetch(`/api/sandbox/jobs/${job.id}/artifact/`, {
        headers: token ? { Authorization: `Bearer ${token}` } : {},
        cache: "no-store",
      });

      if (!response.ok) {
        const body = await response.text();
        throw new Error(body || `Download failed (${response.status}).`);
      }

      const blob = await response.blob();
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = `omniai-project-${job.id}.zip`;
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
      URL.revokeObjectURL(url);
    } catch (error) {
      setJobError(error instanceof Error ? error.message : "Artifact download failed.");
    } finally {
      setDownloading(false);
    }
  };

  const handleLogout = async () => {
    try {
      await logout();
    } finally {
      router.replace("/login");
    }
  };

  const handlePromptKey = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      void submitPrompt();
    }
  };

  if (!authReady) {
    return (
      <div className="coding-auth-loading">
        <div className="coding-auth-orb" />
        <span>Preparing Coding Agent...</span>
      </div>
    );
  }

  return (
    <div className="coding-standalone">
      <header className="coding-standalone-header">
        <Link href="/agents" className="coding-back-link">
          <ArrowDown size={16} />
          <span>OmniAI</span>
        </Link>

        <div className="coding-standalone-brand">
          <Image
            src="/agents/coding-agent-logo.png"
            alt="Coding Agent"
            width={38}
            height={38}
          />
          <div>
            <strong>CODING AGENT</strong>
            <span>OMNIAI ENGINEERING</span>
          </div>
        </div>

        <div className="coding-header-actions">
          <span className="coding-session-indicator">
            <span /> SECURE SESSION
          </span>
          <button
            type="button"
            className="coding-logout-button"
            onClick={() => void handleLogout()}
          >
            Sign out
          </button>
        </div>
      </header>

      <section className="coding-project-bar" aria-label="Project selector">
        <div className="coding-project-info">
          <span className="coding-project-icon"><FolderKanban size={17} /></span>
          <div className="coding-project-copy">
            <span className="coding-project-kicker">ACTIVE PROJECT</span>
            <strong>
              {projectsLoading && projects.length === 0
                ? "Loading projects..."
                : projects.find((project) => project.id === projectId)?.name ||
                  "No project selected"}
            </strong>
          </div>
        </div>

        <div className="coding-project-controls">
          <select
            aria-label="Select project"
            value={projectId ?? ""}
            onChange={(event) => handleProjectChange(event.target.value)}
            disabled={
              projectsLoading ||
              busy ||
              terminalStatus === "connecting" ||
              terminalStatus === "connected" ||
              Boolean(job && !TERMINAL_STATES.has(job.status))
            }
          >
            <option value="" disabled>
              {projects.length ? "Select a project" : "No projects available"}
            </option>
            {projects.map((project) => (
              <option key={project.id} value={project.id}>
                {project.name}
              </option>
            ))}
          </select>

          <button
            type="button"
            className="coding-project-icon-button"
            onClick={() => void loadProjects()}
            disabled={projectsLoading}
            aria-label="Refresh projects"
            title="Refresh projects"
          >
            <RefreshCw size={15} className={projectsLoading ? "coding-spin" : ""} />
          </button>

          <button
            type="button"
            className="coding-project-create-button"
            onClick={() => {
              setShowProjectCreate((current) => !current);
              setProjectsError("");
            }}
          >
            <Plus size={15} />
            New project
          </button>
        </div>

        {showProjectCreate && (
          <form className="coding-project-create-form" onSubmit={createProject}>
            <input
              autoFocus
              value={newProjectName}
              onChange={(event) => setNewProjectName(event.target.value)}
              maxLength={120}
              placeholder="Enter project name..."
              aria-label="New project name"
              required
            />
            <button type="submit" disabled={creatingProject || !newProjectName.trim()}>
              {creatingProject ? (
                <LoaderCircle size={14} className="coding-spin" />
              ) : (
                <Plus size={14} />
              )}
              Create
            </button>
            <button
              type="button"
              className="coding-project-cancel"
              onClick={() => {
                setShowProjectCreate(false);
                setNewProjectName("");
              }}
            >
              Cancel
            </button>
          </form>
        )}

        {projectsError && (
          <p className="coding-project-error" role="alert">{projectsError}</p>
        )}
        {!projectsLoading && projects.length === 0 && !projectsError && (
          <p className="coding-project-hint">
            Create your first project to start using Coding Agent.
          </p>
        )}
      </section>

      <div className="coding-workspace">
        <motion.header
          className="coding-hero"
          initial={{ opacity: 0, y: 14 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.55 }}
        >
          <div className="coding-hero-brand">
            <div className={`coding-logo-wrap ${busy || job?.status === "running" ? "is-active" : ""}`}>
              <span className="coding-logo-halo" />
              <span className="coding-logo-orbit coding-logo-orbit-one" />
              <span className="coding-logo-orbit coding-logo-orbit-two" />
              <Image
                src="/agents/coding-agent-logo.png"
                alt="OmniAI Coding Agent"
                width={88}
                height={88}
                priority
                className="coding-hero-logo"
              />
            </div>
            <div>
              <div className="coding-eyebrow"><span className="coding-live-dot" /> SOFTWARE ENGINEERING AGENT</div>
              <h2>Build something <span>extraordinary.</span></h2>
              <p>From an idea to a tested, downloadable project.</p>
            </div>
          </div>
          <div className="coding-hero-meta">
            <span><ShieldCheck size={14} /> Isolated execution</span>
            <span><Code2 size={14} /> Multi-platform project generation</span>
          </div>
        </motion.header>

        <div className="coding-main-grid">
          <section className="coding-conversation-panel">
            <div className="coding-panel-heading">
              <div>
                <span className="coding-section-kicker">YOUR WORKSPACE</span>
                <h3>Conversation</h3>
              </div>
              <span className="coding-secure-label"><Activity size={13} /> LIVE WORKSPACE</span>
            </div>

            <div className="coding-messages" aria-live="polite">
              {messages.length === 0 && (
                <motion.div
                  className="coding-empty-state"
                  initial={{ opacity: 0, scale: 0.97 }}
                  animate={{ opacity: 1, scale: 1 }}
                  transition={{ duration: 0.45 }}
                >
                  <div className="coding-empty-icon"><Sparkles size={24} /></div>
                  <h3>What are we building today?</h3>
                  <p>Describe the outcome. I’ll infer whether you want a guided walkthrough or an autonomous build.</p>
                  <div className="coding-suggestions">
                    {[
                      "Build a Python REST API with authentication and tests.",
                      "Create a CLI tool that organizes files by type.",
                      "Debug this error and explain every step before changing anything.",
                    ].map((suggestion) => (
                      <button key={suggestion} onClick={() => setPrompt(suggestion)} className="coding-suggestion">
                        <span>{suggestion}</span><ArrowUp size={14} />
                      </button>
                    ))}
                  </div>
                </motion.div>
              )}

              <AnimatePresence initial={false}>
                {messages.map((message) => (
                  <motion.article
                    key={message.id}
                    className={`coding-message coding-message-${message.role}`}
                    initial={{ opacity: 0, y: 13, filter: "blur(5px)" }}
                    animate={{ opacity: 1, y: 0, filter: "blur(0px)" }}
                    exit={{ opacity: 0, y: -8 }}
                    transition={{ duration: 0.28 }}
                  >
                    <div className="coding-message-avatar">
                      {message.role === "assistant"
                        ? <Image src="/agents/coding-agent-logo.png" alt="" width={27} height={27} />
                        : <span>Y</span>}
                    </div>
                    <div className="coding-message-body">
                      <div className="coding-message-author">{message.role === "assistant" ? "CODING AGENT" : "YOU"}</div>
                      <p>{message.content}</p>
                    </div>
                  </motion.article>
                ))}
              </AnimatePresence>

              <AnimatePresence>
                {busy && (
                  <motion.div
                    className="coding-thinking"
                    initial={{ opacity: 0, y: 8 }}
                    animate={{ opacity: 1, y: 0 }}
                    exit={{ opacity: 0 }}
                  >
                    <div className="coding-thinking-orb"><Image src="/agents/coding-agent-logo.png" alt="" width={30} height={30} /></div>
                    <div><strong>Engineering your request</strong><span className="coding-thinking-dots"><i /><i /><i /></span></div>
                  </motion.div>
                )}
              </AnimatePresence>
            </div>

            <form className="coding-composer" onSubmit={submitPrompt}>
              <textarea
                value={prompt}
                onChange={(event) => setPrompt(event.target.value)}
                onKeyDown={handlePromptKey}
                placeholder="Describe an app, feature, bug, or project..."
                rows={3}
                maxLength={20000}
                disabled={busy}
              />
              <div className="coding-composer-footer">
                <span><Sparkles size={13} /> Natural language · Adaptive workflow</span>
                <button type="submit" disabled={!prompt.trim() || busy} aria-label="Send coding request">
                  {busy ? <LoaderCircle className="coding-spin" size={18} /> : <ArrowUp size={19} />}
                </button>
              </div>
            </form>
          </section>

          <aside className="coding-runtime-column">
            <section className="coding-runtime-card">
              <div className="coding-panel-heading">
                <div><span className="coding-section-kicker">EXECUTION ENGINE</span><h3>Build status</h3></div>
                <span className={`coding-status-indicator ${job?.status === "running" ? "active" : ""}`} />
              </div>

              {!job && !busy && (
                <div className="coding-runtime-empty">
                  <div className="coding-runtime-empty-icon"><Activity size={20} /></div>
                  <strong>Ready when you are</strong>
                  <p>Your execution lifecycle and deliverables will appear here.</p>
                </div>
              )}

              {busy && (
                <div className="coding-job-progress">
                  <LoaderCircle className="coding-spin" size={22} />
                  <div><strong>Preparing your project</strong><span>Validating request and creating sandbox job...</span></div>
                </div>
              )}

              {job && (
                <motion.div className="coding-job-details" initial={{ opacity: 0 }} animate={{ opacity: 1 }}>
                  <div className="coding-job-status">
                    <span className="coding-job-status-icon">
                      {job.status === "succeeded" ? <CheckCircle2 size={18} /> :
                        TERMINAL_STATES.has(job.status) ? <CircleAlert size={18} /> :
                          <LoaderCircle className="coding-spin" size={18} />}
                    </span>
                    <div><strong>{statusLabel(job.status)}</strong><small>Job {job.id.slice(0, 8)}</small></div>
                  </div>
                  <div className="coding-progress-track"><motion.span
                    initial={{ width: "4%" }}
                    animate={{ width: job.status === "succeeded" ? "100%" : TERMINAL_STATES.has(job.status) ? "100%" : "58%" }}
                    transition={{ duration: 0.7 }}
                  /></div>
                  {jobSummary && <p className="coding-job-summary">{jobSummary}</p>}
                  {jobError && <p className="coding-job-error">{jobError}</p>}
                  {job.result?.artifact?.format === "zip" && (
                    <button className="coding-download-button" onClick={() => void downloadArtifact()} disabled={downloading}>
                      {downloading ? <LoaderCircle className="coding-spin" size={16} /> : <Download size={16} />}
                      Download project ZIP
                    </button>
                  )}
                  <div className="coding-job-meta"><Clock3 size={13} /> Status refreshes automatically</div>
                </motion.div>
              )}
            </section>

            <section className="coding-terminal-card">
              <div className="coding-terminal-heading">
                <div><span className="coding-section-kicker">LOCAL SANDBOX</span><h3><Terminal size={17} /> Terminal</h3></div>
                <span className={`coding-terminal-connection coding-terminal-${terminalStatus}`}>
                  {terminalStatus === "connected" ? <Wifi size={13} /> : <WifiOff size={13} />}
                  {terminalStatus}
                </span>
              </div>

              <div className="coding-terminal-window">
                <div className="coding-terminal-bar">
                  <div><i /><i /><i /></div>
                  <span>omniai — isolated shell</span>
                  {terminalStatus === "connected" && <span className="coding-terminal-live">LIVE</span>}
                </div>
                <div ref={outputRef} className="coding-terminal-output">
                  <pre>{terminalOutput}</pre>
                  {terminalStatus === "connected" && <span className="coding-terminal-cursor" />}
                </div>
                <div className="coding-terminal-input-row">
                  <span>$</span>
                  <textarea
                    ref={terminalInputRef}
                    rows={1}
                    value={terminalInput}
                    onChange={(event) => setTerminalInput(event.target.value)}
                    onKeyDown={(event) => {
                      if (event.key === "Enter" && !event.shiftKey) {
                        event.preventDefault();
                        sendTerminalCommand();
                      }
                    }}
                    placeholder={terminalStatus === "connected" ? "Enter a command..." : "Connect terminal first"}
                    disabled={terminalStatus !== "connected"}
                  />
                  <button onClick={sendTerminalCommand} disabled={terminalStatus !== "connected" || !terminalInput.trim()} aria-label="Run terminal command">
                    <ArrowUp size={15} />
                  </button>
                </div>
              </div>

              {terminalError && <p className="coding-terminal-error">{terminalError}</p>}
              <div className="coding-terminal-actions">
                {terminalStatus === "connected" ? (
                  <button className="coding-terminal-stop" onClick={() => void stopTerminal()}><X size={14} /> Close session</button>
                ) : (
                  <button className="coding-terminal-connect" onClick={() => void connectTerminal()} disabled={terminalStatus === "connecting"}>
                    {terminalStatus === "connecting" ? <LoaderCircle className="coding-spin" size={15} /> : <Play size={14} />}
                    {terminalStatus === "connecting" ? "Connecting..." : "Connect terminal"}
                  </button>
                )}
                <span><ShieldCheck size={13} /> Isolated · 30 min session limit</span>
              </div>
            </section>
          </aside>
        </div>

        <footer className="coding-capability-note">
          <ShieldCheck size={15} />
          <span>Execution is isolated. Python runtime is currently enabled; additional language runtimes and native build targets will be enabled as their sandbox images become available.</span>
        </footer>
      </div>
    </div>
  );
}


