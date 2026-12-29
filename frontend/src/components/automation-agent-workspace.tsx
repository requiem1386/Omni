"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { useRouter } from "next/navigation";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import {
  Activity, Plus, RefreshCw, Play, Pause, Trash2, Save,
  Workflow, Clock3, CheckCircle2, AlertCircle, ListChecks,
  ChevronRight, ShieldCheck, CalendarClock, LogOut,
} from "lucide-react";
import { api, getAccessToken, logout } from "@/lib/api";

type RecordItem = {
  id: string;
  title?: string;
  name?: string;
  goal?: string;
  description?: string;
  status?: string;
  priority?: string;
  step_count?: number;
  workflow?: string;
  workflow_title?: string;
  agent_type?: string;
  action?: string;
  instruction?: string;
  input_data?: Record<string, unknown>;
  depends_on?: string[];
  order?: number;
  requires_confirmation?: boolean;
  frequency?: string;
  local_time?: string;
  timezone?: string;
  error_message?: string;
  result?: unknown;
  context?: Record<string, unknown>;
  started_at?: string;
  completed_at?: string;
  is_active?: boolean;
  run_at?: string;
  created_at?: string;
  level?: string;
  message?: string;
};

const agents = [
  "general", "research", "coding", "content", "creative_studio",
  "social_media", "file_management",
  "automation", "browser", "communication",
];

const actions: Record<string, string[]> = {
  general: ["general.answer", "respond", "analyze", "summarize", "process"],
  research: ["research_topic", "research.analyze", "research.summarize"],
  coding: ["coding.generate", "write_code", "code_review", "debug_code"],
  content: ["content.generate", "generate"],
  creative_studio: ["content.generate", "generate", "creative_studio.research", "research"],
  social_media: ["social_media.strategy", "create_content_calendar", "draft_social_post",
    "gmail.list_messages", "gmail.process_message", "gmail.create_reply_draft", "gmail.send_draft"],

  file_management: ["plan_file_organization", "file_management.write_file", "file_management.delete_file"],
  automation: ["design_workflow", "automation.schedule"],
  browser: ["analyze_supplied_webpage", "browser.search", "browser.navigate"],
  communication: ["draft_email", "draft_message", "send_email", "send_message"],
};

const panel: React.CSSProperties = {
  background: "rgba(19,20,38,.82)", border: "1px solid rgba(153,139,255,.16)",
  borderRadius: 18, padding: 20,
};
const field: React.CSSProperties = {
  width: "100%", background: "#101120", border: "1px solid #34334e",
  borderRadius: 10, padding: "11px 13px", color: "#f4f2ff",
  outline: "none", fontSize: 13,
};
const button: React.CSSProperties = {
  border: "1px solid rgba(160,145,255,.28)", borderRadius: 10,
  padding: "10px 14px", background: "rgba(130,103,255,.15)",
  color: "#eeeaff", cursor: "pointer", display: "inline-flex",
  alignItems: "center", gap: 7, fontSize: 13,
};

function Status({ value }: { value?: string }) {
  const v = value || "unknown";
  const color = v === "completed" || v === "active" ? "#58d6a5"
    : v === "failed" ? "#ff777f"
    : v === "running" || v === "awaiting_confirmation" ? "#67cfff" : "#b9addf";
  return <span style={{
    color, background: `${color}18`, border: `1px solid ${color}35`,
    borderRadius: 30, padding: "4px 9px", fontSize: 11,
  }}>{v.replaceAll("_", " ")}</span>;
}

