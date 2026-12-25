import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { GeneratedImage } from "../types";
import { Lightbox } from "./Lightbox";

const img: GeneratedImage = {
  name: "slide-01.png",
  url: "/output/slide-01.png",
  prompt: "A mountain at dawn",
};

const imgNoPrompt: GeneratedImage = {
  name: "slide-02.png",
  url: "/output/slide-02.png",
  prompt: null,
};

describe("Lightbox", () => {
  it("renders nothing visible when image is null", () => {
    render(<Lightbox image={null} onClose={() => {}} />);
    // dialog is in the DOM but not open
    const dialog = document.querySelector("dialog");
    expect(dialog).toBeInTheDocument();
    expect(dialog).not.toHaveAttribute("open");
  });

  it("opens the dialog when an image is provided", () => {
    render(<Lightbox image={img} onClose={() => {}} />);
    const dialog = document.querySelector("dialog");
    expect(dialog).toHaveAttribute("open");
  });

  it("renders the image with correct src and alt", () => {
    render(<Lightbox image={img} onClose={() => {}} />);
    const image = screen.getByRole("img");
    expect(image).toHaveAttribute("src", "/output/slide-01.png");
    expect(image).toHaveAttribute("alt", "slide-01.png");
  });

  it("shows the prompt text when available", () => {
    render(<Lightbox image={img} onClose={() => {}} />);
    expect(screen.getByText("A mountain at dawn")).toBeInTheDocument();
    expect(screen.getByText("slide-01.png")).toBeInTheDocument();
  });

  it("omits the prompt block when prompt is null", () => {
    render(<Lightbox image={imgNoPrompt} onClose={() => {}} />);
    expect(screen.queryByText("slide-01.png")).not.toBeInTheDocument();
  });

  it("calls onClose when Escape is pressed (native dialog close event)", () => {
    const onClose = vi.fn();
    render(<Lightbox image={img} onClose={onClose} />);
    const dialog = document.querySelector("dialog") as HTMLDialogElement;
    // Simulate Escape: in real browsers showModal() traps Escape → fires 'close'.
    // In jsdom we fire the close event directly to test the wiring.
    fireEvent(dialog, new Event("close"));
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it("calls onClose when the backdrop (dialog element itself) is clicked", () => {
    const onClose = vi.fn();
    render(<Lightbox image={img} onClose={onClose} />);
    const dialog = document.querySelector("dialog") as HTMLDialogElement;
    // Simulate a click whose target is the dialog element (backdrop area)
    fireEvent.click(dialog);
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it("does NOT call onClose when clicking inside the dialog content", () => {
    const onClose = vi.fn();
    render(<Lightbox image={img} onClose={onClose} />);
    const image = screen.getByRole("img");
    fireEvent.click(image);
    expect(onClose).not.toHaveBeenCalled();
  });

  it("dialog element has no explicit tabIndex override (uses native focus management)", () => {
    render(<Lightbox image={img} onClose={() => {}} />);
    const dialog = document.querySelector("dialog") as HTMLDialogElement;
    // The component must not override <dialog>'s native focus with tabIndex="-1",
    // which would break keyboard navigation.
    expect(dialog.getAttribute("tabindex")).toBeNull();
  });
});
