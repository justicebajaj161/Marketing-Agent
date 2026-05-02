import { useEffect, useState } from "react";
import { Link, NavLink, Route, Routes } from "react-router-dom";

import { ProspectList } from "./pages/ProspectList";
import { ThreadDetail } from "./pages/ThreadDetail";
import { NewOutreach } from "./pages/NewOutreach";
import { ConfigEditor } from "./pages/ConfigEditor";
import { EventLog } from "./pages/EventLog";
import { getGmailStatus, disconnectGmail } from "./api/client";

export default function App() {
  const [gmailStatus, setGmailStatus] = useState<{ connected: boolean; inbox_email: string | null } | null>(null);

  useEffect(() => {
    getGmailStatus().then(setGmailStatus).catch(() => {});
  }, []);

  return (
    <div className="min-h-screen flex flex-col">
      <header className="border-b border-line bg-white sticky top-0 z-10">
        <div className="max-w-6xl mx-auto px-6 h-14 flex items-center justify-between">
          <Link to="/" className="font-semibold tracking-tight">
            Email Wake-Up Agent
          </Link>
          <nav className="flex gap-1 text-sm items-center">
            <NavItem to="/">Prospects</NavItem>
            <NavItem to="/new">New outreach</NavItem>
            <NavItem to="/events">Live events</NavItem>
            <NavItem to="/config">Config</NavItem>
            {gmailStatus?.connected ? (
              <span className="ml-2 inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md text-xs font-medium bg-green-50 text-green-700 border border-green-200">
                <span className="w-1.5 h-1.5 rounded-full bg-green-500 inline-block" />
                {gmailStatus.inbox_email ?? "Gmail connected"}
                <button
                  onClick={() => disconnectGmail().then(() => setGmailStatus({ connected: false, inbox_email: null }))}
                  className="ml-1 text-green-500 hover:text-red-500 font-bold leading-none"
                  title="Disconnect"
                >
                  ×
                </button>
              </span>
            ) : (
              <a
                href="/oauth/start"
                className="ml-2 inline-flex items-center px-3 py-1.5 rounded-md text-xs font-medium bg-ink text-paper hover:bg-stone-800"
              >
                Connect Gmail
              </a>
            )}
          </nav>
        </div>
      </header>

      <main className="flex-1 max-w-6xl mx-auto w-full px-6 py-8">
        <Routes>
          <Route path="/" element={<ProspectList />} />
          <Route path="/new" element={<NewOutreach />} />
          <Route path="/threads/:id" element={<ThreadDetail />} />
          <Route path="/events" element={<EventLog />} />
          <Route path="/config" element={<ConfigEditor />} />
        </Routes>
      </main>
    </div>
  );
}

function NavItem({ to, children }: { to: string; children: React.ReactNode }) {
  return (
    <NavLink
      to={to}
      end
      className={({ isActive }) =>
        `px-3 py-1.5 rounded-md ${
          isActive ? "bg-stone-100 text-ink" : "text-muted hover:text-ink"
        }`
      }
    >
      {children}
    </NavLink>
  );
}