export function AutomationAgentWorkspace() {
  const router = useRouter();
  const [authReady, setAuthReady] = useState(false);
  const [items, setItems] = useState<RecordItem[]>([]);
  const [selected, setSelected] = useState<RecordItem | null>(null);
  const [steps, setSteps] = useState<RecordItem[]>([]);
  const [runs, setRuns] = useState<RecordItem[]>([]);
  const [schedules, setSchedules] = useState<RecordItem[]>([]);
  const [selectedRun, setSelectedRun] = useState<RecordItem | null>(null);
  const [logs, setLogs] = useState<RecordItem[]>([]);
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const [title, setTitle] = useState("");
  const [goal, setGoal] = useState("");
  const [description, setDescription] = useState("");
  const [priority, setPriority] = useState("normal");

  const [stepId, setStepId] = useState("");
  const [stepName, setStepName] = useState("");
  const [stepDescription, setStepDescription] = useState("");
  const [agentType, setAgentType] = useState("general");
  const [action, setAction] = useState("general.answer");
  const [instruction, setInstruction] = useState("");
  const [inputData, setInputData] = useState("{}");
  const [dependencies, setDependencies] = useState<string[]>([]);
  const [stepOrder, setStepOrder] = useState("0");
  const [confirmation, setConfirmation] = useState(false);
  const [stepStatus, setStepStatus] = useState("active");

  const [scheduleFrequency, setScheduleFrequency] = useState("daily");
  const [scheduleTime, setScheduleTime] = useState("09:00");
  const [scheduleTimezone, setScheduleTimezone] = useState("Asia/Tehran");
  const [scheduleName, setScheduleName] = useState("Daily automation");

  const loadWorkflows = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const data = await api<RecordItem[]>("/workflows/");
      setItems(Array.isArray(data) ? data : []);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not load workflows.");
    } finally {
      setLoading(false);
    }
  }, []);

  const loadDetails = useCallback(async (workflow: RecordItem) => {
    setSelected(workflow);
    setSelectedRun(null);
    setLogs([]);
    setError("");
    try {
      const [stepData, runData, scheduleData] = await Promise.all([
        api<RecordItem[]>(`/workflows/${workflow.id}/steps/`),
        api<RecordItem[]>(`/workflows/${workflow.id}/runs/`),
        api<RecordItem[]>(`/workflows/${workflow.id}/schedules/`),
      ]);
      setSteps(Array.isArray(stepData) ? stepData : []);
      setRuns(Array.isArray(runData) ? runData : []);
      setSchedules(Array.isArray(scheduleData) ? scheduleData : []);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not load workflow details.");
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
    if (authReady) void loadWorkflows();
  }, [authReady, loadWorkflows]);

  const activeCount = useMemo(
    () => items.filter((item) => item.status === "active").length, [items]
  );
  const completedRuns = useMemo(
    () => runs.filter((run) => run.status === "completed").length, [runs]
  );

  const createWorkflow = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!title.trim() || !goal.trim()) return;
    setSaving(true);
    setError("");
    try {
      const created = await api<RecordItem>("/workflows/", {
        method: "POST",
        body: JSON.stringify({ title, goal, description, priority, configuration: {} }),
      });
      setTitle(""); setGoal(""); setDescription("");
      await loadWorkflows();
      await loadDetails(created);
      setNotice("Workflow created.");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Workflow creation failed.");
    } finally { setSaving(false); }
  };

  const saveStep = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!selected || !stepName.trim() || !instruction.trim()) return;
    let parsed: Record<string, unknown>;
    try {
      parsed = JSON.parse(inputData);
      if (!parsed || Array.isArray(parsed) || typeof parsed !== "object") {
        throw new Error("Input must be a JSON object.");
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : "Invalid JSON input.");
      return;
    }
    setSaving(true); setError("");
    try {
      const payload = {
        name: stepName, description: stepDescription, agent_type: agentType,
        action, instruction, input_data: parsed, depends_on_ids: dependencies,
        order: Number(stepOrder), requires_confirmation: confirmation, status: stepStatus,
      };
      if (stepId) {
        await api(`/workflows/${selected.id}/steps/${stepId}/`, {
          method: "PATCH", body: JSON.stringify(payload),
        });
      } else {
        await api(`/workflows/${selected.id}/steps/`, {
          method: "POST", body: JSON.stringify(payload),
        });
      }
      resetStep();
      await loadDetails(selected);
      setNotice("Step saved.");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Step could not be saved.");
    } finally { setSaving(false); }
  };

  const resetStep = () => {
    setStepId(""); setStepName(""); setStepDescription("");
    setAgentType("general"); setAction("general.answer");
    setInstruction(""); setInputData("{}"); setDependencies([]);
    setStepOrder(String(steps.length)); setConfirmation(false); setStepStatus("active");
  };

  const editStep = (step: RecordItem) => {
    setStepId(step.id); setStepName(step.name || "");
    setStepDescription(step.description || "");
    setAgentType(step.agent_type || "general");
    setAction(step.action || "general.answer");
    setInstruction(step.instruction || "");
    setInputData(JSON.stringify(step.input_data || {}, null, 2));
    setDependencies(step.depends_on || []);
    setStepOrder(String(step.order ?? 0));
    setConfirmation(Boolean(step.requires_confirmation));
    setStepStatus(step.status || "active");
  };

  const deleteStep = async (step: RecordItem) => {
    if (!selected || !window.confirm(`Delete step "${step.name}"?`)) return;
    try {
      await api(`/workflows/${selected.id}/steps/${step.id}/`, { method: "DELETE" });
      await loadDetails(selected);
      setNotice("Step deleted.");
    } catch (e) { setError(e instanceof Error ? e.message : "Delete failed."); }
  };

  const changeWorkflowStatus = async () => {
    if (!selected) return;
    const actionName = selected.status === "active" ? "pause" : "activate";
    setError("");
    try {
      await api(`/workflows/${selected.id}/status/`, {
        method: "POST", body: JSON.stringify({ action: actionName }),
      });
      await loadWorkflows();
      const updated = { ...selected, status: actionName === "pause" ? "paused" : "active" };
      await loadDetails(updated);
      setNotice(`Workflow ${actionName}d.`);
    } catch (e) { setError(e instanceof Error ? e.message : "Status update failed."); }
  };

  const runWorkflow = async () => {
    if (!selected) return;
    setError("");
    try {
      await api(`/workflows/${selected.id}/runs/`, {
        method: "POST", body: JSON.stringify({ context: {} }),
      });
      await loadDetails(selected);
      setNotice("Workflow execution queued.");
    } catch (e) { setError(e instanceof Error ? e.message : "Could not start workflow."); }
  };

  const inspectRun = async (run: RecordItem) => {
    setSelectedRun(run);
    try {
      const [detail, logData] = await Promise.all([
        api<RecordItem>(`/workflows/runs/${run.id}/`),
        api<RecordItem[]>(`/workflows/runs/${run.id}/logs/`),
      ]);
      setSelectedRun(detail);
      setLogs(Array.isArray(logData) ? logData : []);
    } catch (e) { setError(e instanceof Error ? e.message : "Could not load run details."); }
  };

  const decideConfirmation = async (confirmationId: string, decision: "approve" | "reject") => {
    if (!selectedRun) return;
    try {
      await api(`/workflows/runs/${selectedRun.id}/confirmations/${confirmationId}/decision/`, {
        method: "POST", body: JSON.stringify({ decision }),
      });
      await inspectRun(selectedRun);
      setNotice(`Confirmation ${decision}d.`);
    } catch (e) { setError(e instanceof Error ? e.message : "Decision failed."); }
  };

  const createSchedule = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!selected) return;
    const payload: Record<string, unknown> = {
      name: scheduleName, frequency: scheduleFrequency,
      timezone: scheduleTimezone, context: {},
    };
    if (scheduleFrequency === "once") {
      payload.run_at = new Date(`${new Date().toISOString().slice(0, 10)}T${scheduleTime}:00`).toISOString();
    } else {
      payload.local_time = scheduleTime;
      if (scheduleFrequency === "weekly") payload.weekdays = [1, 2, 3, 4, 5];
      if (scheduleFrequency === "monthly") payload.day_of_month = 1;
    }
    setError("");
    try {
      await api(`/workflows/${selected.id}/schedules/`, {
        method: "POST", body: JSON.stringify(payload),
      });
      await loadDetails(selected);
      setNotice("Schedule created.");
    } catch (e) { setError(e instanceof Error ? e.message : "Schedule creation failed."); }
  };

  const toggleSchedule = async (schedule: RecordItem) => {
    if (!selected) return;
    try {
      await api(`/workflows/${selected.id}/schedules/${schedule.id}/status/`, {
        method: "POST", body: JSON.stringify({ is_active: !schedule.is_active }),
      });
      await loadDetails(selected);
    } catch (e) { setError(e instanceof Error ? e.message : "Schedule update failed."); }
  };

  const removeSchedule = async (schedule: RecordItem) => {
    if (!selected || !window.confirm("Delete this schedule?")) return;
    try {
      await api(`/workflows/${selected.id}/schedules/${schedule.id}/`, { method: "DELETE" });
      await loadDetails(selected);
    } catch (e) { setError(e instanceof Error ? e.message : "Schedule deletion failed."); }
  };

  const handleLogout = async () => {
    try { await logout(); } finally { router.replace("/login"); }
  };

  if (!authReady) return <div className="coding-auth-loading">Preparing Automation...</div>;

  return (
    <main style={{ minHeight: "100vh", background: "#0b0b16", color: "#f3f0ff", padding: "28px clamp(16px,3vw,42px)" }}>
      <div style={{ maxWidth: 1500, margin: "0 auto" }}>
        <header style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 16, marginBottom: 30, flexWrap: "wrap" }}>
          <div>
            <div style={{ color: "#a99aff", fontSize: 11, letterSpacing: 3, marginBottom: 8 }}>OMNIAI / WORKSPACE 06</div>
            <h1 style={{ fontSize: "clamp(27px,4vw,40px)", margin: 0, fontWeight: 750 }}>Automation Studio</h1>
            <p style={{ color: "#9996b2", marginTop: 8 }}>Design, orchestrate and monitor your AI workflows.</p>
          </div>
          <div style={{ display: "flex", gap: 9 }}>
            <button style={button} onClick={() => void loadWorkflows()}><RefreshCw size={15}/> Refresh</button>
            <button style={button} onClick={() => void handleLogout()}><LogOut size={15}/> Sign out</button>
          </div>
        </header>

        {error && <div role="alert" style={{ ...panel, color: "#ff929b", marginBottom: 15 }}><AlertCircle size={16}/> {error}</div>}
        {notice && <div style={{ ...panel, color: "#65d9ad", marginBottom: 15 }}>{notice}</div>}

        <section style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit,minmax(170px,1fr))", gap: 13, marginBottom: 22 }}>
          {[
            ["Total workflows", items.length, Workflow],
            ["Active workflows", activeCount, Activity],
            ["Recent runs", runs.length, Clock3],
            ["Completed runs", completedRuns, CheckCircle2],
          ].map(([label, value, Icon]: any) => (
            <div key={label} style={panel}>
              <div style={{ color: "#a99aff", display: "flex", justifyContent: "space-between" }}><span>{label}</span><Icon size={18}/></div>
              <div style={{ fontSize: 29, fontWeight: 700, marginTop: 12 }}>{value}</div>
            </div>
          ))}
        </section>

        <div style={{ display: "grid", gridTemplateColumns: "minmax(260px,.8fr) minmax(0,2fr)", gap: 18, alignItems: "start" }}>
          <aside style={{ display: "grid", gap: 16 }}>
            <section style={panel}>
              <h2 style={{ fontSize: 17, marginTop: 0 }}><Plus size={17} style={{ verticalAlign: "middle" }}/> New workflow</h2>
              <form onSubmit={createWorkflow} style={{ display: "grid", gap: 10 }}>
                <input style={field} placeholder="Workflow title" value={title} onChange={e => setTitle(e.target.value)} required/>
                <textarea style={{ ...field, minHeight: 85, resize: "vertical" }} placeholder="What should this workflow accomplish?" value={goal} onChange={e => setGoal(e.target.value)} required/>
                <textarea style={{ ...field, minHeight: 65, resize: "vertical" }} placeholder="Description (optional)" value={description} onChange={e => setDescription(e.target.value)}/>
                <select style={field} value={priority} onChange={e => setPriority(e.target.value)}>
                  <option value="low">Low priority</option><option value="normal">Normal priority</option>
                  <option value="high">High priority</option><option value="urgent">Urgent</option>
                </select>
                <button disabled={saving} style={{ ...button, justifyContent: "center", background: "linear-gradient(100deg,#7655db,#347fbd)" }}><Plus size={16}/> Create workflow</button>
              </form>
            </section>

            <section style={panel}>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                <h2 style={{ fontSize: 17, margin: 0 }}>Your workflows</h2><span style={{ color: "#9996b2", fontSize: 12 }}>{items.length} total</span>
              </div>
              <div style={{ display: "grid", gap: 8, marginTop: 15 }}>
                {loading && <p style={{ color: "#aaa" }}>Loading workflows...</p>}
                {!loading && !items.length && <p style={{ color: "#9996b2", fontSize: 13 }}>No workflows yet. Create your first one.</p>}
                {items.map(item => (
                  <button key={item.id} onClick={() => void loadDetails(item)} style={{
                    ...button, width: "100%", textAlign: "left", justifyContent: "space-between",
                    background: selected?.id === item.id ? "rgba(125,99,255,.24)" : "rgba(255,255,255,.025)",
                    borderColor: selected?.id === item.id ? "#8f78ff" : "#34334e",
                  }}>
                    <span style={{ minWidth: 0 }}><strong style={{ display: "block", overflow: "hidden", textOverflow: "ellipsis" }}>{item.title}</strong><small style={{ color: "#aaa" }}>{item.step_count ?? 0} steps · {item.priority}</small></span>
                    <Status value={item.status}/><ChevronRight size={15}/>
                  </button>
                ))}
              </div>
            </section>
          </aside>

          <section style={{ display: "grid", gap: 16, minWidth: 0 }}>
            {!selected ? (
              <div style={{ ...panel, minHeight: 350, display: "grid", placeItems: "center", textAlign: "center" }}>
                <div><Workflow size={42} color="#9e8cff"/><h2>Select a workflow</h2><p style={{ color: "#9996b2" }}>Choose a workflow to build steps, execute and schedule it.</p></div>
              </div>
            ) : (
              <>
                <section style={panel}>
                  <div style={{ display: "flex", justifyContent: "space-between", gap: 12, flexWrap: "wrap" }}>
                    <div><div style={{ color: "#a99aff", fontSize: 11, letterSpacing: 2 }}>WORKFLOW BUILDER</div><h2 style={{ margin: "8px 0" }}>{selected.title}</h2><p style={{ color: "#9996b2", margin: 0 }}>{selected.goal}</p></div>
                    <div style={{ display: "flex", alignItems: "start", gap: 8 }}><Status value={selected.status}/><button style={button} onClick={() => void changeWorkflowStatus()}>{selected.status === "active" ? <Pause size={15}/> : <Play size={15}/>} {selected.status === "active" ? "Pause" : "Activate"}</button><button style={{ ...button, background: "linear-gradient(100deg,#7655db,#347fbd)" }} onClick={() => void runWorkflow()}><Play size={15}/> Run now</button></div>
                  </div>
                  <div style={{ borderTop: "1px solid #34334e", marginTop: 18, paddingTop: 17 }}>
                    <h3 style={{ fontSize: 15 }}><ListChecks size={16} style={{ verticalAlign: "middle" }}/> Workflow steps ({steps.length})</h3>
                    <div style={{ display: "grid", gap: 8 }}>
                      {steps.map((step, index) => (
                        <div key={step.id} style={{ background: "#111221", border: "1px solid #34334e", borderRadius: 12, padding: 13, display: "flex", justifyContent: "space-between", gap: 10, alignItems: "center" }}>
                          <div style={{ minWidth: 0 }}><div style={{ color: "#a99aff", fontSize: 11 }}>STEP {index + 1} · {step.agent_type} / {step.action}</div><strong>{step.name}</strong><div style={{ color: "#9996b2", fontSize: 12 }}>{step.instruction}</div><div style={{ marginTop: 7 }}><Status value={step.status}/>{step.requires_confirmation && <span style={{ color: "#e7c477", fontSize: 11, marginLeft: 8 }}>Approval required</span>}</div></div>
                          <div style={{ display: "flex", gap: 6 }}><button style={button} onClick={() => editStep(step)}>Edit</button><button style={button} onClick={() => void deleteStep(step)}><Trash2 size={14}/></button></div>
                        </div>
                      ))}
                    </div>
                  </div>
                </section>

                <section style={panel}>
                  <h3 style={{ marginTop: 0 }}>{stepId ? "Edit workflow step" : "Add workflow step"}</h3>
                  <form onSubmit={saveStep} style={{ display: "grid", gridTemplateColumns: "repeat(2,minmax(0,1fr))", gap: 10 }}>
                    <input style={field} placeholder="Step name" value={stepName} onChange={e => setStepName(e.target.value)} required/>
                    <input style={field} placeholder="Short description" value={stepDescription} onChange={e => setStepDescription(e.target.value)}/>
                    <select style={field} value={agentType} onChange={e => { setAgentType(e.target.value); setAction(actions[e.target.value][0]); }}>
                      {agents.map(a => <option key={a} value={a}>{a}</option>)}
                    </select>
                    <select style={field} value={action} onChange={e => setAction(e.target.value)}>
                      {(actions[agentType] || []).map(a => <option key={a} value={a}>{a}</option>)}
                    </select>
                    <textarea style={{ ...field, gridColumn: "1/-1", minHeight: 85 }} placeholder="Execution instruction" value={instruction} onChange={e => setInstruction(e.target.value)} required/>
                    <textarea style={{ ...field, gridColumn: "1/-1", minHeight: 90, fontFamily: "monospace" }} placeholder="Input data (JSON object)" value={inputData} onChange={e => setInputData(e.target.value)}/>
                    <div style={{ gridColumn: "1/-1" }}>
                      <label style={{ fontSize: 12, color: "#aaa" }}>Dependencies</label>
                      <div style={{ display: "flex", gap: 10, flexWrap: "wrap", marginTop: 8 }}>
                        {steps.filter(s => s.id !== stepId).map(s => <label key={s.id} style={{ fontSize: 12 }}><input type="checkbox" checked={dependencies.includes(s.id)} onChange={e => setDependencies(old => e.target.checked ? [...old,s.id] : old.filter(x => x !== s.id))}/> {s.name}</label>)}
                      </div>
                    </div>
                    <input style={field} type="number" min="0" placeholder="Order" value={stepOrder} onChange={e => setStepOrder(e.target.value)}/>
                    <select style={field} value={stepStatus} onChange={e => setStepStatus(e.target.value)}><option value="active">Active</option><option value="disabled">Disabled</option></select>
                    <label style={{ gridColumn: "1/-1", fontSize: 13 }}><input type="checkbox" checked={confirmation} onChange={e => setConfirmation(e.target.checked)}/> Require human confirmation</label>
                    <div style={{ gridColumn: "1/-1", display: "flex", gap: 8 }}>
                      <button disabled={saving} style={button}><Save size={15}/> {stepId ? "Update step" : "Add step"}</button>
                      {stepId && <button type="button" style={button} onClick={resetStep}>Cancel edit</button>}
                    </div>
                  </form>
                </section>

                <section style={panel}>
                  <h3 style={{ marginTop: 0 }}><CalendarClock size={17} style={{ verticalAlign: "middle" }}/> Schedule automation</h3>
                  <form onSubmit={createSchedule} style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit,minmax(145px,1fr))", gap: 9 }}>
                    <input style={field} value={scheduleName} onChange={e => setScheduleName(e.target.value)} placeholder="Schedule name"/>
                    <select style={field} value={scheduleFrequency} onChange={e => setScheduleFrequency(e.target.value)}>
                      <option value="once">Once</option><option value="daily">Daily</option><option value="weekly">Weekdays</option><option value="monthly">Monthly</option>
                    </select>
                    <input style={field} type="time" value={scheduleTime} onChange={e => setScheduleTime(e.target.value)}/>
                    <input style={field} value={scheduleTimezone} onChange={e => setScheduleTimezone(e.target.value)} placeholder="Timezone"/>
                    <button style={button}><Plus size={15}/> Add schedule</button>
                  </form>
                  <div style={{ display: "grid", gap: 8, marginTop: 13 }}>
                    {schedules.map(s => <div key={s.id} style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8, background: "#111221", padding: 11, borderRadius: 10 }}>
                      <span><strong>{s.name}</strong><small style={{ display: "block", color: "#9996b2" }}>{s.frequency} · {s.local_time || s.run_at} · {s.timezone}</small></span>
                      <div style={{ display: "flex", gap: 7 }}><Status value={s.is_active ? "active" : "paused"}/><button style={button} onClick={() => void toggleSchedule(s)}>{s.is_active ? "Pause" : "Enable"}</button><button style={button} onClick={() => void removeSchedule(s)}><Trash2 size={14}/></button></div>
                    </div>)}
                    {!schedules.length && <small style={{ color: "#9996b2" }}>No schedules configured.</small>}
                  </div>
                </section>

                <section style={panel}>
                  <h3 style={{ marginTop: 0 }}>Execution history</h3>
                  <div style={{ display: "grid", gap: 8 }}>
                    {runs.map(run => <button key={run.id} style={{ ...button, justifyContent: "space-between", width: "100%" }} onClick={() => void inspectRun(run)}>
                      <span>{run.started_at ? new Date(run.started_at).toLocaleString() : "Pending execution"}</span><Status value={run.status}/><ChevronRight size={15}/>
                    </button>)}
                    {!runs.length && <small style={{ color: "#9996b2" }}>No executions yet.</small>}
                  </div>
                  {selectedRun && <div style={{ marginTop: 15, borderTop: "1px solid #34334e", paddingTop: 12 }}>
                    <h4>Run details · <Status value={selectedRun.status}/></h4>
                    {selectedRun.error_message && <p style={{ color: "#ff929b" }}>{selectedRun.error_message}</p>}
                    {(() => {
                      const result = selectedRun.result as {
                        summary?: unknown;
                        message?: unknown;
                        steps?: Array<Record<string, unknown>>;
                      } | undefined;
                      const resultSteps = Array.isArray(result?.steps) ? result.steps : [];
                      const stepRuns = (selectedRun as any).step_runs;
                      const formatOutput = (value: unknown) =>
                        typeof value === "string" ? value :
                        value == null ? "" :
                        JSON.stringify(value, null, 2);

                      return (
                        <div style={{ display: "grid", gap: 12, marginTop: 14 }}>
                          {(typeof result?.summary === "string" && result.summary) && (
                            <div style={{ background: "#17172b", border: "1px solid #514477", borderRadius: 10, padding: 12 }}>
                              <strong style={{ color: "#b9a7ff", fontSize: 12 }}>RUN SUMMARY</strong>
                              <p style={{ color: "#eeeaff", fontSize: 13, marginBottom: 0 }}>{result.summary}</p>
                            </div>
                          )}

                          <div>
                            <strong style={{ color: "#b9a7ff", fontSize: 12 }}>STEP OUTPUTS</strong>
                            {resultSteps.length > 0 ? resultSteps.map((step, index) => {
                              const output = formatOutput(step.result);
                              return (
                                <div key={String(step.step_id || index)} style={{ background: "#111221", border: "1px solid #34334e", borderRadius: 10, padding: 13, marginTop: 9 }}>
                                  <div style={{ display: "flex", justifyContent: "space-between", gap: 8, flexWrap: "wrap" }}>
                                    <strong style={{ color: "#eeeaff", fontSize: 13 }}>{String(step.name || step.description || `Step ${index + 1}`)}</strong>
                                    <Status value={String(step.status || "unknown")}/>
                                  </div>
                                  {output ? (
                                    <div dir="auto" style={{ color: "#d4d0e8", fontSize: 13, lineHeight: 1.8, marginTop: 12, overflowWrap: "anywhere" }}>
                                      <ReactMarkdown remarkPlugins={[remarkGfm]}>{output}</ReactMarkdown>
                                    </div>
                                  ) : (
                                    <p style={{ color: "#9996b2", fontSize: 12 }}>No output returned by this step.</p>
                                  )}
                                </div>
                              );
                            }) : Array.isArray(stepRuns) && stepRuns.length > 0 ? stepRuns.map((sr: any) => (
                              <div key={sr.id} style={{ background: "#111221", border: "1px solid #34334e", borderRadius: 10, padding: 12, marginTop: 9 }}>
                                <strong>{sr.step_name}</strong> — <Status value={sr.status}/>
                                {sr.error_message && <p style={{ color: "#ff929b" }}>{sr.error_message}</p>}
                                {formatOutput(sr.result) && <div dir="auto" style={{ color: "#d4d0e8", fontSize: 13, lineHeight: 1.8, overflowWrap: "anywhere" }}>
                                      <ReactMarkdown remarkPlugins={[remarkGfm]}>{formatOutput(sr.result)}</ReactMarkdown>
                                    </div>}
                              </div>
                            )) : (
                              <p style={{ color: "#9996b2", fontSize: 12 }}>No step output is available.</p>
                            )}
                          </div>

                          {typeof result?.message === "string" && result.message && (
                            <p style={{ color: "#aaa", fontSize: 12 }}>{result.message}</p>
                          )}
                        </div>
                      );
                    })()}
                    {logs.map(log => <div key={log.id} style={{ color: "#aaa", fontSize: 11, padding: 5 }}>{log.created_at && new Date(log.created_at).toLocaleTimeString()} · {log.level} · {log.message}</div>)}
                    <button style={button} onClick={() => setSelectedRun(null)}>Close details</button>
                  </div>}
                </section>
              </>
            )}
          </section>
        </div>
        <footer style={{ color: "#66647e", fontSize: 11, textAlign: "center", marginTop: 30 }}>OMNIAI AUTOMATION ENGINE · WORKFLOW ORCHESTRATION</footer>
      </div>
    </main>
  );
}




