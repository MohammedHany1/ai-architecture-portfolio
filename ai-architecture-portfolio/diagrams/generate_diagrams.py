"""Generate the C1, C2 and C3 diagrams as editable .drawio, SVG and PNG from one spec.

Every component name lives in NAMES and every view uses only these keys, so names
match across C1, C2 and C3. A node may carry a per-view detail line (stages, tech).

Run: python generate_diagrams.py   (PNG needs Pillow: pip install pillow)
"""

import math
from pathlib import Path
from xml.sax.saxutils import escape

OUT = Path(__file__).parent

NAMES = {
    "shopper": "Shopper",
    "agent": "Support Agent",
    "storefront": "Badawy Storefront (Web/App)",
    "platform": "Badawy AI Platform",
    "oms": "Order & Customer System",
    "cms": "Policy CMS",
    "llm": "Azure OpenAI (hosted LLM)",
    "edge": "Front Door + WAF",
    "apim": "API Management",
    "orch": "AI Orchestrator",
    "reco": "Reco Service",
    "retr": "Retrieval Service",
    "mask": "PII Masker",
    "gw": "LLM Gateway",
    "tools": "Read-Only Tool Service",
    "guard": "Output Guard",
    "approval": "Approval Queue (HITL)",
    "redis": "Redis Cache",
    "search": "Azure AI Search",
    "pg": "PostgreSQL (chat history)",
    "blob": "Blob Storage (policy corpus)",
    "kv": "Key Vault",
    "mon": "Azure Monitor + Eval Store",
    "ingest": "Ingestion Job",
    "cand": "Candidate Builder",
}

COLORS = {
    "person": "#08427b",
    "system": "#1168bd",
    "ext": "#7a7a7a",
    "svc": "#1f77b4",
    "data": "#2a8f2a",
    "sec": "#c62828",
    "off": "#7b4fb0",
    "on": "#e07000",
}

# Grid helpers: columns 210 px apart, rows 120 px apart.
def cx(i, left=20, step=210):
    return left + i * step


def ry(i, top=50, step=120):
    return top + i * step


W, H = 170, 60

