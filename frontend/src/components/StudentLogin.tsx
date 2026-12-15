import { useState, type FormEvent } from "react";
import { api } from "../api";
import type { StudentProfile } from "../types";
import { SafetyLink } from "./SafetyLink";

interface StudentLoginProps {
  onLoggedIn: (student: StudentProfile) => void;
}

export function StudentLogin({ onLoggedIn }: StudentLoginProps) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [errorText, setErrorText] = useState("");
  const [busy, setBusy] = useState(false);

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setErrorText("");
    setBusy(true);
    try {
      const res = await api.login(email, password);
      onLoggedIn(res.student);
    } catch (err) {
      const raw = err instanceof Error ? err.message : "";
      if (raw.includes("account_temporarily_locked")) {
        setErrorText("Too many unsuccessful attempts. Sign-in is paused for 15 minutes.");
      } else if (raw.includes("role_not_permitted_for_portal")) {
        setErrorText("This portal is for student accounts only. Use the Campus Portal for staff sign-in.");
      } else if (raw.includes("invalid_credentials")) {
        setErrorText("Email or password did not match an active student account.");
      } else {
        setErrorText("Unable to reach the student sign-in service right now. Please try again.");
      }
    } finally {
      setBusy(false);
    }
  };

  return (
    <main className="min-h-screen bg-paper flex items-center justify-center p-4">
      <div className="w-full max-w-md rounded-xl bg-surface border border-line p-7 space-y-5">
        <div className="flex items-center gap-2.5">
          <img
            src="/lumen-logo.jpg"
            alt="LUMEN"
            className="w-9 h-9 rounded-lg object-cover border border-line shrink-0"
          />
          <div>
            <h1 className="font-heading text-xl font-bold text-deep">LUMEN Student Sign In</h1>
            <p className="text-xs text-[#4A606D]">Student accounts only</p>
          </div>
        </div>

        <p className="text-xs text-[#4A606D] leading-relaxed">
          Sign in with your university student email and password to view your personal summary and support options.
        </p>

        {errorText && (
          <div role="alert" className="rounded-lg border border-[#F0D39A] bg-[#FEF6E6] px-3.5 py-2.5 text-xs text-deep">
            {errorText}
          </div>
        )}

        <form onSubmit={handleSubmit} className="space-y-3.5">
          <div>
            <label htmlFor="student-email" className="block text-xs font-semibold text-deep mb-1">
              Student email
            </label>
            <input
              id="student-email"
              type="email"
              autoComplete="username"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              className="w-full rounded-lg border border-line bg-paper px-3 py-2 text-sm text-deep"
            />
          </div>
          <div>
            <label htmlFor="student-password" className="block text-xs font-semibold text-deep mb-1">
              Password
            </label>
            <input
              id="student-password"
              type="password"
              autoComplete="current-password"
              required
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className="w-full rounded-lg border border-line bg-paper px-3 py-2 text-sm text-deep"
            />
          </div>
          <button
            type="submit"
            disabled={busy}
            className="w-full px-4 py-2.5 rounded-lg bg-deep text-white text-sm font-semibold disabled:opacity-60"
          >
            {busy ? "Signing in..." : "Sign in"}
          </button>
        </form>

        <div className="pt-2 border-t border-line">
          <SafetyLink />
        </div>
      </div>
    </main>
  );
}
