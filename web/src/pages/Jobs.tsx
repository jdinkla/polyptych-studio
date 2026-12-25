import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import type { JobSummary } from "../types";

export function Jobs() {
  const [jobs, setJobs] = useState<JobSummary[]>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api
      .listJobs()
      .then(setJobs)
      .catch((e) => setError(e.message));
  }, []);

  return (
    <main className="container">
      <h1 className="page-title">Runs</h1>
      <p className="page-sub">Jobs from this server session.</p>
      {error && <div className="error-box">{error}</div>}
      {jobs.length === 0 ? (
        <div className="empty">
          No runs yet. <Link to="/">Compose one →</Link>
        </div>
      ) : (
        <div className="job-list">
          {jobs.map((j) => (
            <Link to={`/jobs/${j.id}`} key={j.id} className="job-row">
              <span>
                <strong>{j.pipeline}</strong> · <span className="muted">{j.source_name}</span>
              </span>
              <span className={`badge ${j.status}`}>
                <span className="dot" /> {j.status}
              </span>
            </Link>
          ))}
        </div>
      )}
    </main>
  );
}
