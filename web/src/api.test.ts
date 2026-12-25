import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { api } from "./api";

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

function mockFetch(status: number, body: unknown, contentType = "application/json") {
  const response = new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": contentType },
  });
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(response));
}

afterEach(() => {
  vi.restoreAllMocks();
});

// ---------------------------------------------------------------------------
// json() helper — HTTP error handling
// ---------------------------------------------------------------------------

describe("api HTTP error handling", () => {
  it("throws on 404 using statusText when body has no detail", async () => {
    mockFetch(404, { msg: "missing" });
    await expect(api.getOptions()).rejects.toThrow();
  });

  it("throws on 500 with the detail field from the JSON body", async () => {
    mockFetch(500, { detail: "Internal pipeline failure" });
    await expect(api.getOptions()).rejects.toThrow("Internal pipeline failure");
  });

  it("throws on 422 with statusText when body is not parseable JSON", async () => {
    // Simulate a non-JSON error body
    const badResponse = new Response("not json", {
      status: 422,
      headers: { "Content-Type": "text/plain" },
      // Response.statusText defaults to "" in the Fetch spec when constructed programmatically
    });
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(badResponse));
    // Should still throw (with empty or non-detail message)
    await expect(api.getOptions()).rejects.toThrow();
  });

  it("resolves on 200 with the parsed JSON", async () => {
    mockFetch(200, {
      pipelines: [],
      imagePresets: [],
      pipelinePresets: {},
      styles: [],
      providers: [],
      aspectRatios: [],
      qualities: [],
      outputFormats: [],
      sizes: [],
    });
    const opts = await api.getOptions();
    expect(opts.pipelines).toEqual([]);
  });

  it("getJob throws when the server returns an error", async () => {
    mockFetch(404, { detail: "job not found" });
    await expect(api.getJob("abc123")).rejects.toThrow("job not found");
  });

  it("createJob throws on non-2xx", async () => {
    mockFetch(400, { detail: "bad config" });
    const file = new File(["content"], "essay.md", { type: "text/markdown" });
    await expect(api.createJob({ pipeline: "slide" }, file)).rejects.toThrow("bad config");
  });
});

// ---------------------------------------------------------------------------
// streamEvents — SSE handling and malformed payload behavior
// ---------------------------------------------------------------------------

// Minimal EventSource stub
class FakeEventSource {
  static instance: FakeEventSource | null = null;
  url: string;
  onmessage: ((e: MessageEvent) => void) | null = null;
  onerror: (() => void) | null = null;
  private _listeners: Record<string, Array<(e: MessageEvent) => void>> = {};
  closed = false;

  constructor(url: string) {
    this.url = url;
    FakeEventSource.instance = this;
  }

  addEventListener(type: string, handler: (e: MessageEvent) => void) {
    if (!this._listeners[type]) this._listeners[type] = [];
    this._listeners[type].push(handler);
  }

  emit(type: string, data: string) {
    const evt = new MessageEvent(type, { data });
    if (type === "message" && this.onmessage) {
      this.onmessage(evt);
    }
    for (const h of this._listeners[type] ?? []) {
      h(evt);
    }
  }

  close() {
    this.closed = true;
  }
}

/** Retrieve the FakeEventSource created by the last streamEvents call or throw. */
function getLastES(): FakeEventSource {
  const es = FakeEventSource.instance;
  if (es === null) throw new Error("No FakeEventSource was created");
  return es;
}

beforeEach(() => {
  FakeEventSource.instance = null;
  vi.stubGlobal("EventSource", FakeEventSource);
});

describe("api.streamEvents", () => {
  it("calls onLine for each valid message frame", () => {
    const onLine = vi.fn();
    const onEnd = vi.fn();
    api.streamEvents("job-1", onLine, onEnd);

    const es = getLastES();
    es.emit("message", JSON.stringify({ line: "Step 1 done" }));
    es.emit("message", JSON.stringify({ line: "Step 2 done" }));

    expect(onLine).toHaveBeenCalledTimes(2);
    expect(onLine).toHaveBeenCalledWith("Step 1 done");
    expect(onLine).toHaveBeenCalledWith("Step 2 done");
  });

  it("calls onEnd with 'done' status and closes when end event fires", () => {
    const onLine = vi.fn();
    const onEnd = vi.fn();
    api.streamEvents("job-2", onLine, onEnd);

    const es = getLastES();
    es.emit("end", JSON.stringify({ status: "done" }));

    expect(onEnd).toHaveBeenCalledWith("done");
    expect(es.closed).toBe(true);
  });

  it("calls onEnd with 'error' status for error state", () => {
    const onLine = vi.fn();
    const onEnd = vi.fn();
    api.streamEvents("job-3", onLine, onEnd);

    const es = getLastES();
    es.emit("end", JSON.stringify({ status: "error" }));

    expect(onEnd).toHaveBeenCalledWith("error");
    expect(es.closed).toBe(true);
  });

  it("closes the EventSource when the returned cleanup is called", () => {
    const close = api.streamEvents("job-4", vi.fn(), vi.fn());
    const es = getLastES();
    expect(es.closed).toBe(false);
    close();
    expect(es.closed).toBe(true);
  });

  it("surfaces malformed message frames as a parse-error line to onLine", () => {
    const onLine = vi.fn();
    const onEnd = vi.fn();
    api.streamEvents("job-5", onLine, onEnd);

    const es = getLastES();
    expect(() => es.emit("message", "not-json-at-all")).not.toThrow();
    expect(onLine).toHaveBeenCalledTimes(1);
    expect(onLine.mock.calls[0][0]).toMatch(/\[stream error/);
  });

  it("silently ignores message frames missing the 'line' field (current behavior)", () => {
    // PINNED: frames with valid JSON but no 'line' key are silently dropped.
    const onLine = vi.fn();
    api.streamEvents("job-6", onLine, vi.fn());

    const es = getLastES();
    es.emit("message", JSON.stringify({ status: "running" })); // no 'line' key
    expect(onLine).not.toHaveBeenCalled();
  });

  it("falls back to onEnd('done') when the end event payload is malformed", () => {
    // PINNED: malformed end-event payload falls back to status='done'.
    const onEnd = vi.fn();
    api.streamEvents("job-7", vi.fn(), onEnd);

    const es = getLastES();
    es.emit("end", "not-valid-json");

    expect(onEnd).toHaveBeenCalledWith("done");
    expect(es.closed).toBe(true);
  });

  it("closes the EventSource on error", () => {
    api.streamEvents("job-8", vi.fn(), vi.fn());
    const es = getLastES();
    expect(es.closed).toBe(false);
    es.onerror?.();
    expect(es.closed).toBe(true);
  });
});
