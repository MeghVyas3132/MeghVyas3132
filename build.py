"""Draws the profile README as newspaper panels that match megh.tech.

Each panel is an SVG with its fonts subset and embedded, so it looks the same
everywhere and loads nothing from outside. Two panels are live: the merged
pull requests (GitHub search) and the latest posts (megh.tech RSS). A GitHub
Action runs this script every day and commits only when something changed.

Run: pip install fonttools brotli && python build.py   (add "live" for the two live panels only)
"""
import base64, html, io, json, os, re, subprocess, urllib.request
from datetime import datetime
from email.utils import parsedate_to_datetime
from fontTools.ttLib import TTFont
from fontTools import subset

ROOT = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(ROOT, "assets")
USER = "MeghVyas3132"

PAPER, INK, SOFT, ACCENT, TINT = "#ece2cd", "#1d1c1a", "#5a5146", "#a8391f", "#d8c9a6"
GOLD = {"o": INK, "g": "#dfa83a", "l": "#f2cf78", "d": "#bd8527"}
CLOUD = [
    "........ooo........",
    ".......olllo.......",
    "......ollgglo......",
    "...ooollgggglooo...",
    "..ollogggggggollo..",
    ".ollgggggggggglglo.",
    "ollgggggggggggggglo",
    "ogdggdggdggdggdggdo",
    ".odddddddddddddddo.",
    "..ooooooooooooooo..",
]

# Upstream projects whose merged pull requests are shown, and their plain names.
PROJECTS = {
    "grafana/alloy": "Grafana Alloy", "grafana/tempo": "Grafana Tempo", "grafana/loki": "Grafana Loki",
    "grafana/grafana-operator": "Grafana Operator", "grafana/grafana": "Grafana",
    "open-policy-agent/opa": "Open Policy Agent", "jaegertracing/jaeger": "Jaeger",
    "prometheus/prometheus": "Prometheus",
}
ORGS = {"grafana", "open-telemetry", "open-policy-agent", "jaegertracing", "prometheus"}
# Plain-English headlines, the same ones megh.tech uses. Unknown PRs fall back to their title.
PLAIN = {
    "open-policy-agent/opa#9716": "Tidying code no longer breaks special characters",
    "open-policy-agent/opa#9752": "Tidying code no longer changes the maths",
    "grafana/alloy#7947": "Tidying code no longer edits your text",
    "grafana/tempo#8610": "Correct searches are no longer rejected",
    "open-telemetry/opentelemetry-collector-contrib#53969": "Data no longer goes missing without a warning",
    "open-telemetry/opentelemetry-collector-contrib#54021": "Test data is sent on time, not minutes late",
    "grafana/grafana-operator#3103": "A huge compressed file can no longer use up its memory",
}

FONTS = {
    "display": "display-800.ttf", "head": "display-600.ttf",
    "text": "text-420.ttf", "bold": "text-600.ttf", "italic": "text-italic.ttf",
}
_font_cache = {}


def font(key):
    if key not in _font_cache:
        _font_cache[key] = TTFont(os.path.join(ROOT, "fonts", FONTS[key]))
    return _font_cache[key]


def width(text, key, size):
    f = font(key)
    cmap, hmtx, upm = f.getBestCmap(), f["hmtx"], f["head"].unitsPerEm
    return sum(hmtx[cmap.get(ord(c), cmap[32])][0] for c in text) * size / upm


def fit(text, key, size, maxw):
    """The largest size up to `size` at which `text` fits in `maxw`."""
    return round(min(size, size * maxw / width(text, key, size)), 1)


def wrap(text, key, size, maxw):
    lines, line = [], ""
    for word in text.split():
        trial = (line + " " + word).strip()
        if line and width(trial, key, size) > maxw:
            lines.append(line)
            line = word
        else:
            line = trial
    return lines + [line] if line else lines


