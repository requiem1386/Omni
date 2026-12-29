"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import {
  ArrowLeft,
  ArrowRight,
  Eye,
  EyeOff,
  LockKeyhole,
  ShieldCheck,
} from "lucide-react";
import { OmniLogo } from "@/components/brand/omni-logo";
import { api } from "@/lib/api";

const RESET_TOKEN_KEY = "omniai_password_reset_token";

export default function ResetPasswordPage() {
  const [resetToken, setResetToken] = useState("");
  const [tokenChecked, setTokenChecked] = useState(false);
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [showConfirm, setShowConfirm] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState(false);

  useEffect(() => {
    const storedToken = sessionStorage.getItem(RESET_TOKEN_KEY);

    if (storedToken) {
      setResetToken(storedToken);
    }

    setTokenChecked(true);
  }, []);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setError("");

    if (!resetToken) {
      setError("Your recovery session is missing. Please verify your email again.");
      return;
    }

    if (password.length < 8) {
      setError("Your password must contain at least 8 characters.");
      return;
    }

    if (password !== confirm) {
      setError("Your passwords do not match.");
      return;
    }

    setLoading(true);

    try {
      await api("/auth/password/reset/confirm/", {
        method: "POST",
        body: JSON.stringify({
          reset_token: resetToken,
          new_password: password,
          new_password_confirm: confirm,
        }),
      });

      sessionStorage.removeItem(RESET_TOKEN_KEY);
      setResetToken("");
      setSuccess(true);
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Unable to reset your password. Please verify your email again."
      );
    } finally {
      setLoading(false);
    }
  }

  return (
    <main className="auth-v2">
      <div className="auth-v2-noise" />
      <div className="auth-v2-glow auth-v2-glow-one" />
      <div className="auth-v2-glow auth-v2-glow-two" />

      <Link href="/" className="auth-v2-brand">
        <OmniLogo size={39} animated />
        <span>
          Omni<span className="auth-v2-brand-accent">AI</span>
        </span>
      </Link>

      <Link href="/login" className="auth-v2-back">
        <ArrowLeft size={15} />
        Back to sign in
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

          <div className="auth-v2-showcase-copy">
            <span className="auth-v2-eyebrow">
              <span className="auth-v2-live-dot" />
              SECURE YOUR ACCOUNT
            </span>

            <h1>
              One secure step.<br />
              <span>Back to building.</span>
            </h1>

            <p>
              Create a new password to regain access to your OmniAI workspace.
            </p>

            <div className="auth-v2-capabilities">
              <span><i /> Protected credentials</span>
              <span><i /> Secure account access</span>
              <span><i /> Your workspace awaits</span>
            </div>
          </div>
        </section>

        <section className="auth-v2-panel-wrap">
          <div className="auth-v2-panel">
            <div className="auth-v2-panel-shine" />

            <div className="auth-v2-panel-content">
              <div className="auth-v2-panel-icon">
                <ShieldCheck size={20} />
              </div>

              <span className="auth-v2-eyebrow">RESET PASSWORD</span>

              {success ? (
                <>
                  <h2>
                    Password<br />
                    <span>updated.</span>
                  </h2>

                  <p className="auth-v2-description">
                    Your password has been changed successfully. You can now
                    sign in with your new password.
                  </p>

                  <Link href="/login" className="auth-v2-submit">
                    <span>Continue to sign in</span>
                    <ArrowRight size={18} />
                  </Link>
                </>
              ) : !tokenChecked ? (
                <>
                  <h2>
                    Preparing your<br />
                    <span>recovery.</span>
                  </h2>
                  <p className="auth-v2-description">
                    Checking your secure recovery session...
                  </p>
                </>
              ) : !resetToken ? (
                <>
                  <h2>
                    Verification<br />
                    <span>required.</span>
                  </h2>

                  <p className="auth-v2-description">
                    No active recovery session was found. Please verify your
                    email address to continue.
                  </p>

                  <Link href="/forgot-password" className="auth-v2-submit">
                    <span>Verify your email</span>
                    <ArrowRight size={18} />
                  </Link>
                </>
              ) : (
                <>
                  <h2>
                    Create a new<br />
                    <span>password.</span>
                  </h2>

                  <p className="auth-v2-description">
                    Choose a strong password with at least 8 characters.
                  </p>

                  {error && (
                    <div className="auth-v2-error" role="alert">
                      {error}
                    </div>
                  )}

                  <form onSubmit={submit} className="auth-v2-form">
                    <label className="auth-v2-field">
                      <span>New password</span>

                      <div className="auth-v2-input-wrap">
                        <LockKeyhole size={16} />

                        <input
                          required
                          minLength={8}
                          type={showPassword ? "text" : "password"}
                          autoComplete="new-password"
                          value={password}
                          onChange={(e) => setPassword(e.target.value)}
                          placeholder="At least 8 characters"
                        />

                        <button
                          type="button"
                          className="auth-v2-eye"
                          onClick={() => setShowPassword(!showPassword)}
                          aria-label={showPassword ? "Hide password" : "Show password"}
                        >
                          {showPassword ? (
                            <EyeOff size={16} />
                          ) : (
                            <Eye size={16} />
                          )}
                        </button>
                      </div>
                    </label>

                    <label className="auth-v2-field">
                      <span>Confirm new password</span>

                      <div className="auth-v2-input-wrap">
                        <LockKeyhole size={16} />

                        <input
                          required
                          minLength={8}
                          type={showConfirm ? "text" : "password"}
                          autoComplete="new-password"
                          value={confirm}
                          onChange={(e) => setConfirm(e.target.value)}
                          placeholder="Repeat your new password"
                        />

                        <button
                          type="button"
                          className="auth-v2-eye"
                          onClick={() => setShowConfirm(!showConfirm)}
                          aria-label={showConfirm ? "Hide password" : "Show password"}
                        >
                          {showConfirm ? (
                            <EyeOff size={16} />
                          ) : (
                            <Eye size={16} />
                          )}
                        </button>
                      </div>
                    </label>

                    <div className="auth-v2-password-note">
                      <ShieldCheck size={14} />
                      Use at least 8 characters.
                    </div>

                    <button
                      type="submit"
                      className="auth-v2-submit"
                      disabled={loading}
                    >
                      <span>
                        {loading ? "Updating password..." : "Update password"}
                      </span>
                      <ArrowRight size={18} />
                    </button>
                  </form>
                </>
              )}

              <p className="auth-v2-signup">
                Need a new verification code?
                <Link href="/forgot-password">
                  Request one <ArrowRight size={14} />
                </Link>
              </p>

              <div className="auth-v2-panel-footer">
                <span>INTELLIGENCE WITHOUT LIMITS</span>
                <span>OMNIAI WORKSPACE</span>
              </div>
            </div>
          </div>

          <p className="auth-v2-legal">
            Keep your password private and secure.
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