# node: (key, x, y, w, h, colour[, detail])
# edge: (src, dst, label)
DIAGRAMS = {
    "c1-context": {
        "title": "C1 System Context: Badawy Wear AI Platform (UAE)",
        "w": 980, "h": 520,
        "nodes": [
            ("shopper", 40, 60, 180, 70, "person", "Arabic / English"),
            ("agent", 40, 380, 180, 70, "person", "approves refunds"),
            ("storefront", 360, 60, 240, 70, "system", "existing e-commerce site"),
            ("platform", 360, 230, 240, 90, "system", "recommendations + policy & refund assistant"),
            ("oms", 740, 60, 210, 70, "ext", "system of record"),
            ("cms", 740, 240, 210, 70, "ext"),
            ("llm", 740, 400, 210, 70, "ext", "UAE North deployment"),
        ],
        "edges": [
            ("shopper", "storefront", "browses, asks questions"),
            ("storefront", "platform", "reco + chat API, click events"),
            ("platform", "oms", "read-only lookups"),
            ("cms", "platform", "policy updates"),
            ("platform", "llm", "masked prompts"),
            ("platform", "agent", "escalations, refund proposals"),
        ],
    },
    "c2-deployment": {
        "title": "C2 Service Deployment: Azure UAE North (Container Apps)",
        "w": 1470, "h": 740,
        "nodes": [
            ("storefront", cx(0), ry(0), W, H, "ext"),
            ("edge", cx(1), ry(0), W, H, "sec", "global edge"),
            ("apim", cx(2), ry(0), 380, H, "svc", "auth, rate limits, routing"),
            ("reco", cx(2), ry(1), W, H, "svc", "online re-rank"),
            ("mask", cx(4), ry(1), W, H, "sec", "Arabic + English PII"),
            ("guard", cx(5), ry(1), W, H, "sec", "grounding, policy, PII"),
            ("pg", cx(6), ry(1), W, H, "data"),
            ("redis", cx(2), ry(2), W, H, "data", "candidates, sessions"),
            ("orch", cx(3), ry(2), 800, H, "svc", "history + compaction, prompt assembly, fallbacks"),
            ("cand", cx(2), ry(3), W, H, "off", "Container Apps Job, hourly"),
            ("retr", cx(3), ry(3), W, H, "svc", "hybrid + rerank"),
            ("gw", cx(4), ry(3), W, H, "svc", "pinning, fallback, cost"),
            ("tools", cx(5), ry(3), W, H, "svc", "RBAC scoped"),
            ("approval", cx(6), ry(3), W, H, "svc"),
            ("cms", cx(1), ry(4), W, H, "ext"),
            ("ingest", cx(2), ry(4), W, H, "off", "Container Apps Job, on change"),
            ("search", cx(3), ry(4), W, H, "data", "hybrid index"),
            ("llm", cx(4), ry(4), W, H, "ext", "chat + embedding"),
            ("oms", cx(5), ry(4), W, H, "ext"),
            ("agent", cx(6), ry(4), W, H, "person"),
            ("blob", cx(2), ry(5), W, H, "data"),
            ("kv", cx(4), ry(5), W, H, "sec", "used by all services"),
            ("mon", cx(5), ry(5), 380, H, "data", "traces, metrics, feedback from all services"),
        ],
        "edges": [
            ("storefront", "edge", "HTTPS"),
            ("edge", "apim", ""),
            ("apim", "reco", "reco"),
            ("apim", "orch", "chat"),
            ("reco", "redis", ""),
            ("cand", "redis", "top-N"),
            ("orch", "mask", ""),
            ("orch", "guard", ""),
            ("orch", "pg", ""),
            ("orch", "retr", ""),
            ("orch", "gw", ""),
            ("orch", "tools", ""),
            ("orch", "approval", "proposals"),
            ("retr", "search", ""),
            ("gw", "llm", "pinned"),
            ("tools", "oms", "read-only"),
            ("approval", "agent", "review"),
            ("cms", "ingest", ""),
            ("ingest", "search", "index"),
            ("ingest", "blob", "snapshot"),
        ],
    },
    "c3-dual-path": {
        "title": "C3 Dual-Path: Offline Ingestion vs Online Inference",
        "w": 1440, "h": 780,
        "bands": [
            (20, 40, 1400, 250, "OFFLINE (event-driven / scheduled)", "off"),
            (20, 310, 1400, 450, "ONLINE (per request)", "on"),
        ],
        "nodes": [
            ("cms", 40, 80, 160, H, "ext"),
            ("ingest", cx(1, 120, 220), 80, 180, H, "off", "parse, clean, chunk, metadata, embed"),
            ("search", cx(3, 120, 220), 80, 180, H, "data", "versioned hybrid index"),
            ("cand", 40, 190, 160, H, "off", "hourly: order + click events"),
            ("redis", cx(1, 120, 220), 190, 180, H, "data"),
            ("blob", cx(2, 120, 220), 190, 180, H, "data", "versioned snapshots"),
            ("shopper", 40, 340, 160, 380, "person"),
            ("reco", cx(1, 120, 220), 340, 180, H, "on", "re-rank by session + stock"),
            ("mon", cx(5, 120, 220), 340, 180, H, "data"),
            ("mask", cx(1, 120, 220), 450, 180, H, "sec"),
            ("retr", cx(3, 120, 220), 450, 180, H, "on", "BM25 + vector, rerank 20→5"),
            ("tools", cx(4, 120, 220), 450, 180, H, "on"),
            ("gw", cx(5, 120, 220), 450, 180, H, "on", "pinned model, fallback"),
            ("orch", cx(1, 120, 220), 560, 1060, H, "on", "load history (PostgreSQL), compact, rewrite query, assemble prompt"),
            ("guard", cx(1, 120, 220), 670, 180, H, "sec"),
            ("pg", cx(2, 120, 220), 670, 180, H, "data"),
        ],
        "edges": [
            ("cms", "ingest", "policy change"),
            ("ingest", "search", "chunks + vectors"),
            ("ingest", "blob", ""),
            ("cand", "redis", "top-N"),
            ("redis", "reco", "candidates"),
            ("shopper", "reco", "page view"),
            ("shopper", "mask", "1 question"),
            ("mask", "orch", "2 masked"),
            ("orch", "pg", "3 history"),
            ("orch", "retr", "4 query"),
            ("search", "retr", "hybrid search"),
            ("orch", "tools", "5 order status"),
            ("orch", "gw", "6 prompt"),
            ("gw", "mon", "traces, cost"),
            ("orch", "guard", "7 draft"),
            ("guard", "shopper", "8 answer + sources"),
        ],
    },
}


def _box(node):
    return node[1], node[2], node[3], node[4]


def edge_points(a, b):
    """Orthogonal line when boxes overlap on one axis, else centre-to-centre clipped to borders."""
    ax, ay, aw, ah = _box(a)
    bx, by, bw, bh = _box(b)
    lo, hi = max(ax, bx), min(ax + aw, bx + bw)
    if hi - lo > 20:
        x = (lo + hi) / 2
        if ay < by:
            return (x, ay + ah), (x, by)
        return (x, ay), (x, by + bh)
    lo, hi = max(ay, by), min(ay + ah, by + bh)
    if hi - lo > 20:
        y = (lo + hi) / 2
        if ax < bx:
            return (ax + aw, y), (bx, y)
        return (ax, y), (bx + bw, y)
    pts = []
    for (x, y, w, h), (ox, oy) in (
        ((ax, ay, aw, ah), (bx + bw / 2, by + bh / 2)),
        ((bx, by, bw, bh), (ax + aw / 2, ay + ah / 2)),
    ):
        c1, c2 = x + w / 2, y + h / 2
        dx, dy = ox - c1, oy - c2
        sx = (w / 2) / abs(dx) if dx else math.inf
        sy = (h / 2) / abs(dy) if dy else math.inf
        s = min(sx, sy)
        pts.append((c1 + dx * s, c2 + dy * s))
    return pts[0], pts[1]


