# ADR-0006: Store rich text as allow-listed HTML, sanitised twice

- **Status:** Accepted (new). Replaces "Markdown serialisation" in A1.
- **Area:** publishing

## Context

Posts and drafts are written with a rich-text editor. Headings, lists, bold, italic and
links must survive saving and reloading. Content written by one user must never run script
in another user's browser, and only `http`, `https` and `mailto` links are allowed. A1
planned to serialise Tiptap content to Markdown.

## Options considered

1. **Markdown** (A1): needs a Markdown converter in both directions, and Markdown can carry
   raw HTML, so it still needs sanitising.
2. **Editor JSON** (ProseMirror): safe if rendered with the editor, but the backend would
   need a JSON schema validator, and producing plain text for search and the LLM is harder.
3. **HTML cleaned by an allow-list sanitiser** on the backend.

## Decision

Option 3.
- **Editor:** Tiptap produces HTML.
- **Backend sanitiser:** the backend cleans every body with `nh3`
  (`app/services/rich_text.py`). It keeps only these tags: p, br, h1–h3, strong/b, em/i, u, s,
  ul, ol, li, a, blockquote, code, pre and hr.
  - It removes `script` and `style` together with their content.
  - It keeps a link only if it is absolute `http`, `https` or `mailto`; nh3 alone would let
    `//host` and relative links through.
  - It adds `rel="noopener noreferrer nofollow ugc"` and `target="_blank"` to every link.
- **Browser:** the frontend cleans the HTML again with DOMPurify before display
  (`RichTextView`) and forces safe link attributes.
- **Plain text:** a plain-text copy (`body_text`) is stored for length rules, search and the
  LLM.
- **Comments** are plain text and are never rendered as HTML.

## Consequences

- **+** Two independent sanitisers, so a bug in one alone does not cause XSS. The tests cover
  11 classic payloads and a save-and-reload round trip.
- **+** Stored HTML is ready to display, and the plain-text copy keeps markup away from the LLM.
- **−** Formatting outside the allow-list (tables, images, colours) is dropped silently.
  The editor toolbar offers only allowed formatting, so authors rarely notice.
