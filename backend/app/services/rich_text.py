"""Rich-text cleaning: the stored format is allow-listed HTML.

The Tiptap editor in the browser produces HTML. The backend never trusts it:
every body is passed through ``nh3`` (a Rust HTML sanitiser) with a short
allow-list before it is stored, so content written by one user cannot run
script in another user's browser.
"""

import html
import re

import nh3

ALLOWED_TAGS = {
    "p", "br", "h1", "h2", "h3", "strong", "b", "em", "i", "u", "s",
    "ul", "ol", "li", "a", "blockquote", "code", "pre", "hr",
}  # fmt: skip
ALLOWED_ATTRIBUTES = {"a": {"href", "title"}}
ALLOWED_URL_SCHEMES = {"http", "https", "mailto"}
_ALLOWED_HREF = re.compile(r"^(https?://|mailto:)", re.IGNORECASE)

# Block-level tags become line breaks in the plain-text projection.
_BLOCK_BOUNDARY = re.compile(r"</(p|h[1-3]|li|blockquote|pre)>|<br\s*/?>|<hr\s*/?>", re.I)
_ANY_TAG = re.compile(r"<[^>]+>")


def _filter_attribute(tag: str, attribute: str, value: str) -> str | None:
    # nh3 keeps relative and protocol-relative links ("/x", "//evil.example");
    # the brief allows only absolute http, https and mailto links.
    if tag == "a" and attribute == "href":
        return value if _ALLOWED_HREF.match(value.strip()) else None
    return value


def sanitize_html(raw: str) -> str:
    """Return ``raw`` reduced to the allow-listed tags, attributes and links.

    ``<script>``/``<style>`` are removed with their content, event-handler
    attributes are dropped, and every surviving link gets
    ``rel="noopener noreferrer nofollow ugc"`` and ``target="_blank"``.
    """
    return nh3.clean(
        raw,
        tags=ALLOWED_TAGS,
        clean_content_tags={"script", "style"},
        attributes=ALLOWED_ATTRIBUTES,
        url_schemes=ALLOWED_URL_SCHEMES,
        attribute_filter=_filter_attribute,
        link_rel="noopener noreferrer nofollow ugc",
        set_tag_attribute_values={"a": {"target": "_blank"}},
    ).strip()


def html_to_text(safe_html: str) -> str:
    """Plain-text projection of already-sanitised HTML.

    Used for length rules, search and as the only body content sent to the
    LLM (no markup, no link targets).
    """
    text = _BLOCK_BOUNDARY.sub("\n", safe_html)
    text = html.unescape(_ANY_TAG.sub("", text))
    lines = [" ".join(line.split()) for line in text.splitlines()]
    return "\n".join(line for line in lines if line).strip()


def clean_plain_text(raw: str) -> str:
    """Strip any markup from text that must stay plain (e.g. AI summaries)."""
    return " ".join(html.unescape(nh3.clean(raw, tags=set())).split())