def _wrap(text, width, char_px=7):
    lines, cur = [], ""
    for word in text.split():
        if cur and len(cur) + len(word) + 1 > width / char_px:
            lines.append(cur)
            cur = word
        else:
            cur = f"{cur} {word}".strip()
    lines.append(cur)
    return lines


def _node_lines(node):
    """Return [(text, size, italic)] for a node's name and optional detail."""
    w = node[3]
    out = [(ln, 12, False) for ln in _wrap(NAMES[node[0]], w)]
    if len(node) > 6:
        out += [(ln, 10, True) for ln in _wrap(node[6], w, 5.5)]
    return out


def _line_layout(node):
    x, y, w, h = _box(node)
    lines = _node_lines(node)
    heights = [s + 3 for _, s, _ in lines]
    top = y + h / 2 - sum(heights) / 2
    for (text, size, italic), lh in zip(lines, heights):
        yield x + w / 2, top + lh / 2, text, size, italic
        top += lh


def _labels(spec):
    nodes = {n[0]: n for n in spec["nodes"]}
    for s, d, label in spec["edges"]:
        p1, p2 = edge_points(nodes[s], nodes[d])
        yield p1, p2, label


def label_pos(p1, p2):
    """Midpoint, lifted above horizontal lines so the label never hides the arrow."""
    (x1, y1), (x2, y2) = p1, p2
    lift = 9 if abs(y1 - y2) < 1 else 0
    return (x1 + x2) / 2, (y1 + y2) / 2 - lift


def to_svg(spec):
    w, h = spec["w"], spec["h"]
    o = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" font-family="Arial, sans-serif">',
        '<defs><marker id="a" markerWidth="10" markerHeight="8" refX="9" refY="4" orient="auto"><path d="M0,0 L10,4 L0,8 z" fill="#444"/></marker></defs>',
        f'<rect width="{w}" height="{h}" fill="white"/>',
        f'<text x="{w / 2}" y="26" text-anchor="middle" font-size="16" font-weight="bold">{escape(spec["title"])}</text>',
    ]
    for bx, by, bw, bh, label, col in spec.get("bands", []):
        o.append(f'<rect x="{bx}" y="{by}" width="{bw}" height="{bh}" fill="none" stroke="{COLORS[col]}" stroke-dasharray="6 4" stroke-width="2" rx="8"/>')
        o.append(f'<text x="{bx + 10}" y="{by + 18}" font-size="12" font-weight="bold" fill="{COLORS[col]}">{escape(label)}</text>')
    labels = []
    for (x1, y1), (x2, y2), label in _labels(spec):
        o.append(f'<line x1="{x1:.0f}" y1="{y1:.0f}" x2="{x2:.0f}" y2="{y2:.0f}" stroke="#444" stroke-width="1.5" marker-end="url(#a)"/>')
        if label:
            lx, ly = label_pos((x1, y1), (x2, y2))
            labels.append(f'<text x="{lx:.0f}" y="{ly + 4:.0f}" text-anchor="middle" font-size="10" fill="#222" stroke="white" stroke-width="3" paint-order="stroke">{escape(label)}</text>')
    for node in spec["nodes"]:
        x, y, nw, nh = _box(node)
        o.append(f'<rect x="{x}" y="{y}" width="{nw}" height="{nh}" rx="6" fill="{COLORS[node[5]]}" stroke="#222"/>')
        for tx, ty, text, size, italic in _line_layout(node):
            style = ' font-style="italic"' if italic else ""
            o.append(f'<text x="{tx}" y="{ty + size / 3:.0f}" text-anchor="middle" font-size="{size}"{style} fill="white">{escape(text)}</text>')
    o += labels
    o.append("</svg>")
    return "\n".join(o)


