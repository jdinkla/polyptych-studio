import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { api } from "../api";
import type { JobDetail, JobSummary } from "../types";
import { Job } from "./Job";

// ---------------------------------------------------------------------------
// Mocks
// ---------------------------------------------------------------------------

vi.mock("../api", () => ({
  api: {
    getJob: vi.fn(),
    streamEvents: vi.fn(),
    cancelJob: vi.fn(),
  },
}));

// ---------------------------------------------------------------------------
// Fixtures
// ---------------------------------------------------------------------------

const baseDetail: JobDetail = {
  id: "job-123",
  pipeline: "slide",
  status: "running",
  source_name: "essay.md",
  created_at: "2026-01-01T00:00:00Z",
  error: null,
  returncode: null,
  config: { pipeline: "slide" },
  manifest: null,
  images: [],
  command: ["polyptych", "deck", "essay.md"],
};

const doneDetail: JobDetail = {
  ...baseDetail,
  status: "done",
  images: [{ name: "slide-01.png", url: "/output/slide-01.png", prompt: "A mountain" }],
};

const errorDetail: JobDetail = {
  ...baseDetail,
  status: "error",
  error: "Pipeline failed",
  returncode: 1,
};

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

/** Capture the SSE callbacks registered by streamEvents so tests can drive them. */
function captureStreamCallbacks() {
  let capturedOnLine: (line: string) => void = () => {};
  let capturedOnEnd: (status: string) => void = () => {};

  vi.mocked(api.streamEvents).mockImplementation((_id, onLine, onEnd) => {
    capturedOnLine = onLine;
    capturedOnEnd = onEnd;
    return () => {}; // no-op cleanup
  });

  return {
    emitLine: (line: string) => capturedOnLine(line),
    emitEnd: (status: string) => capturedOnEnd(status),
  };
}

/** Render <Job /> with the given job id in the URL. */
function renderJob(id = "job-123") {
  return render(
    <MemoryRouter initialEntries={[`/jobs/${id}`]}>
      <Routes>
        <Route path="/jobs/:id" element={<Job />} />
      </Routes>
    </MemoryRouter>,
  );
}

// ---------------------------------------------------------------------------
// Tests
// ---------------------------------------------------------------------------

beforeEach(() => {
  vi.clearAllMocks();
});

describe("Job — initial render", () => {
  it("shows the pipeline name and source after getJob resolves", async () => {
    vi.mocked(api.getJob).mockResolvedValue(baseDetail);
    vi.mocked(api.streamEvents).mockReturnValue(() => {});
    renderJob();
    await waitFor(() => expect(screen.getByText("slide")).toBeInTheDocument());
    expect(screen.getByText(/essay\.md/)).toBeInTheDocument();
  });

  it("shows a 'Waiting for output…' placeholder before any SSE lines arrive", async () => {
    vi.mocked(api.getJob).mockResolvedValue(baseDetail);
    vi.mocked(api.streamEvents).mockReturnValue(() => {});
    renderJob();
    await waitFor(() => expect(screen.getByText("slide")).toBeInTheDocument());
    expect(screen.getByText(/Waiting for output/)).toBeInTheDocument();
  });

  it("displays an error box when getJob fails", async () => {
    vi.mocked(api.getJob).mockRejectedValue(new Error("not found"));
    vi.mocked(api.streamEvents).mockReturnValue(() => {});
    renderJob();
    await waitFor(() => expect(screen.getByText("not found")).toBeInTheDocument());
  });
});

