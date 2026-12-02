import React from "react";
import ReactDOM from "react-dom/client";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import "./styles.css";
import { AuthProvider, MasterProvider, useAuth } from "./store";
import Layout from "./components/Layout";
import { Spinner } from "./components/ui";
import Login from "./pages/Login";
import Dashboard from "./pages/Dashboard";
import Builder from "./pages/Builder";
import Periods from "./pages/Periods";
import Settings from "./pages/Settings";
import Reports, { Workload } from "./pages/Reports";
import Assistant from "./pages/Assistant";
import { AuditLog, Classes, Departments, FacultyPage, Rooms, Subjects, Substitutions, UsersPage } from "./pages/Master";

function Gate() {
  const { user, ready } = useAuth();
  if (!ready) return <div className="empty"><Spinner /></div>;
  if (!user) return <Login />;
  const admin = user.role === "admin", staff = user.role !== "faculty";
  return (
    <MasterProvider>
      <Routes>
        <Route element={<Layout />}>
          <Route index element={<Dashboard />} />
          <Route path="builder" element={<Builder />} />
          <Route path="departments" element={<Departments />} />
          <Route path="classes" element={<Classes />} />
          <Route path="subjects" element={<Subjects />} />
          <Route path="faculty" element={<FacultyPage />} />
          <Route path="rooms" element={<Rooms />} />
          <Route path="periods" element={<Periods />} />
          <Route path="workload" element={<Workload />} />
          <Route path="substitutions" element={<Substitutions />} />
          <Route path="reports" element={<Reports />} />
          <Route path="assistant" element={staff ? <Assistant /> : <Navigate to="/" />} />
          <Route path="users" element={admin ? <UsersPage /> : <Navigate to="/" />} />
          <Route path="audit" element={admin ? <AuditLog /> : <Navigate to="/" />} />
          <Route path="settings" element={<Settings />} />
          <Route path="*" element={<Navigate to="/" />} />
        </Route>
      </Routes>
    </MasterProvider>
  );
}

ReactDOM.createRoot(document.getElementById("root")!).render(<React.StrictMode><BrowserRouter><AuthProvider><Gate /></AuthProvider></BrowserRouter></React.StrictMode>);
