import { FormEvent, useState } from "react";
import { api } from "../api";
import { toast, useAuth } from "../store";
import { Card, PageHead, Pill } from "../components/ui";

export default function Settings() {
  const { user } = useAuth();
  const [cur, setCur] = useState("");
  const [nw, setNw] = useState("");
  const [err, setErr] = useState("");
  const submit = async (e: FormEvent) => {
    e.preventDefault(); setErr("");
    try { await api.post("/auth/change-password", { current_password: cur, new_password: nw }); toast("Password changed"); setCur(""); setNw(""); } catch (x: any) { setErr(x.message); }
  };
  return (
    <>
      <PageHead title="Settings" sub="Your account" />
      <div className="grid g2">
        <Card title="Profile"><p><b>{user?.name}</b></p><p className="mut mb">{user?.email}</p><Pill>{user?.role}</Pill></Card>
        <Card title="Change password"><form onSubmit={submit}>
          <label className="f"><span className="t">Current password</span><input type="password" value={cur} onChange={(e) => setCur(e.target.value)} required autoComplete="current-password" /></label>
          <label className="f"><span className="t">New password (min. 8 characters)</span><input type="password" value={nw} onChange={(e) => setNw(e.target.value)} required minLength={8} autoComplete="new-password" /></label>
          {err && <div className="pill bad mb" style={{ whiteSpace: "normal" }}>{err}</div>}<button className="btn pri">Update password</button></form></Card>
      </div>
    </>
  );
}
