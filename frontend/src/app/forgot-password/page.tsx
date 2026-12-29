"use client";

import Link from "next/link";
import { useState } from "react";
import { useRouter } from "next/navigation";
import {
  ArrowLeft,
  ArrowRight,
  Mail,
  ShieldCheck,
  CheckCircle2,
  KeyRound,
} from "lucide-react";
import { OmniLogo } from "@/components/brand/omni-logo";
import { api } from "@/lib/api";

type RecoveryStep = "email" | "code";

export default function ForgotPasswordPage() {
  const router = useRouter();

  const [email, setEmail] = useState("");
  const [code, setCode] = useState("");
  const [step, setStep] = useState<RecoveryStep>("email");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  async function requestCode(e?: React.FormEvent) {
    e?.preventDefault();
    setError("");

    if (!email.trim()) {
      setError("Please enter your email address.");
      return;
    }

    setLoading(true);

    try {
      await api("/auth/password/reset/request/", {
        method: "POST",
        body: JSON.stringify({ email: email.trim() }),
      });

      setStep("code");
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Unable to send the verification code. Please try again."
      );
    } finally {
      setLoading(false);
    }
  }

  async function verifyCode(e: React.FormEvent) {
    e.preventDefault();
    setError("");

    if (!/^\d{6}$/.test(code)) {
      setError("Enter the 6-digit verification code.");
      return;
    }

    setLoading(true);

    try {
      const result = await api<{
        detail: string;
        reset_token: string;
        expires_in: number;
      }>("/auth/password/reset/verify/", {
        method: "POST",
        body: JSON.stringify({
          email: email.trim(),
          code,
        }),
      });

      if (!result.reset_token) {
        throw new Error("The server did not return a recovery token.");
      }

      sessionStorage.setItem(
        "omniai_password_reset_token",
        result.reset_token
      );

      router.push("/reset-password");
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Verification failed. Please check your code and try again."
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
              ACCOUNT RECOVERY
            </span>
            <h1>
              Your workspace.<br />
              <span>Always within reach.</span>
            </h1>
            <p>
              A secure verification process helps you get back to your
              intelligent workspace without losing your progress.
            </p>
            <div className="auth-v2-capabilities">
              <span><i /> One-time email verification</span>
              <span><i /> Secure password recovery</span>
              <span><i /> Protected account access</span>
            </div>
          </div>
        </section>

        <section className="auth-v2-panel-wrap">
          <div className="auth-v2-panel">
            <div className="auth-v2-panel-shine" />
            <div className="auth-v2-panel-content">
              <div className="auth-v2-panel-icon">
                {step === "email" ? (
                  <ShieldCheck size={20} />
                ) : (
                  <KeyRound size={20} />
                )}
              </div>

              <span className="auth-v2-eyebrow">PASSWORD RECOVERY</span>

              {step === "email" ? (
                <>
                  <h2>
                    Forgot your<br />
                    <span>password?</span>
                  </h2>

                  <p className="auth-v2-description">
                    Enter the email address associated with your account.
                    We will send you a 6-digit verification code.
                  </p>

                  {error && (
                    <div className="auth-v2-error" role="alert">
                      {error}
                    </div>
                  )}

                  <form onSubmit={requestCode} className="auth-v2-form">
                    <label className="auth-v2-field">
                      <span>Email address</span>
                      <div className="auth-v2-input-wrap">
                        <Mail size={16} />
                        <input
                          required
                          type="email"
                          autoComplete="email"
                          value={email}
                          onChange={(e) => setEmail(e.target.value)}
                          placeholder="you@example.com"
                        />
                      </div>
                    </label>

                    <button
                      type="submit"
                      className="auth-v2-submit"
                      disabled={loading}
                    >
                      <span>
                        {loading ? "Sending code..." : "Send verification code"}
                      </span>
                      <ArrowRight size={18} />
                    </button>
                  </form>
                </>
              ) : (
                <>
                  <h2>
                    Verify your<br />
                    <span>identity.</span>
                  </h2>

                  <p className="auth-v2-description">
                    Enter the 6-digit code sent to <strong>{email}</strong>.
                    The code expires in 5 minutes.
                  </p>

                  {error && (
                    <div className="auth-v2-error" role="alert">
                      {error}
                    </div>
                  )}

                  <form onSubmit={verifyCode} className="auth-v2-form">
                    <label className="auth-v2-field">
                      <span>Verification code</span>
                      <div className="auth-v2-input-wrap">
                        <KeyRound size={16} />
                        <input
                          required
                          type="text"
                          inputMode="numeric"
                          autoComplete="one-time-code"
                          maxLength={6}
                          pattern="[0-9]{6}"
                          value={code}
                          onChange={(e) =>
                            setCode(e.target.value.replace(/\D/g, "").slice(0, 6))
                          }
                          placeholder="000000"
                          aria-label="6-digit verification code"
                        />
                      </div>
                    </label>

                    <button
                      type="submit"
                      className="auth-v2-submit"
                      disabled={loading || code.length !== 6}
                    >
                      <span>
                        {loading ? "Verifying..." : "Verify code"}
                      </span>
                      <ArrowRight size={18} />
                    </button>
                  </form>

                  <div className="auth-v2-signup-benefit">
                    <CheckCircle2 size={16} />
                    <span>Check your inbox and spam folder.</span>
                  </div>

                  <button
                    type="button"
                    className="auth-v2-back"
                    disabled={loading}
                    onClick={() => {
                      setStep("email");
                      setCode("");
                      setError("");
                    }}
                  >
                    <ArrowLeft size={15} />
                    Change email address
                  </button>

                  <button
                    type="button"
                    className="auth-v2-back"
                    disabled={loading}
                    onClick={() => requestCode()}
                  >
                    <Mail size={15} />
                    Resend verification code
                  </button>
                </>
              )}

              <p className="auth-v2-signup">
                Remember your password?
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
            Your account security is important to us.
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
