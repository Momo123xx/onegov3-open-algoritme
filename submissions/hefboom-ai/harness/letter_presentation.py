"""Harness-only presentation of the letter: A4 sheets in the workbench preview and in print.

`paginate_letter` takes the product's complete letter HTML and returns the same document with two
harness files inlined in its head:

- `letter-a4.css` lays the letter out as A4 sheets (210 x 297 mm, 14 mm margins) and prints one
  sheet per A4 page;
- `letter-a4.js` moves the letter's own nodes into the sheets, so the preview shows the pages.

No words, facts, outcomes, source links or their order are changed. Without JavaScript, or without
this step, the letter is exactly what the product renders.
"""

from functools import lru_cache
from pathlib import Path

HERE = Path(__file__).resolve().parent
STYLE_ID = 'letter-a4-style'
SCRIPT_ID = 'letter-a4-script'


@lru_cache(maxsize=None)
def _inline() -> str:
    css = (HERE / 'letter-a4.css').read_text(encoding='utf-8')
    js = (HERE / 'letter-a4.js').read_text(encoding='utf-8')
    if '</style>' in css or '</script>' in js:
        raise ValueError('letter presentation assets would end their own inline tag')
    return (f'<style id="{STYLE_ID}">\n{css}\n</style>\n'
            f'<script id="{SCRIPT_ID}">\n{js}\n</script>\n')


def paginate_letter(html: str) -> str:
    """Return `html` with the A4 presentation inlined; a document without a head is left alone."""
    if '</head>' not in html or STYLE_ID in html:
        return html
    return html.replace('</head>', _inline() + '</head>', 1)
