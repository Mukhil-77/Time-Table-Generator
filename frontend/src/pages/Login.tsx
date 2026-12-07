import { FormEvent, useEffect, useState } from "react";
import { CalendarClock, ShieldCheck } from "lucide-react";
import { useAuth } from "../store";

export default function Login() {
  const { login, signup } = useAuth();
  const [mode, setMode] = useState<"in" | "up">("in");
  const [org, setOrg] = useState("");
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [pw, setPw] = useState("");
  const [pw2, setPw2] = useState("");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const [hint, setHint] = useState("");
  useEffect(() => { fetch("/api/health").then((r) => r.json()).then((h) => setHint(h.setup_needed ? h.setup_hint : "")).catch(() => {}); }, []);
  const submit = async (e: FormEvent) => {
    e.preventDefault(); setErr("");
    if (mode === "up" && pw !== pw2) { setErr("The two passwords do not match"); return; }
    setBusy(true);
    try { mode === "in" ? await login(email, pw) : await signup(org, name, email, pw); }
    catch (x: any) {
      setErr(x.message);
      if (mode === "up" && /already exists/i.test(x.message)) setMode("in");
      setBusy(false);
    }
  };
  return (
    <div className="login"><form className="card" onSubmit={submit}>
      <div className="row mb"><div className="brand"><div className="lg"><CalendarClock size={20} /></div><div><b>Timetable &amp; Substitution</b><span>Management System</span></div></div></div>
      {hint && <div className="pill warn mb" role="status" style={{ whiteSpace: "normal", display: "flex" }}>{hint}</div>}
      <div className="tabs mb" style={{ display: "flex" }} role="tablist">
        <button type="button" role="tab" className={mode === "in" ? "on" : ""} style={{ flex: 1 }} onClick={() => { setMode("in"); setErr(""); }}>Sign in</button>
        <button type="button" role="tab" className={mode === "up" ? "on" : ""} style={{ flex: 1 }} onClick={() => { setMode("up"); setErr(""); }}>Create account</button>
      </div>
      {mode === "up" && <>
        <label className="f"><span className="t">College / organisation name</span><input value={org} onChange={(e) => setOrg(e.target.value)} required minLength={2} placeholder="e.g. Sunrise Engineering College" autoFocus /></label>
        <label className="f"><span className="t">Your name</span><input value={name} onChange={(e) => setName(e.target.value)} required minLength={2} autoComplete="name" /></label>
      </>}
      <label className="f"><span className="t">E-mail</span><input type="email" value={email} onChange={(e) => setEmail(e.target.value)} required autoFocus={mode === "in"} autoComplete="username" /></label>
      <label className="f"><span className="t">Password{mode === "up" ? " (at least 8 characters)" : ""}</span><input type="password" value={pw} onChange={(e) => setPw(e.target.value)} required minLength={mode === "up" ? 8 : 1} autoComplete={mode === "up" ? "new-password" : "current-password"} /></label>
      {mode === "up" && <label className="f"><span className="t">Confirm password</span><input type="password" value={pw2} onChange={(e) => setPw2(e.target.value)} required autoComplete="new-password" /></label>}
      {err && <div className="pill bad mb" role="alert" style={{ whiteSpace: "normal", display: "flex" }}>{err}</div>}
      <button type="submit" className="btn pri" style={{ width: "100%" }} disabled={busy}>{busy ? "Please wait…" : mode === "in" ? "Sign in" : "Create my workspace"}</button>
      {mode === "up" && <p className="mut sm mt" style={{ display: "flex", gap: 6 }}><ShieldCheck size={15} style={{ flex: "none", marginTop: 2 }} />Each college gets its own private workspace. Your classes, faculty, timetables and users are never visible to anyone else.</p>}
      <p className="mut sm mt center">{mode === "in" ? "New here? " : "Already have an account? "}<a href="#" onClick={(e) => { e.preventDefault(); setMode(mode === "in" ? "up" : "in"); setErr(""); }}>{mode === "in" ? "Create an account" : "Sign in"}</a></p>
    </form></div>
  );
}