class Panel:
    """One SVG. Records which characters each font needs, then embeds just those."""

    def __init__(self, w, h, label):
        self.w, self.h, self.label, self.body, self.used = w, h, label, [], {}

    def add(self, s):
        self.body.append(s)

    def text(self, x, y, s, key, size, fill=INK, anchor="start", spacing=0):
        self.used.setdefault(key, set()).update(s)
        ls = f' letter-spacing="{spacing}"' if spacing else ""
        self.add(f'<text x="{x:.1f}" y="{y:.1f}" class="{key}" font-size="{size}" fill="{fill}" text-anchor="{anchor}"{ls}>{html.escape(s)}</text>')

    def para(self, x, y, s, key, size, maxw, lead, fill=INK):
        lines = wrap(s, key, size, maxw)
        for i, line in enumerate(lines):
            self.text(x, y + i * lead, line, key, size, fill)
        return y + len(lines) * lead

    def rule(self, x1, y, x2, w=1, fill=INK):
        self.add(f'<rect x="{x1}" y="{y}" width="{x2 - x1}" height="{w}" fill="{fill}"/>')

    def double(self, x1, y, x2):
        self.rule(x1, y, x2, 2.5)
        self.rule(x1, y + 5, x2, 0.8)

    def dots(self, x1, y, x2):
        self.add(f'<line x1="{x1:.1f}" y1="{y}" x2="{x2:.1f}" y2="{y}" stroke="{SOFT}" stroke-width="1.2" stroke-dasharray="1 4" stroke-linecap="round" opacity=".7"/>')

    def cloud(self, x, y, px):
        for r, row in enumerate(CLOUD):
            for c, k in enumerate(row):
                if k != ".":
                    self.add(f'<rect x="{x + c * px:.1f}" y="{y + r * px:.1f}" width="{px + .3:.1f}" height="{px + .3:.1f}" fill="{GOLD[k]}"/>')

    def section(self, y, title, note=""):
        self.text(40, y, title.upper(), "head", 15, spacing=2.4)
        if note:
            self.text(self.w - 40, y, note, "italic", 15, SOFT, "end")
        self.rule(40, y + 10, self.w - 40, 1.2)

    def save(self, name):
        faces = []
        for key, chars in sorted(self.used.items()):
            opts = subset.Options()
            opts.flavor, opts.layout_features, opts.name_IDs = "woff2", ["kern", "liga"], []
            sub = subset.Subsetter(opts)
            sub.populate(text="".join(chars) + " ")
            f = TTFont(os.path.join(ROOT, "fonts", FONTS[key]))
            sub.subset(f)
            buf = io.BytesIO()
            f.flavor = "woff2"
            f.save(buf)
            b64 = base64.b64encode(buf.getvalue()).decode()
            faces.append(f"@font-face{{font-family:{key};src:url(data:font/woff2;base64,{b64}) format('woff2')}}.{key}{{font-family:{key}}}")
        svg = (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {self.w} {self.h}" width="{self.w}" height="{self.h}" role="img" aria-label="{html.escape(self.label)}">'
            f"<title>{html.escape(self.label)}</title>"
            f"<style>{''.join(faces)}</style>"
            '<filter id="grain"><feTurbulence type="fractalNoise" baseFrequency=".85" numOctaves="2" seed="7"/>'
            '<feColorMatrix values="0 0 0 0 .35  0 0 0 0 .28  0 0 0 0 .18  0 0 0 .55 0"/></filter>'
            f'<rect width="100%" height="100%" fill="{PAPER}"/>'
            '<rect width="100%" height="100%" filter="url(#grain)" opacity=".22"/>'
            + "".join(self.body) + "</svg>"
        )
        with open(os.path.join(OUT, name), "w") as fh:
            fh.write(svg)
        print(f"{name}: {len(svg) // 1024} KB")


W = 880


def masthead():
    p = Panel(W, 330, "Megh Vyas. Cloud and Platform Engineer, Bengaluru. Megh means cloud.")
    p.text(40, 42, "BENGALURU, INDIA", "head", 14, spacing=2)
    p.text(W / 2, 42, "Megh (n.) cloud. Also an engineer.", "italic", 17, SOFT, "middle")
    p.text(W - 40, 42, "MEGH.TECH", "head", 14, anchor="end", spacing=2)
    p.double(40, 56, W - 40)
    name, cw = "MEGH VYAS", 19 * 7.2
    size = fit(name, "display", 150, W - 80 - cw - 28)
    nw = width(name, "display", size)
    x0 = (W - (cw + 28 + nw)) / 2
    p.cloud(x0, 196 - 0.36 * size - 36, 7.2)
    p.text(x0 + cw + 28, 196, name, "display", size)
    p.double(40, 222, W - 40)
    p.text(W / 2, 266, "CLOUD & PLATFORM ENGINEER", "head", 30, anchor="middle", spacing=3)
    line = "I keep software running on servers, and I fix bugs in the open-source tools teams use to watch it."
    p.text(W / 2, 300, line, "text", 18.5, SOFT, "middle")
    p.save("masthead.svg")