describe("Job — SSE streaming", () => {
  it("appends log lines as they arrive over the SSE stream", async () => {
    vi.mocked(api.getJob).mockResolvedValue(baseDetail);
    const { emitLine } = captureStreamCallbacks();

    renderJob();
    await waitFor(() => expect(screen.getByText("slide")).toBeInTheDocument());

    emitLine("$ polyptych deck essay.md");
    emitLine("✓ task-01 complete");

    await waitFor(() => expect(screen.getByText("$ polyptych deck essay.md")).toBeInTheDocument());
    expect(screen.getByText("✓ task-01 complete")).toBeInTheDocument();
  });

  it("updates the status badge to 'done' when the end event fires", async () => {
    vi.mocked(api.getJob)
      .mockResolvedValueOnce(baseDetail) // initial fetch
      .mockResolvedValueOnce(doneDetail); // refresh after end event

    const { emitEnd } = captureStreamCallbacks();

    renderJob();
    await waitFor(() => expect(screen.getByText("slide")).toBeInTheDocument());

    emitEnd("done");

    await waitFor(() => {
      // The badge element shows the status text
      expect(screen.getByText("done")).toBeInTheDocument();
    });
  });

  it("updates the status badge to 'error' on error end event", async () => {
    vi.mocked(api.getJob).mockResolvedValueOnce(baseDetail).mockResolvedValueOnce(errorDetail);

    const { emitEnd } = captureStreamCallbacks();

    renderJob();
    await waitFor(() => expect(screen.getByText("slide")).toBeInTheDocument());

    emitEnd("error");

    await waitFor(() => {
      expect(screen.getByText("error")).toBeInTheDocument();
    });
  });

  it("shows generated images after the stream completes with done status", async () => {
    vi.mocked(api.getJob).mockResolvedValueOnce(baseDetail).mockResolvedValueOnce(doneDetail);

    const { emitEnd } = captureStreamCallbacks();

    renderJob();
    await waitFor(() => expect(screen.getByText("slide")).toBeInTheDocument());

    emitEnd("done");

    await waitFor(() => {
      expect(screen.getByAltText("slide-01.png")).toBeInTheDocument();
    });
  });

  it("shows manifest key/value pairs when available", async () => {
    const withManifest: JobDetail = {
      ...doneDetail,
      manifest: { image_provider: "openai", quality: "high" },
    };
    vi.mocked(api.getJob).mockResolvedValue(withManifest);
    vi.mocked(api.streamEvents).mockReturnValue(() => {});

    renderJob();

    await waitFor(() => expect(screen.getByText("image_provider")).toBeInTheDocument());
    expect(screen.getByText("openai")).toBeInTheDocument();
    expect(screen.getByText("quality")).toBeInTheDocument();
    expect(screen.getByText("high")).toBeInTheDocument();
  });

  it("shows 'no images' message when status is done but images list is empty", async () => {
    const doneNoImages: JobDetail = { ...baseDetail, status: "done" };
    vi.mocked(api.getJob).mockResolvedValue(doneNoImages);
    vi.mocked(api.streamEvents).mockReturnValue(() => {});

    renderJob();

    await waitFor(() =>
      expect(screen.getByText(/Finished, but no images were found/)).toBeInTheDocument(),
    );
  });
});

// ---------------------------------------------------------------------------
// Cancel button
// ---------------------------------------------------------------------------

describe("Job — cancel button", () => {
  it("shows a cancel button only when the job is running", async () => {
    vi.mocked(api.getJob).mockResolvedValue(baseDetail); // status: running
    vi.mocked(api.streamEvents).mockReturnValue(() => {});

    renderJob();
    await waitFor(() => expect(screen.getByText("slide")).toBeInTheDocument());

    expect(screen.getByRole("button", { name: /cancel run/i })).toBeInTheDocument();
  });

  it("does not show a cancel button when the job is done", async () => {
    vi.mocked(api.getJob).mockResolvedValue(doneDetail);
    vi.mocked(api.streamEvents).mockReturnValue(() => {});

    renderJob();
    await waitFor(() => expect(screen.getByText("slide")).toBeInTheDocument());

    expect(screen.queryByRole("button", { name: /cancel run/i })).not.toBeInTheDocument();
  });

  it("calls api.cancelJob and updates the status badge to 'cancelled' on success", async () => {
    vi.mocked(api.getJob).mockResolvedValue(baseDetail);
    vi.mocked(api.streamEvents).mockReturnValue(() => {});

    const cancelledSummary: JobSummary = {
      id: "job-123",
      pipeline: "slide",
      status: "cancelled",
      source_name: "essay.md",
      created_at: "2026-01-01T00:00:00Z",
      error: null,
      returncode: null,
    };
    vi.mocked(api.cancelJob).mockResolvedValue(cancelledSummary);

    renderJob();
    await waitFor(() =>
      expect(screen.getByRole("button", { name: /cancel run/i })).toBeInTheDocument(),
    );

    fireEvent.click(screen.getByRole("button", { name: /cancel run/i }));

    await waitFor(() => {
      expect(api.cancelJob).toHaveBeenCalledWith("job-123");
      expect(screen.getByText("cancelled")).toBeInTheDocument();
    });
  });

  it("shows an error box when cancelJob fails", async () => {
    vi.mocked(api.getJob).mockResolvedValue(baseDetail);
    vi.mocked(api.streamEvents).mockReturnValue(() => {});
    vi.mocked(api.cancelJob).mockRejectedValue(new Error("Job not running"));

    renderJob();
    await waitFor(() =>
      expect(screen.getByRole("button", { name: /cancel run/i })).toBeInTheDocument(),
    );

    fireEvent.click(screen.getByRole("button", { name: /cancel run/i }));

    await waitFor(() => {
      expect(screen.getByText("Job not running")).toBeInTheDocument();
    });
  });

  it("shows a 'This run was cancelled' notice when status is cancelled", async () => {
    const cancelledDetail: JobDetail = { ...baseDetail, status: "cancelled" };
    vi.mocked(api.getJob).mockResolvedValue(cancelledDetail);
    vi.mocked(api.streamEvents).mockReturnValue(() => {});

    renderJob();

    await waitFor(() => expect(screen.getByText(/This run was cancelled/)).toBeInTheDocument());
  });
});
