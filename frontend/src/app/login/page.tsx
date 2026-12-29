"use client";

import Link from "next/link";
import Script from "next/script";
import { useState } from "react";
import { useRouter } from "next/navigation";
import {
  ArrowLeft,
  ArrowRight,
  Eye,
  EyeOff,
  LockKeyhole,
  UserRound,
  Sparkles,
  BrainCircuit,
  Workflow,
  ShieldCheck,
} from "lucide-react";
import { OmniLogo } from "@/components/brand/omni-logo";
import { login } from "@/lib/api";



export default function LoginPage() {
  const router = useRouter();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setLoading(true);
    setError("");

    try {
      await login(username.trim(), password);
      router.replace("/dashboard");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Unable to sign in. Please try again.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <main className="auth-v2">
      <div className="auth-v2-noise" />
      <div className="auth-v2-glow auth-v2-glow-one" />
      <div className="auth-v2-glow auth-v2-glow-two" />
      <div className="auth-v2-glow auth-v2-glow-three" />

      <Link href="/" className="auth-v2-brand">
        <OmniLogo size={39} animated />
        <span>Omni<span className="auth-v2-brand-accent">AI</span></span>
      </Link>

      <Link href="/" className="auth-v2-back">
        <ArrowLeft size={15} />
        Back to home
      </Link>

      <div className="auth-v2-layout">
        <section className="auth-v2-showcase">
          <div className="auth-v2-orbit auth-v2-orbit-outer" />
          <div className="auth-v2-orbit auth-v2-orbit-middle" />
          <div className="auth-v2-orbit auth-v2-orbit-inner" />

          <div className="auth-v2-core">
            <div className="auth-v2-core-glow" />
            <OmniLogo size={76} animated />
            <span className="auth-v2-core-label">OMNIAI CORE</span>
          </div>

          <div className="auth-v2-floating auth-v2-float-one">
            <BrainCircuit size={19} />
            <span>Intelligence</span>
          </div>
          <div className="auth-v2-floating auth-v2-float-two">
            <Workflow size={19} />
            <span>Orchestration</span>
          </div>
          <div className="auth-v2-floating auth-v2-float-three">
            <ShieldCheck size={19} />
            <span>Control & Security</span>
          </div>

          <div className="auth-v2-showcase-copy">
            <span className="auth-v2-eyebrow">
              <span className="auth-v2-live-dot" />
              YOUR INTELLIGENT WORKFORCE
            </span>
            <h1>One workspace.<br /><span>Infinite possibilities.</span></h1>
            <p>
              Bring your AI agents, tools, and workflows together.
              Focus on what matters. Let intelligence handle the rest.
            </p>
            <div className="auth-v2-capabilities">
              <span><i /> Connected intelligence</span>
              <span><i /> Coordinated workflows</span>
              <span><i /> Human-controlled actions</span>
            </div>
          </div>
        </section>

        <section className="auth-v2-panel-wrap">
          <div className="auth-v2-panel">
            <div className="auth-v2-panel-shine" />
            <div className="auth-v2-panel-content">
              <div className="auth-v2-panel-icon">
                <Sparkles size={20} />
              </div>

              <span className="auth-v2-eyebrow">WELCOME BACK</span>
              <h2>Sign in to your<br /><span>workspace.</span></h2>
              <p className="auth-v2-description">
                Your AI workforce is ready when you are.
              </p>

              {error && (
                <div className="auth-v2-error" role="alert">
                  {error}
                </div>
              )}

              <form onSubmit={submit} className="auth-v2-form">
                <label className="auth-v2-field">
                  <span>Username</span>
                  <div className="auth-v2-input-wrap">
                    <UserRound size={17} />
                    <input
                      required
                      autoComplete="username"
                      value={username}
                      onChange={(e) => setUsername(e.target.value)}
                      placeholder="Enter your username"
                    />
                  </div>
                </label>

                <label className="auth-v2-field">
                  <span>Password</span>
                  <div className="auth-v2-input-wrap">
                    <LockKeyhole size={17} />
                    <input
                      required
                      autoComplete="current-password"
                      type={showPassword ? "text" : "password"}
                      value={password}
                      onChange={(e) => setPassword(e.target.value)}
                      placeholder="Enter your password"
                    />
                    <button
                      type="button"
                      className="auth-v2-eye"
                      onClick={() => setShowPassword(!showPassword)}
                      aria-label={showPassword ? "Hide password" : "Show password"}
                    >
                      {showPassword ? <EyeOff size={17} /> : <Eye size={17} />}
                    </button>
                  </div>
                </label>

                <div className="auth-v2-form-meta">
                  <span className="auth-v2-secure">
                    <ShieldCheck size={14} /> Secure sign in
                  </span>
                  <Link href="/forgot-password">Forgot password?</Link>
                </div>

                <button
                  type="submit"
                  className="auth-v2-submit"
                  disabled={loading}
                >
                  <span>{loading ? "Signing in..." : "Sign in to OmniAI"}</span>
                  <ArrowRight size={18} />
                </button>
              </form>

              <p className="auth-v2-signup">
                New to OmniAI? <Link href="/signup">Create an account <ArrowRight size={14} /></Link>
              </p>

              <div className="auth-v2-panel-footer">
                <span>INTELLIGENCE WITHOUT LIMITS</span>
                <span>OMNIAI WORKSPACE</span>
              </div>
            </div>
          </div>
          <p className="auth-v2-legal">
            By continuing, you agree to use OmniAI responsibly and securely.
          </p>
        </section>
      </div>

      <div className="auth-v2-bottom">
        <span>© 2026 OmniAI</span>
        <span>BUILT FOR INTELLIGENT WORK</span>
      </div>
    </main>
  );
}




