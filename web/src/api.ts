import type { JobConfig, JobDetail, JobSummary, Options } from "./types";

async function json<T>(res: Response): Promise<T> {
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const body = await res.json();
      detail = body.detail ?? detail;
    } catch {
      // ignore parse failure, keep statusText
    }
    throw new Error(detail);
  }
  return res.json() as Promise<T>;
}

export const api = {
  getOptions: () => fetch("/api/options").then((r) => json<Options>(r)),

  listJobs: () => fetch("/api/jobs").then((r) => json<JobSummary[]>(r)),

  getJob: (id: string) => fetch(`/api/jobs/${id}`).then((r) => json<JobDetail>(r)),

  createJob: (config: JobConfig, file: File): Promise<JobSummary> => {
    const form = new FormData();
    form.append("config", JSON.stringify(config));
    form.append("file", file);
    return fetch("/api/jobs", { method: "POST", body: form }).then(json<JobSummary>);
  },

  cancelJob: (id: string): Promise<JobSummary> =>
    fetch(`/api/jobs/${id}/cancel`, { method: "POST" }).then((r) => json<JobSummary>(r)),

  /** Open an SSE stream of log lines; calls onEnd with the final status. */
  streamEvents(
    id: string,
    onLine: (line: string) => void,
    onEnd: (status: string) => void,
  ): () => void {
    const es = new EventSource(`/api/jobs/${id}/events`);
    es.onmessage = (e) => {
      try {
        const { line } = JSON.parse(e.data);
        if (typeof line === "string") onLine(line);
      } catch {
        onLine(`[stream error: malformed frame — ${String(e.data).slice(0, 120)}]`);
      }
    };
    es.addEventListener("end", (e) => {
      try {
        const { status } = JSON.parse((e as MessageEvent).data);
        onEnd(status);
      } catch {
        onEnd("done");
      }
      es.close();
    });
    es.onerror = () => es.close();
    return () => es.close();
  },
};