def lead():
    p = Panel(W, 360, "The lead story: Zyphron, your own private cloud on a server you already have. Built in Go with Docker, Caddy and Postgres.")
    p.section(40, "The lead story", "open source, in Go")
    p.text(40, 118, "ZYPHRON", "display", 74)
    y = p.para(40, 152, "Your own private cloud, on a server you already have.", "italic", 22, 420, 28, SOFT)
    y = p.para(40, y + 12, "You push code to GitHub. Zyphron tests it, puts it online and keeps it running. "
               "A new version reaches a few visitors first. If it is worse, "
               "the old one is back in seconds.",
               "text", 17, 420, 24)
    p.text(40, y + 22, "GO  ·  DOCKER  ·  CADDY  ·  POSTGRES", "head", 13.5, SOFT, spacing=2)
    # The plate: a release growing 5 → 25 → 50 → 100 percent, in ink with one colour.
    green, bx, base = "#5f8a6a", 520, 268
    p.add(f'<rect x="{bx - 16}" y="70" width="{W - 40 - bx + 16}" height="250" fill="{TINT}" opacity=".55"/>')
    for i, pct in enumerate([5, 25, 50, 100]):
        x, h = bx + 12 + i * 78, 1.6 * pct
        p.add(f'<rect x="{x}" y="{base - 160}" width="48" height="160" fill="none" stroke="{INK}" stroke-width="1.2"/>')
        p.add(f'<rect x="{x}" y="{base - h}" width="48" height="{h}" fill="{green}"/>')
        p.text(x + 24, base + 24, f"{pct}%", "bold", 16, anchor="middle")
        if i < 3:
            p.add(f'<path d="M{x + 54} {base - 80}h16m-6 -5l6 5-6 5" fill="none" stroke="{INK}" stroke-width="1.4"/>')
    p.text(bx + 12, 92, "A new version, one step at a time", "italic", 16, SOFT)
    p.save("lead.svg")


def card(slug, tag, name, color, body, stack, motif):
    w = 286
    p = Panel(w, 300, f"{name}: {body}")
    p.rule(20, 22, w - 20, 2.5)
    p.text(20, 50, tag, "italic", 17, ACCENT)
    p.text(20, 98, name.upper(), "display", fit(name.upper(), "display", 44, w - 40))
    y = p.para(20, 132, body, "text", 17, w - 40, 23)
    motif(p, color, 20, 210, w - 40)
    p.text(20, 284, stack, "head", fit(stack, "head", 12, w - 40 - 1.6 * len(stack)), SOFT, spacing=1.6)
    p.save(f"card_{slug}.svg")


def m_seismo(p, c, x, y, w):  # HealthTrack: a heartbeat line with one spike
    pts, n = [], 40
    for i in range(n + 1):
        dy = {18: -30, 19: 24, 20: -12}.get(i, (-3 if i % 2 else 3))
        pts.append(f"{x + i * w / n:.1f},{y + 20 + dy:.1f}")
    p.add(f'<polyline points="{" ".join(pts)}" fill="none" stroke="{c}" stroke-width="2.2" stroke-linejoin="round"/>')
    p.rule(x, y + 48, x + w, 1, INK)


def m_floor(p, c, x, y, w):  # Floor.eth: risk bars from safe to risky
    for i, h in enumerate([14, 22, 30, 40, 52]):
        p.add(f'<rect x="{x + i * (w / 5)}" y="{y + 50 - h}" width="{w / 5 - 8:.1f}" height="{h}" fill="{c if i == 4 else "none"}" stroke="{INK}" stroke-width="1.2"/>')


def m_trikal(p, c, x, y, w):  # Trikal.eth: two agents and a price range
    p.add(f'<rect x="{x + w * .28}" y="{y}" width="{w * .44}" height="50" fill="{c}" opacity=".85"/>')
    p.rule(x, y + 25, x + w, 1.2)
    for cx in (x + 14, x + w - 14):
        p.add(f'<circle cx="{cx}" cy="{y + 25}" r="11" fill="{PAPER}" stroke="{INK}" stroke-width="1.6"/>')


def cards():
    card("healthtrack", "SRE", "HealthTrack", "#4f7596",
         "Watches your website and tells you when it is slow or down.", "PYTHON · PROMETHEUS · GRAFANA · KAFKA", m_seismo)
    card("floor", "Web3", "Floor.eth", "#a5506a",
         "Safety ratings for crypto assets, so lenders know the risk before a hack.", "SOLIDITY · CHAINLINK · AAVE", m_floor)
    card("trikal", "Agents", "Trikal.eth", "#2f7f7a",
         "Two AI agents compete with a simple rule to manage a crypto pool.", "HEDERA · SOLIDITY · ENS", m_trikal)


def gh_search(q):
    token = os.environ.get("GITHUB_TOKEN") or subprocess.run(["gh", "auth", "token"], capture_output=True, text=True).stdout.strip()
    url = "https://api.github.com/search/issues?per_page=100&q=" + urllib.parse.quote(q)
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"})
    return json.load(urllib.request.urlopen(req))["items"]


