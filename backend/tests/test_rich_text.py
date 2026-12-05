"""Rich text is stored as allow-listed HTML and cannot carry script."""

import pytest

from app.services.rich_text import html_to_text, sanitize_html

FORMATTED = (
    "<h2>Agenda</h2><p>Bring <strong>laptops</strong> and <em>ideas</em>.</p>"
    "<ul><li>Intro</li><li>Build</li></ul><ol><li>One</li></ol>"
    "<blockquote>Quote</blockquote>"
    '<p>Details: <a href="https://example.org/a">site</a> or '
    '<a href="mailto:club@unipulse.example">email</a></p>'
)


def test_formatting_survives_save_and_reload(client, make, auth):
    user = make.user()
    created = client.post(
        "/api/posts",
        json={"title": "Formatted", "body_html": FORMATTED, "audience": "campus"},
        headers=auth(user),
    ).json()
    reloaded = client.get(f"/api/posts/{created['id']}", headers=auth(user)).json()["body_html"]
    for fragment in ("<h2>Agenda</h2>", "<strong>laptops</strong>", "<em>ideas</em>",
                     "<ul><li>Intro</li>", "<ol><li>One</li></ol>", "<blockquote>",
                     'href="https://example.org/a"', 'href="mailto:club@unipulse.example"'):  # fmt: skip
        assert fragment in reloaded


@pytest.mark.parametrize(
    "payload",
    [
        "<script>alert(1)</script>",
        '<img src=x onerror="alert(1)">',
        '<a href="javascript:alert(1)">x</a>',
        '<a href="JaVaScRiPt:alert(1)">x</a>',
        '<a href="data:text/html,<script>alert(1)</script>">x</a>',
        '<a href="//evil.example/x">x</a>',
        '<p onclick="alert(1)">x</p>',
        "<iframe src='https://evil.example'></iframe>",
        "<svg onload=alert(1)>",
        "<style>body{display:none}</style>",
        '<a href="vbscript:msgbox(1)">x</a>',
    ],
)
def test_dangerous_markup_is_removed(payload):
    cleaned = sanitize_html(f"<p>Safe text here.</p>{payload}").lower()
    for marker in ("<script", "onerror", "onclick", "onload", "javascript:", "vbscript:",
                   "data:", "<iframe", "<svg", "<style", "//evil"):  # fmt: skip
        assert marker not in cleaned


def test_links_get_safe_rel_and_target():
    cleaned = sanitize_html('<a href="https://example.org">x</a>')
    assert 'rel="noopener noreferrer nofollow ugc"' in cleaned
    assert 'target="_blank"' in cleaned


def test_xss_through_the_api_is_neutralised(client, make, auth):
    user = make.user()
    created = client.post(
        "/api/posts",
        json={
            "title": "Innocent",
            "body_html": "<p>Hello</p><img src=x onerror=\"fetch('//evil')\"><script>x()</script>",
            "audience": "campus",
        },
        headers=auth(user),
    ).json()
    assert created["body_html"] == "<p>Hello</p>"


def test_body_that_is_empty_after_cleaning_is_rejected(client, make, auth):
    response = client.post(
        "/api/posts",
        json={"title": "Empty", "body_html": "<script>only script</script>", "audience": "campus"},
        headers=auth(make.user()),
    )
    assert response.status_code == 422


def test_plain_text_projection_drops_markup():
    assert html_to_text("<h2>A</h2><p>b <strong>c</strong></p><ul><li>d</li></ul>") == "A\nb c\nd"
