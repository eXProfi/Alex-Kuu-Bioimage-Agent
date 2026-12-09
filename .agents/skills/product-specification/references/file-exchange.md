# Design the result for its recipient

Start from the handoff. Ask what the reader, colleague, machine or print shop will do with the output and which applications they actually have. Distinguish opening, editing, review/annotation, publishing/printing, sending a small preview, importing, and recovering the native project. These can require different representations. Compare candidate formats for each real use; record rationale for the default, the supported alternatives and any omission. Preserve already-requested formats as requirements. Use sources or explicit assumptions for compatibility claims.

For each selected import or export specify:

- Semantic content and unit (document, chapter, selected pages, individual image, editable source or flattened proof). State what remains editable, what is embedded, omitted or rasterized, and how the user will know before saving.
- Reader/editor, required spec/version or feature subset, input/output boundaries, Unicode and locale behavior. Include page order, orientation, reading direction, physical size, resolution, color profile, alpha, fonts, image quality or metadata where applicable.
- The visible route, destination and sensible default. Define scope/range, presets and format-dependent controls, filename/extension, naming order for batches, conflict/overwrite and cancellation. State validation, clear feedback, safe recovery and what survives partial failure. Include input limits and untrusted-file handling when importing.
- Real downstream proof. Open a representative result in the named recipient tool, inspect the material property that matters, and for editable interchange change an item and reopen it. For batches verify page count, names, sequence and collision behavior. A file extension, bytes written, or a library round trip alone does not demonstrate usability in the recipient's workflow.

The [worked comic example](../../../../examples/design-specification/README.md) distinguishes a PDF proof, editable DOCX review, lossless PNG delivery, small JPEG preview and CBZ reading archive. A CAD editor, database client and file-free service have different needs. For a genuinely file-free scope, record its delivery mechanism and why file exchange does not apply.
