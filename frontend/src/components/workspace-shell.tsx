"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import {
  Activity, Bot, Brain, ChevronLeft, ChevronRight,
  LayoutDashboard, Menu, MessageSquare, Settings,
  Sparkles, Workflow, Wrench, X, ListTodo,
} from "lucide-react";
import { clearTokens, getAccessToken, logout } from "@/lib/api";
import { OmniLogo } from "@/components/brand/omni-logo";

const nav = [
  { label: "Overview", href: "/dashboard", icon: LayoutDashboard },
  { label: "Chat workspace", href: "/chat", icon: MessageSquare },
  { label: "AI agents", href: "/agents", icon: Bot },
  { label: "Tasks", href: "/tasks", icon: ListTodo },
  { label: "Workflows", href: "/workflows", icon: Workflow },
  { label: "Memory", href: "/memory", icon: Brain },
  { label: "Tools & approvals", href: "/tools", icon: Wrench },
];

export function WorkspaceShell({
  children,
  title,
  subtitle,
}: {
  children: React.ReactNode;
  title: string;
  subtitle?: string;
}) {
  const pathname = usePathname();
  const router = useRouter();
  const [ready, setReady] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);
  const [collapsed, setCollapsed] = useState(false);

  useEffect(() => {
    queueMicrotask(() => {
      if (!getAccessToken()) {
        router.replace("/login");
      } else {
        setReady(true);
      }
    });
  }, [router]);

  async function handleLogout() {
    try {
      await logout();
      router.replace("/login");
    } catch {
      clearTokens();
      router.replace("/login");
    }
  }

  if (!ready) {
    return <div className="app-loading"><div className="loading-orb" /><span>Preparing your workspaceâ€¦</span></div>;
  }

  return (
    <div className="workspace-root">
      {mobileOpen && <button className="mobile-scrim" aria-label="Close navigation" onClick={() => setMobileOpen(false)} />}
      <aside className={`sidebar ${collapsed ? "sidebar-collapsed" : ""} ${mobileOpen ? "sidebar-mobile-open" : ""}`}>
        <div className="sidebar-brand">
          <Link href="/dashboard" className="brand-mark" aria-label="OmniAI home"><OmniLogo size={38} /></Link>
          {!collapsed && <Link href="/dashboard" className="brand-name">Omni<span>AI</span></Link>}
          <button className="icon-button sidebar-collapse" onClick={() => setCollapsed(!collapsed)} aria-label="Toggle sidebar">
            {collapsed ? <ChevronRight size={16} /> : <ChevronLeft size={16} />}
          </button>
          <button className="icon-button mobile-close" onClick={() => setMobileOpen(false)} aria-label="Close menu"><X size={18} /></button>
        </div>

        {!collapsed && <div className="workspace-label">WORKSPACE</div>}
        <nav className="sidebar-nav">
          {nav.map((item) => {
            const active = pathname === item.href || (item.href !== "/dashboard" && pathname.startsWith(`${item.href}/`));
            const Icon = item.icon;
            return (
              <Link key={item.href} href={item.href} title={collapsed ? item.label : undefined}
                onClick={() => setMobileOpen(false)} className={`nav-link ${active ? "nav-link-active" : ""}`}>
                <Icon size={18} strokeWidth={1.8} />
                {!collapsed && <span>{item.label}</span>}
                {!collapsed && active && <span className="nav-active-dot" />}
              </Link>
            );
          })}
        </nav>

        {!collapsed && <div className="sidebar-bottom">
          <div className="sidebar-promo">
            <div className="promo-icon"><Sparkles size={17} /></div>
            <strong>Your AI workforce</strong>
            <p>One workspace for ideas, agents, and execution.</p>
            <Link href="/agents">Explore agents <ChevronRight size={13} /></Link>
          </div>
          <Link href="/settings" className={`nav-link ${pathname === "/settings" ? "nav-link-active" : ""}`}><Settings size={18} /><span>Settings</span></Link>
        </div>}
        {collapsed && <div className="sidebar-bottom compact-bottom">
          <Link href="/settings" className="nav-link" title="Settings"><Settings size={18} /></Link>
        </div>}
      </aside>

      <main className="workspace-main">
        <header className="topbar">
          <button className="icon-button mobile-menu" onClick={() => setMobileOpen(true)} aria-label="Open menu"><Menu size={20} /></button>
          <div className="breadcrumb"><span>OmniAI</span><ChevronRight size={14} /><strong>{title}</strong></div>
          <div className="topbar-actions">
            <span className="workspace-context">INTELLIGENT WORKSPACE</span>
            <button className="avatar-button" title="Sign out" onClick={handleLogout}>P</button>
          </div>
        </header>
        <div className="workspace-content">
          <div className="page-heading">
            <div><h1>{title}</h1>{subtitle && <p>{subtitle}</p>}</div>
            <div className="page-heading-decoration"><Activity size={16} /> INTELLIGENT WORKSPACE</div>
          </div>
          {children}
        </div>
      </main>
    </div>
  );
}


