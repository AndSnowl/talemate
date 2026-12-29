"""Find text squeezed into a column too narrow to read.

A layout that never stacks on a phone (fixed grid columns, say) can leave a
label a few pixels wide, so it breaks after every letter and runs down the
screen. That doesn't overflow sideways, so the overflow sweep misses it.
"""

# An element with its own text is squeezed when a word in it is split across
# lines (its longest word, between spaces and hyphens, is wider than the
# element, which wraps), or when it is narrower than about three characters
# yet at least three lines tall.
SQUEEZED_JS = """
(root) => {
  const scope = root ? document.querySelector(root) : document.body;
  if (!scope) return [];
  const found = [];
  const ctx = document.createElement('canvas').getContext('2d');
  for (const el of scope.querySelectorAll('*')) {
    const own = [...el.childNodes]
      .filter((n) => n.nodeType === Node.TEXT_NODE)
      .map((n) => n.textContent)
      .join('')
      .trim();
    if (own.length < 4) continue;
    const r = el.getBoundingClientRect();
    if (!r.width || !r.height) continue;
    const cs = getComputedStyle(el);
    if (cs.visibility === 'hidden' || cs.display === 'none') continue;
    const fs = parseFloat(cs.fontSize) || 16;
    const lh = parseFloat(cs.lineHeight) || fs * 1.2;
    ctx.font = cs.font;
    const longest = own.split(/[\s\-_/.]+/).reduce((a, w) => (w.length > a.length ? w : a), '');
    const wordSplit = longest.length >= 4 && r.height >= lh * 1.5 &&
      ctx.measureText(longest).width > r.width + 1;
    if (wordSplit || (r.width < fs * 3 && r.height >= lh * 3)) {
      found.push({
        text: own.slice(0, 40),
        width: Math.round(r.width),
        height: Math.round(r.height),
      });
    }
  }
  return found;
}
"""


def squeezed(page, root=None):
    """Squeezed text in the page, or inside the first element matching
    ``root``."""
    return page.evaluate(SQUEEZED_JS, root)
