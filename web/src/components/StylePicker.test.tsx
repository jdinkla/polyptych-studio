import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { Style } from "../types";
import { StylePicker } from "./StylePicker";

const styles: Style[] = [
  {
    name: "watercolor",
    category: "anime",
    path: "prompts/style-transfer/anime/watercolor.md",
    thumbnail: null,
  },
  {
    name: "noir-detective",
    category: "noir",
    path: "prompts/style-transfer/noir/noir-detective.md",
    thumbnail: "prompts/style-transfer/noir/noir-detective.thumb.webp",
  },
];

describe("StylePicker", () => {
  it("filters styles by query", () => {
    render(<StylePicker styles={styles} value={null} onChange={() => {}} />);
    // both visible initially (+ the 'No style' chip)
    expect(screen.getByText("watercolor")).toBeInTheDocument();
    expect(screen.getByText(/noir detective/)).toBeInTheDocument();

    fireEvent.change(screen.getByPlaceholderText(/Search/), { target: { value: "noir" } });
    expect(screen.queryByText("watercolor")).not.toBeInTheDocument();
    expect(screen.getByText(/noir detective/)).toBeInTheDocument();
  });

  it("emits the style path on select", () => {
    const onChange = vi.fn();
    render(<StylePicker styles={styles} value={null} onChange={onChange} />);
    fireEvent.click(screen.getByText("watercolor"));
    expect(onChange).toHaveBeenCalledWith("prompts/style-transfer/anime/watercolor.md");
  });

  it("shows an enlarge button only for styles that have a thumbnail", () => {
    render(<StylePicker styles={styles} value={null} onChange={() => {}} />);
    const enlargeButtons = screen.getAllByRole("button", { name: /enlarge/i });
    // only noir-detective has a thumbnail
    expect(enlargeButtons).toHaveLength(1);
    expect(enlargeButtons[0]).toHaveAccessibleName("Enlarge noir-detective preview");
  });

  it("opens the lightbox on enlarge without changing the selection", () => {
    const onChange = vi.fn();
    render(<StylePicker styles={styles} value={null} onChange={onChange} />);
    // dialog present but closed initially
    expect(document.querySelector("dialog")).not.toHaveAttribute("open");

    fireEvent.click(screen.getByRole("button", { name: /enlarge/i }));

    const dialog = document.querySelector("dialog");
    expect(dialog).toHaveAttribute("open");
    const image = screen.getByRole("img");
    expect(image).toHaveAttribute(
      "src",
      "/api/assets/prompts/style-transfer/noir/noir-detective.thumb.webp",
    );
    // enlarging must not select the style
    expect(onChange).not.toHaveBeenCalled();
  });
});
