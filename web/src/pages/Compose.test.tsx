import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { api } from "../api";
import type { Options } from "../types";
import { Compose } from "./Compose";

// ---------------------------------------------------------------------------
// Mocks
// ---------------------------------------------------------------------------

vi.mock("../api", () => ({
  api: {
    getOptions: vi.fn(),
    createJob: vi.fn(),
  },
}));

// react-router-dom navigate spy — MemoryRouter provides the real router context,
// but we need to observe navigate() calls.
const mockNavigate = vi.fn();
vi.mock("react-router-dom", async (importOriginal) => {
  const actual = await importOriginal<typeof import("react-router-dom")>();
  return { ...actual, useNavigate: () => mockNavigate };
});

// ---------------------------------------------------------------------------
// Fixtures
// ---------------------------------------------------------------------------

const minimalOptions: Options = {
  pipelines: [
    {
      name: "slide",
      subcommand: "deck",
      label: "Slide deck",
      default_provider: "gemini",
      supports_variants: false,
      description: "Classic slide deck",
    },
    {
      name: "infographic",
      subcommand: "infographic",
      label: "Infographic",
      default_provider: "gemini",
      supports_variants: true,
      description: "Single-page infographic",
    },
  ],
  imagePresets: [{ name: "openai-low", settings: {} }],
  pipelinePresets: {},
  styles: [],
  providers: ["gemini", "openai"],
  aspectRatios: ["16:9", "4:3"],
  qualities: ["low", "medium", "high"],
  outputFormats: ["png"],
  sizes: ["1024x1024"],
};

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

function renderCompose() {
  return render(
    <MemoryRouter>
      <Compose />
    </MemoryRouter>,
  );
}

// The pipeline label now also appears in the "Your composition" summary rail, so
// a bare getByText would be ambiguous. Scope card lookups to the pipeline grid.
function pipelineCard(name: string) {
  const grid = document.querySelector(".pipeline-grid") as HTMLElement;
  return within(grid).getByText(name).closest("button");
}

// Gate used by most tests to wait until options have loaded and the form rendered.
// The page heading is unambiguous (the pipeline label is not, post-rail).
const loaded = () => screen.getByText("Compose a polyptych");

// ---------------------------------------------------------------------------
// Tests
// ---------------------------------------------------------------------------

beforeEach(() => {
  vi.clearAllMocks();
  mockNavigate.mockClear();
});

describe("Compose — loading state", () => {
  it("shows a loading indicator while getOptions is pending", () => {
    // Never resolves — stays in pending state
    vi.mocked(api.getOptions).mockReturnValue(new Promise(() => {}));
    renderCompose();
    expect(screen.getByText(/Loading/)).toBeInTheDocument();
  });

  it("shows an error and a retry button when getOptions fails", async () => {
    vi.mocked(api.getOptions).mockRejectedValue(new Error("network error"));
    renderCompose();
    await waitFor(() => expect(screen.getByText("network error")).toBeInTheDocument());
    expect(screen.getByRole("button", { name: "Retry" })).toBeInTheDocument();
  });

  it("retries getOptions when the Retry button is clicked", async () => {
    // Fail once, then succeed on retry.
    vi.mocked(api.getOptions)
      .mockRejectedValueOnce(new Error("network error"))
      .mockResolvedValueOnce(minimalOptions);

    renderCompose();
    await waitFor(() => expect(screen.getByText("network error")).toBeInTheDocument());

    fireEvent.click(screen.getByRole("button", { name: "Retry" }));

    await waitFor(() => expect(loaded()).toBeInTheDocument());
    expect(screen.queryByText("network error")).not.toBeInTheDocument();
  });
});

describe("Compose — pipeline selection", () => {
  it("renders all pipelines from options", async () => {
    vi.mocked(api.getOptions).mockResolvedValue(minimalOptions);
    renderCompose();
    await waitFor(() => expect(loaded()).toBeInTheDocument());
    expect(pipelineCard("Slide deck")).toBeInTheDocument();
    expect(pipelineCard("Infographic")).toBeInTheDocument();
  });

  it("marks the slide pipeline active by default", async () => {
    vi.mocked(api.getOptions).mockResolvedValue(minimalOptions);
    renderCompose();
    await waitFor(() => expect(loaded()).toBeInTheDocument());
    // The active pipeline card has the 'active' class
    expect(pipelineCard("Slide deck")?.className).toContain("active");
  });

  it("switches the active pipeline when the user clicks another card", async () => {
    vi.mocked(api.getOptions).mockResolvedValue(minimalOptions);
    renderCompose();
    await waitFor(() => expect(loaded()).toBeInTheDocument());

    fireEvent.click(pipelineCard("Infographic") as HTMLElement);

    expect(pipelineCard("Infographic")?.className).toContain("active");
    expect(pipelineCard("Slide deck")?.className).not.toContain("active");
  });
});

describe("Compose — submit / Generate", () => {
  it("navigates to the job page when createJob succeeds", async () => {
    vi.mocked(api.getOptions).mockResolvedValue(minimalOptions);
    vi.mocked(api.createJob).mockResolvedValue({
      id: "job-xyz",
      pipeline: "slide",
      status: "queued",
      source_name: "essay.md",
      created_at: "2026-01-01T00:00:00Z",
      error: null,
      returncode: null,
    });
    renderCompose();
    await waitFor(() => expect(loaded()).toBeInTheDocument());

    const file = new File(["content"], "essay.md", { type: "text/markdown" });
    const input = document.querySelector('input[type="file"]') as HTMLInputElement;
    fireEvent.change(input, { target: { files: [file] } });

    fireEvent.click(screen.getByText("Generate"));

    await waitFor(() => expect(mockNavigate).toHaveBeenCalledWith("/jobs/job-xyz"));
  });

  it("shows an error when createJob fails", async () => {
    vi.mocked(api.getOptions).mockResolvedValue(minimalOptions);
    vi.mocked(api.createJob).mockRejectedValue(new Error("server down"));
    renderCompose();
    await waitFor(() => expect(loaded()).toBeInTheDocument());

    const file = new File(["content"], "essay.md", { type: "text/markdown" });
    const input = document.querySelector('input[type="file"]') as HTMLInputElement;
    fireEvent.change(input, { target: { files: [file] } });

    fireEvent.click(screen.getByText("Generate"));

    await waitFor(() => expect(screen.getByText("server down")).toBeInTheDocument());
  });

  it("disables Generate until a source document is chosen", async () => {
    vi.mocked(api.getOptions).mockResolvedValue(minimalOptions);
    renderCompose();
    await waitFor(() => expect(screen.getByText("Generate")).toBeInTheDocument());

    // No file yet: the CTA is disabled and the rail prompts for a source.
    expect(screen.getByText("Generate").closest("button")).toBeDisabled();
    expect(screen.getByText("Choose a source document to begin.")).toBeInTheDocument();

    // Choosing a file enables it.
    const file = new File(["content"], "essay.md", { type: "text/markdown" });
    const input = document.querySelector('input[type="file"]') as HTMLInputElement;
    fireEvent.change(input, { target: { files: [file] } });

    await waitFor(() => expect(screen.getByText("Generate").closest("button")).not.toBeDisabled());
  });
});
