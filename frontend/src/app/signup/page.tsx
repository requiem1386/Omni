"use client";

import Link from "next/link";
import { useState } from "react";
import { useRouter } from "next/navigation";
import {
  ArrowLeft, ArrowRight, Eye, EyeOff, UserRound,
  Mail, LockKeyhole, Sparkles, BrainCircuit, Workflow,
  ShieldCheck, CheckCircle2
} from "lucide-react";
import { OmniLogo } from "@/components/brand/omni-logo";
import { login, register } from "@/lib/api";

export default function SignupPage() {
  const router = useRouter();

  const [form, setForm] = useState({
    username: "",
    email: "",
    display_name: "",
    password: "",
    password_confirm: "",
  });

  const [showPassword, setShowPassword] = useState(false);
  const [showConfirm, setShowConfirm] = useState(false);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  function update(key: keyof typeof form, value: string) {
    setForm((old) => ({ ...old, [key]: value }));
  }

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setError("");

    if (form.password.length < 8) {
      setError("Password must contain at least 8 characters.");
      return;
    }

    if (form.password !== form.password_confirm) {
      setError("Your passwords do not match.");
      return;
    }

    setLoading(true);

    try {
      await register({
        ...form,
        username: form.username.trim(),
        email: form.email.trim(),
        display_name: form.display_name.trim(),
      });

      await login(form.username.trim(), form.password);
      router.replace("/dashboard");
    } catch (e) {
      setError(
        e instanceof Error
          ? e.message
          : "Unable to create your account. Please try again."
      );
    } finally {
      setLoading(false);
    }
  }

  return (
    <main className="auth-v2 auth-v2-signup">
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
              START YOUR JOURNEY
            </span>

            <h1>
              Your ideas.<br />
              <span>Our intelligence.</span>
            </h1>

            <p>
              Create your workspace and bring a new generation
              of intelligent agents into your workflow.
            </p>

            <div className="auth-v2-capabilities">
              <span><i /> Ten specialized AI agents</span>
              <span><i /> Intelligent workflows</span>
              <span><i /> One connected workspace</span>
            </div>
          </div>
        </section>

        <section className="auth-v2-panel-wrap auth-v2-signup-wrap">
          <div className="auth-v2-panel auth-v2-signup-panel">
            <div className="auth-v2-panel-shine" />

            <div className="auth-v2-panel-content">
              <div className="auth-v2-panel-icon">
                <Sparkles size={20} />
              </div>

              <span className="auth-v2-eyebrow">CREATE YOUR ACCOUNT</span>

              <h2>
                Build with your<br />
                <span>AI workforce.</span>
              </h2>

              <p className="auth-v2-description">
                Your workspace starts with a few details.
              </p>

              {error && (
                <div className="auth-v2-error" role="alert">
                  {error}
                </div>
              )}

              <form onSubmit={submit} className="auth-v2-form auth-v2-signup-form">
                <div className="auth-v2-signup-grid">
                  <label className="auth-v2-field">
                    <span>Username</span>
                    <div className="auth-v2-input-wrap">
                      <UserRound size={16} />
                      <input
                        required
                        minLength={3}
                        autoComplete="username"
                        value={form.username}
                        onChange={(e) => update("username", e.target.value)}
                        placeholder="Choose a username"
                      />
                    </div>
                  </label>

                  <label className="auth-v2-field">
                    <span>Display name</span>
                    <div className="auth-v2-input-wrap">
                      <UserRound size={16} />
                      <input
                        required
                        autoComplete="name"
                        value={form.display_name}
                        onChange={(e) => update("display_name", e.target.value)}
                        placeholder="Your name"
                      />
                    </div>
                  </label>

                  <label className="auth-v2-field auth-v2-field-full">
                    <span>Email address</span>
                    <div className="auth-v2-input-wrap">
                      <Mail size={16} />
                      <input
                        required
                        type="email"
                        autoComplete="email"
                        value={form.email}
                        onChange={(e) => update("email", e.target.value)}
                        placeholder="you@example.com"
                      />
                    </div>
                  </label>

                  <label className="auth-v2-field">
                    <span>Password</span>
                    <div className="auth-v2-input-wrap">
                      <LockKeyhole size={16} />
                      <input
                        required
                        minLength={8}
                        autoComplete="new-password"
                        type={showPassword ? "text" : "password"}
                        value={form.password}
                        onChange={(e) => update("password", e.target.value)}
                        placeholder="Min. 8 characters"
                      />
                      <button
                        type="button"
                        className="auth-v2-eye"
                        onClick={() => setShowPassword(!showPassword)}
                        aria-label={showPassword ? "Hide password" : "Show password"}
                      >
                        {showPassword ? <EyeOff size={16} /> : <Eye size={16} />}
                      </button>
                    </div>
                  </label>

                  <label className="auth-v2-field">
                    <span>Confirm password</span>
                    <div className="auth-v2-input-wrap">
                      <LockKeyhole size={16} />
                      <input
                        required
                        minLength={8}
                        autoComplete="new-password"
                        type={showConfirm ? "text" : "password"}
                        value={form.password_confirm}
                        onChange={(e) => update("password_confirm", e.target.value)}
                        placeholder="Repeat password"
                      />
                      <button
                        type="button"
                        className="auth-v2-eye"
                        onClick={() => setShowConfirm(!showConfirm)}
                        aria-label={showConfirm ? "Hide password" : "Show password"}
                      >
                        {showConfirm ? <EyeOff size={16} /> : <Eye size={16} />}
                      </button>
                    </div>
                  </label>
                </div>

                <div className="auth-v2-password-note">
                  <ShieldCheck size={14} />
                  Use at least 8 characters for your password.
                </div>

                <button
                  type="submit"
                  className="auth-v2-submit"
                  disabled={loading}
                >
                  <span>{loading ? "Creating your account..." : "Create your account"}</span>
                  <ArrowRight size={18} />
                </button>
              </form>

              <div className="auth-v2-signup-benefit">
                <CheckCircle2 size={15} />
                <span>Your intelligent workspace, all in one place.</span>
              </div>

              <p className="auth-v2-signup">
                Already have an account?
                <Link href="/login">
                  Sign in <ArrowRight size={14} />
                </Link>
              </p>

              <div className="auth-v2-panel-footer">
                <span>INTELLIGENCE WITHOUT LIMITS</span>
                <span>OMNIAI WORKSPACE</span>
              </div>
            </div>
          </div>

          <p className="auth-v2-legal">
            By creating an account, you agree to use OmniAI responsibly and securely.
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
