import { FormEvent, useState } from "react";
import { CalendarClock } from "lucide-react";
import { useAuth } from "../store";

export default function Login() {
  const { login } = useAuth();
  const [email, setEmail] = useState("");
  const [pw, setPw] = useState("");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const submit = async (e: FormEvent) => {
    e.preventDefault(); setBusy(true); setErr("");
    try { await login(email, pw); } catch (x: any) { setErr(x.message); setBusy(false); }
  };
  return (
    <div className="login"><form className="card" onSubmit={submit}>
      <div className="row mb"><div className="brand"><div className="lg"><CalendarClock size={20} /></div><div><b>Timetable &amp; Substitution</b><span>Management System</span></div></div></div>
      <h2 className="mb">Sign in</h2>
      <label className="f"><span className="t">E-mail</span><input type="email" value={email} onChange={(e) => setEmail(e.target.value)} required autoFocus autoComplete="username" /></label>
      <label className="f"><span className="t">Password</span><input type="password" value={pw} onChange={(e) => setPw(e.target.value)} required autoComplete="current-password" /></label>
      {err && <div className="pill bad mb" role="alert" style={{ whiteSpace: "normal" }}>{err}</div>}
      <button className="btn pri" style={{ width: "100%" }} disabled={busy}>{busy ? "Signing in…" : "Sign in"}</button>
    </form></div>
  );
}