def to_drawio(spec, name):
    cells = ['<mxCell id="0"/>', '<mxCell id="1" parent="0"/>']
    ids = {}
    for i, (bx, by, bw, bh, label, col) in enumerate(spec.get("bands", [])):
        cells.append(
            f'<mxCell id="band{i}" value="{escape(label)}" style="rounded=1;dashed=1;fillColor=none;strokeColor={COLORS[col]};strokeWidth=2;verticalAlign=top;align=left;spacingLeft=8;fontStyle=1;fontColor={COLORS[col]};" vertex="1" parent="1">'
            f'<mxGeometry x="{bx}" y="{by}" width="{bw}" height="{bh}" as="geometry"/></mxCell>'
        )
    for node in spec["nodes"]:
        key, x, y, w, h, col = node[:6]
        ids[key] = key
        value = f"<b>{escape(NAMES[key])}</b>"
        if len(node) > 6:
            value += f"<br><i><font style='font-size:10px'>{escape(node[6])}</font></i>"
        cells.append(
            f'<mxCell id="{key}" value="{escape(value, {chr(34): "&quot;"})}" style="rounded=1;whiteSpace=wrap;html=1;fillColor={COLORS[col]};fontColor=#ffffff;strokeColor=#222222;" vertex="1" parent="1">'
            f'<mxGeometry x="{x}" y="{y}" width="{w}" height="{h}" as="geometry"/></mxCell>'
        )
    for i, (s, d, label) in enumerate(spec["edges"]):
        cells.append(
            f'<mxCell id="e{i}" value="{escape(label)}" style="edgeStyle=orthogonalEdgeStyle;endArrow=block;html=1;fontSize=10;" edge="1" parent="1" source="{ids[s]}" target="{ids[d]}">'
            '<mxGeometry relative="1" as="geometry"/></mxCell>'
        )
    body = "\n".join(cells)
    return (
        f'<mxfile><diagram name="{escape(spec["title"])}" id="{name}">'
        f'<mxGraphModel grid="1" gridSize="10" page="1" pageWidth="{spec["w"]}" pageHeight="{spec["h"]}">'
        f"<root>\n{body}\n</root></mxGraphModel></diagram></mxfile>"
    )


def _arrow(d, x1, y1, x2, y2, size):
    ang = math.atan2(y2 - y1, x2 - x1)
    pts = [(x2, y2)] + [(x2 + size * math.cos(ang + da), y2 + size * math.sin(ang + da)) for da in (2.7, -2.7)]
    d.polygon(pts, fill="#444444")


def to_png(spec, path, s=2):
    from PIL import Image, ImageDraw, ImageFont

    def font(size, bold=False, italic=False):
        name = "arialbd.ttf" if bold else ("ariali.ttf" if italic else "arial.ttf")
        try:
            return ImageFont.truetype(name, size * s)
        except OSError:
            return ImageFont.load_default()

    img = Image.new("RGB", (spec["w"] * s, spec["h"] * s), "white")
    d = ImageDraw.Draw(img)
    d.text((spec["w"] * s / 2, 22 * s), spec["title"], fill="black", font=font(16, True), anchor="mm")
    for bx, by, bw, bh, label, col in spec.get("bands", []):
        d.rounded_rectangle([bx * s, by * s, (bx + bw) * s, (by + bh) * s], radius=8 * s, outline=COLORS[col], width=2 * s)
        d.text(((bx + 10) * s, (by + 6) * s), label, fill=COLORS[col], font=font(12, True))
    labels = []
    for (x1, y1), (x2, y2), label in _labels(spec):
        d.line([x1 * s, y1 * s, x2 * s, y2 * s], fill="#444444", width=s + 1)
        _arrow(d, x1 * s, y1 * s, x2 * s, y2 * s, 9 * s)
        if label:
            lx, ly = label_pos((x1, y1), (x2, y2))
            labels.append((lx * s, ly * s, label))
    for node in spec["nodes"]:
        x, y, nw, nh = _box(node)
        d.rounded_rectangle([x * s, y * s, (x + nw) * s, (y + nh) * s], radius=6 * s, fill=COLORS[node[5]], outline="#222222")
        for tx, ty, text, size, italic in _line_layout(node):
            d.text((tx * s, ty * s), text, fill="white", font=font(size, italic=italic), anchor="mm")
    for lx, ly, label in labels:
        d.text((lx, ly), label, fill="#222222", font=font(10), anchor="mm", stroke_width=3 * s, stroke_fill="white")
    img.save(path)


def check_names():
    used = {n[0] for spec in DIAGRAMS.values() for n in spec["nodes"]}
    unused = set(NAMES) - used
    if unused:
        raise SystemExit(f"Names defined but unused: {sorted(unused)}")


if __name__ == "__main__":
    check_names()
    for name, spec in DIAGRAMS.items():
        (OUT / f"{name}.svg").write_text(to_svg(spec), encoding="utf-8")
        (OUT / f"{name}.drawio").write_text(to_drawio(spec, name), encoding="utf-8")
        try:
            to_png(spec, OUT / f"{name}.png")
        except ImportError:
            print("Pillow not installed; skipped PNG for", name)
        print("wrote", name)
