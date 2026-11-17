# Gemini Image Best Practices

These guidelines apply to Gemini's native image models (not Imagen), which reason about the prompt before rendering. Use the Nano-Banana Pro structure with the Gemini-specific adjustments below.

## Nano-Banana Pro Format

Gemini responds well to the structured Nano-Banana Pro sections:

1. **GOAL** - Overall objective and context
2. **SUBJECT** - Main visual elements
3. **COMPOSITION** - Layout and spatial arrangement
4. **SETTING** - Environment and background
5. **LIGHTING** - Light sources, direction, quality
6. **TEXT_ELEMENTS** - Text with quotes and placement
7. **STYLE** - Visual aesthetic and medium
8. **FIDELITY** - Quality and detail level
9. **CONSISTENCY** - Elements for visual coherence

## Prompting Style

Gemini's native image generation works best with **descriptive narrative paragraphs**, not keyword lists. A coherent paragraph describing the scene produces better, more coherent results than disconnected terms.

- For realistic images: incorporate photography terms — camera angles, lens types, lighting setups, fine details
- For illustrations: be explicit about artistic style, line work, shading approach
- The Nano-Banana Pro sections naturally provide this narrative structure

## Gemini Strengths

- **World knowledge**: Interprets cultural and contextual references well
- **Text rendering**: Can render legible, stylized text for infographics, diagrams, and marketing assets; how reliably depends on the model in use
- **Multi-turn editing**: Iteratively refine images through conversational context
- **Reference images**: Supports up to 14 reference images (10 objects + 4 characters) for consistency
- **Abstract concepts**: Translates metaphorical descriptions effectively
- **Thinking mode**: Uses reasoning to work through complex prompts, generating interim test images before final output

## Text Rendering

Gemini's image models can render text directly in images, for infographics, menus, diagrams and marketing assets. How legible it comes out varies between models (the one in use is set in `image_model_config.yaml`), so write prompts that hold up on any of them:

- Keep text short and clear for best results
- Use common fonts (serif, sans-serif)
- Emphasize text importance in the prompt when it's critical

## Aspect Ratios

This pipeline requests one of 16:9, 4:3, 3:4, 9:16 or 1:1. The Gemini API also accepts 1:4, 1:8, 2:3, 3:2, 4:1, 4:5, 5:4, 8:1 and 21:9, but the pipeline does not request them (API-only).

## Resolution

This pipeline requests 1K or 2K output. The API's 512px and 4K resolutions are API-only here. Use resolution hints in prompts (e.g., "suitable for 2K display") to guide quality.

## Quality Descriptors

Gemini responds to:

- "high quality", "detailed", "professional"
- "photorealistic" or specific art styles
- Specific photography/illustration terminology

## Consistency Guidance

For maintaining visual consistency across slides:

- Reference the design system's motif and color palette explicitly
- Include consistency reminders in each prompt
- Use the CONSISTENCY section to list recurring visual elements
- Reference images can enforce consistency when available

## Notes

- All generated images include SynthID watermarks identifying AI generation
- Safety filters apply; avoid prompts that violate Google's Prohibited Use Policy