def merged():
    rows = []
    for it in gh_search(f"is:pr is:merged author:{USER}"):
        repo = it["repository_url"].split("/repos/")[1]
        if repo.split("/")[0] not in ORGS:
            continue
        key = f"{repo}#{it['number']}"
        name = PROJECTS.get(repo, "OpenTelemetry" if repo.startswith("open-telemetry/") else repo)
        when = datetime.fromisoformat(it["pull_request"]["merged_at"].replace("Z", "+00:00"))
        rows.append((when, name, PLAIN.get(key, re.sub(r"^[\w/\-\[\]() ]+:\s*", "", it["title"]).capitalize()), it["number"]))
    rows.sort(reverse=True)
    review = sum(1 for it in gh_search(f"is:pr is:open author:{USER}") if it["repository_url"].split("/repos/")[1].split("/")[0] in ORGS)
    shown = rows[:8]
    h = 200 + 46 * len(shown)
    p = Panel(W, h, f"{len(rows)} fixes merged into open-source projects: " + "; ".join(f"{n}: {t}" for _, n, t, _ in shown))
    p.section(40, "Merged upstream", "updated every day")
    p.text(40, 128, str(len(rows)), "display", 88)
    nx = 40 + width(str(len(rows)), "display", 88) + 22
    p.text(nx, 94, "fixes now part of the tools", "text", 22)
    names = sorted({n.split(" ")[0] if n.startswith("Grafana") else n for _, n, _, _ in rows})
    p.text(nx, 124, "used by " + ", ".join(names[:-1]) + " and " + names[-1] + " teams", "italic", 22, SOFT)
    y = 176
    for when, name, title, num in shown:
        p.text(40, y, name, "bold", 17)
        tx = 40 + 190
        p.text(tx, y, title, "text", 17)
        date = when.strftime("%-d %b %Y")
        dx = W - 40 - width(date, "italic", 16)
        p.dots(tx + width(title, "text", 17) + 10, y - 4, dx - 10)
        p.text(W - 40, y, date, "italic", 16, SOFT, "end")
        p.rule(40, y + 18, W - 40, 0.6, TINT)
        y += 46
    if review:
        p.text(40, y + 6, f"{review} more in review.", "italic", 17, ACCENT)
    p.save("merged.svg")


def writing():
    xml = urllib.request.urlopen("https://megh.tech/rss.xml").read().decode()
    items = re.findall(r"<item>.*?<title>(.*?)</title>.*?<pubDate>(.*?)</pubDate><description>(.*?)</description></item>", xml, re.S)
    items = [(html.unescape(t), parsedate_to_datetime(d), html.unescape(s)) for t, d, s in items][:4]
    p = Panel(W, 90 + 86 * len(items), "Writing, short stories about bugs fixed in open-source tools: " + "; ".join(t for t, _, _ in items))
    p.section(40, "From the writing desk", "megh.tech/writing")
    y = 92
    for title, when, desc in items:
        p.text(40, y, title, "head", 26)
        p.text(W - 40, y, when.strftime("%-d %b"), "italic", 16, SOFT, "end")
        p.text(40, y + 28, desc if width(desc, "text", 16.5) < W - 80 else wrap(desc, "text", 16.5, W - 110)[0] + " …", "text", 16.5, SOFT)
        p.rule(40, y + 48, W - 40, 0.6, TINT)
        y += 86
    p.save("writing.svg")


def buttons():
    """Link buttons under the page: paper chips with an ink border, one per link."""
    for slug, label in [("site", "MEGH.TECH"), ("linkedin", "LINKEDIN"), ("x", "X"),
                        ("instagram", "INSTAGRAM"), ("email", "EMAIL")]:
        tw = width(label, "head", 15) + 1.8 * len(label)
        w, h = int(tw + 56), 44
        p = Panel(w, h, label.title() if slug != "site" else "megh.tech")
        p.add(f'<rect x="1" y="1" width="{w - 2}" height="{h - 2}" fill="none" stroke="{INK}" stroke-width="1.6"/>')
        p.add(f'<rect x="14" y="19" width="6" height="6" fill="{ACCENT}"/>')
        p.text(32, 28.5, label, "head", 15, spacing=1.8)
        p.save(f"btn_{slug}.svg")


if __name__ == "__main__":
    import urllib.parse  # noqa: F401  (used by gh_search)
    os.makedirs(OUT, exist_ok=True)
    import sys
    if "live" not in sys.argv:  # the daily Action redraws only the live panels
        masthead(); lead(); cards(); buttons()
    merged(); writing()
