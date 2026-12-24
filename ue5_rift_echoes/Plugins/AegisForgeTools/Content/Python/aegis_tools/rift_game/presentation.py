"""HUD layout and animation timing shared by the local presentation layer."""
from __future__ import annotations

import math
import unicodedata

ELEMENTS = ("METAL", "WATER", "WOOD", "FIRE", "EARTH")
NAMES = dict(zip(ELEMENTS, "金水木火土"))
COLORS = {
    "METAL": (0.92, 0.82, 0.56), "WATER": (0.28, 0.78, 0.94),
    "WOOD": (0.30, 0.78, 0.48), "FIRE": (0.94, 0.32, 0.19),
    "EARTH": (0.76, 0.52, 0.26),
}


def fit_lines(text: str, width: float, scale: float, glyph_width: float = 18.0,
              max_lines: int = 3) -> list[str]:
    """Wrap canvas text without splitting short numeric/Chinese phrases or stranding leading punctuation."""
    import re
    limit = max(1.0, width / max(0.1, scale * glyph_width))
    # Attach CJK/ASCII line-start forbidden punctuation (kinsoku) to the preceding token so ':' / '：' NEVER starts a line
    tokens = re.findall(
        r"(?:【[^】\n]+】|[+−-]?\d+(?:\.\d+)?(?:伤|盾|能量|%|层)?|灼烧|护盾|[^\n])[：:，,。.！!？?；;、）)】\]]*|\n",
        text,
        re.DOTALL,
    )
    kinsoku_lead = "：:，,。.！!？?；;、）)】]"
    lines, line, used = [], "", 0.0
    for token in tokens:
        if token != "\n" and not line:
            token = token.lstrip(kinsoku_lead).lstrip()
            if not token:
                continue
        weight = sum(1.0 if unicodedata.east_asian_width(c) in "WF" else .58 for c in token)
        if token == "\n" or (line and used + weight > limit):
            lines.append(line.rstrip(" (（[【"))
            line, used = "", 0.0
            if len(lines) >= max_lines:
                last_ln = lines[-1][:-1].rstrip(" (（[【:：") + "…"
                return lines[:-1] + [last_ln]
            if token == "\n":
                continue
            token = token.lstrip(kinsoku_lead).lstrip()
            if not token:
                continue
            weight = sum(1.0 if unicodedata.east_asian_width(c) in "WF" else .58 for c in token)
        line += token
        used += weight
    if line:
        lines.append(line.rstrip(" (（[【"))
    return lines or [""]

def next_element(element: str) -> str | None:
    if element not in ELEMENTS:
        return None
    return ELEMENTS[(ELEMENTS.index(element) + 1) % len(ELEMENTS)]


def attack_pose(elapsed: float) -> tuple[str, float, float]:
    """Return 0.40s 4-beat combat pose: 70ms anticipation -> 90ms lunge -> 100ms impact -> 140ms ease-out-back recovery."""
    if elapsed < 0.07:
        p = max(0.0, elapsed / 0.07)
        return "anticipation", p, -0.10 * (p * p)
    if elapsed < 0.16:
        p = (elapsed - 0.07) / 0.09
        return "lunge", p, -0.10 + 1.10 * (1.0 - (1.0 - p) ** 3)
    if elapsed < 0.26:
        return "impact", (elapsed - 0.16) / 0.10, 1.0
    p = min(1.0, (elapsed - 0.26) / 0.14)
    # Ease-Out-Back elastic settle back to idle stance
    c1 = 1.70158
    c3 = c1 + 1.0
    eased = 1.0 + c3 * ((p - 1.0) ** 3) + c1 * ((p - 1.0) ** 2)
    return "recovery", p, max(-0.04, 1.0 - eased)


def tutorial_hint(step: int) -> str:
    return (
        "先看敌人的意图与弱点，选一张克制它的牌。",
        "留意罗盘亮起的下一行，按相生顺序出牌。",
        "敌人将要攻击，试着用护盾承伤，再结束回合。",
    )[min(2, max(0, step))]


def pulse(time: float) -> float:
    return 0.5 + 0.5 * math.sin(time * 5.0)

def float_label_layout(text: str, scale: float, px: float, py: float, width: float,
                       height: float, occupied: list[tuple[float, float, float, float]]):
    """Place floating labels in the combat band, reserving non-overlapping slots."""
    primary = text.startswith(("五行破防", "-"))
    draw_scale = min(1.8, scale * .52) if primary else min(1.35, scale * .48)
    units = sum(1.0 if unicodedata.east_asian_width(c) in "WF" else .58 for c in text)
    rw = min(width * .90, max(30.0, units * 18 * draw_scale * .84 + 6))
    rh = 32.0
    left = max(width * .05, min(width * .95 - rw, px - rw / 2))
    top, bottom = height * .30, height * .48 - rh
    if bottom < top:
        return None
    preferred = max(top, min(bottom, py))
    slots = [preferred]
    for i in range(1, 8):
        slots.extend((preferred - 34*i, preferred + 34*i))
    slots.extend(top + 34*i for i in range(8) if top + 34*i <= bottom)
    for y in slots:
        if y < top or y > bottom:
            continue
        if any(left < x+w+4 and x < left+rw+4 and y < yy+hh+2 and yy < y+rh+2
               for x, yy, w, hh in occupied):
            continue
        occupied.append((left, y, rw, rh))
        return left, y, draw_scale
    return None


def display_card_description(card: dict) -> str:
    """Use the actual card shield value when the Frost Jar copy is stale."""
    import re
    text = str(card.get("desc_zh", ""))
    if card.get("card_id") == "CARD_FrostJar":
        text = re.sub(r"获得\d+护盾", f"获得{int(card.get('shield', 0))}护盾", text)
    return text


def ui_scale(height: float) -> float:
    """Viewport-height responsive UI scale factor (1.0 at 1080p, 0.833 at 900p, 0.667 at 720p)."""
    return max(0.66, float(height) / 1080.0)


def layout_enemy_plaques(
    projected_xs: list[float],
    plaque_w: float,
    viewport_w: float,
    min_gap: float = 14.0,
    margin_ratio: float = 0.025,
) -> list[float]:
    """Place enemy tactical plaques above each enemy's projected world X with zero overlap and hard viewport clamp.

    Returns the list of left-edge X coordinates corresponding to `projected_xs`.
    """
    n = len(projected_xs)
    if n == 0:
        return []
    left_bound = float(viewport_w) * float(margin_ratio)
    right_bound = float(viewport_w) * (1.0 - float(margin_ratio)) - float(plaque_w)
    if right_bound < left_bound:
        mid = max(0.0, (float(viewport_w) - float(plaque_w)) * 0.5)
        return [mid] * n

    # Preserve horizontal order while tracking original indices
    indexed = sorted(enumerate(projected_xs), key=lambda kv: kv[1])
    xs = [max(left_bound, min(right_bound, float(px) - float(plaque_w) * 0.5)) for _, px in indexed]
    step = float(plaque_w) + float(min_gap)

    # Iterative bilateral separation + viewport boundary clamping
    for _ in range(12):
        moved = False
        for i in range(n - 1):
            overlap = (xs[i] + step) - xs[i + 1]
            if overlap > 0.01:
                half = overlap * 0.5
                xs[i] -= half
                xs[i + 1] += half
                moved = True
        for i in range(n):
            clamped = max(left_bound, min(right_bound, xs[i]))
            if abs(clamped - xs[i]) > 0.01:
                xs[i] = clamped
                moved = True
        if not moved:
            break

    # Final strict forward/backward sweep in case right clamp pushed back into left neighbor
    for i in range(1, n):
        if xs[i] < xs[i - 1] + step:
            xs[i] = xs[i - 1] + step
    if xs[-1] > right_bound:
        shift = xs[-1] - right_bound
        xs = [x - shift for x in xs]
    for i in range(n - 2, -1, -1):
        if xs[i] > xs[i + 1] - step:
            xs[i] = xs[i + 1] - step
    xs = [max(left_bound, min(right_bound, x)) for x in xs]

    out = [0.0] * n
    for (orig_idx, _), x_val in zip(indexed, xs):
        out[orig_idx] = round(x_val, 2)
    return out


def layout_hand_cards(
    n_cards: int,
    viewport_w: float,
    viewport_h: float,
    hover_idx: int | None = None,
    selected_idx: int | None = None,
    hover_lerps: list[float] | None = None,
    side_reserve_ratio: float = 0.25,
) -> list[dict[str, float]]:
    """Compute 16:9 zero-overlap commercial-indie hand geometry (1-6 cards 0-clip; 7+ smooth fan)."""
    if n_cards <= 0:
        return []
    w = float(viewport_w)
    h = float(viewport_h)
    s = ui_scale(h)

    base_ch = h * 0.315
    base_cw = base_ch * (2.0 / 3.0)
    # Side console clearance (left 240*s + 16*s, right 246*s + 16*s) with clean breathing room
    side_px = max(w * side_reserve_ratio * 0.5, 272.0 * s)
    avail_w = max(base_cw * 2.0, w - side_px * 2.0)

    if n_cards <= 5:
        gap = 12.0 * s
        total_w = n_cards * base_cw + max(0, n_cards - 1) * gap
        if total_w > avail_w:
            # Uniformly shrink slightly so 1-5 cards ALWAYS remain 100% zero-overlap!
            gap = 9.0 * s
            card_w = max(base_cw * 0.78, (avail_w - max(0, n_cards - 1) * gap) / n_cards)
            card_h = card_w * 1.5
            step_x = card_w + gap
        else:
            card_w, card_h = base_cw, base_ch
            step_x = card_w + gap
    elif n_cards == 6:
        # 6 cards: fill center band at ~28.5% height with ZERO overlap (min_gap >= 4px) & ZERO text clip!
        gap = 7.2 * s
        target_ch6 = h * 0.285
        target_cw6 = target_ch6 * (2.0 / 3.0)
        max_card_w = (avail_w - 5.0 * gap) / 6.0
        card_w = min(target_cw6, max(base_cw * 0.76, max_card_w))
        card_h = card_w * 1.5
        step_x = card_w + gap
    else:
        # 7+ cards: gentle fan overlap while keeping text legible and lifting hovered card cleanly
        card_w = base_cw * 0.84
        card_h = card_w * 1.5
        ideal_step = card_w * 0.86
        max_step = (avail_w - card_w) / max(1, n_cards - 1)
        step_x = max(card_w * 0.54, min(ideal_step, max_step))

    span_w = card_w + max(0, n_cards - 1) * step_x
    start_x = (w - span_w) * 0.5
    bottom_margin = 12.0 * s
    base_y = h - card_h - bottom_margin
    mid = (n_cards - 1) * 0.5

    result: list[dict[str, float]] = []
    for i in range(n_cards):
        is_sel = (selected_idx == i)
        is_hov = (hover_idx == i)
        if hover_lerps is not None and i < len(hover_lerps):
            lv = max(0.0, min(1.0, float(hover_lerps[i])))
        else:
            lv = 1.0 if (is_sel or is_hov) else 0.0
        zoom = 1.0 + lv * 0.18
        dw = card_w * zoom
        dh = card_h * zoom
        arc_drop = ((i - mid) ** 2) * (2.2 * s) * (1.0 - lv) if n_cards >= 7 else ((i - mid) ** 2) * (1.2 * s) * (1.0 - lv)
        arc_drop = min(arc_drop, 10.0 * s)
        lift = lv * (42.0 * s)
        cx = start_x + i * step_x + card_w * 0.5
        x = max(side_px - 8.0 * s, min(w - side_px + 8.0 * s - dw, cx - dw * 0.5))
        y = max(h * 0.40, min(h - dh - 6.0 * s, base_y + arc_drop - lift - (dh - card_h) * 0.55))
        fan_deg = ((i - mid) / max(1.0, mid)) * 3.5 * (1.0 - lv) if n_cards >= 7 else 0.0
        result.append({
            "x": round(x, 2),
            "y": round(y, 2),
            "w": round(dw, 2),
            "h": round(dh, 2),
            "scale": round(dw / 512.0, 5),
            "fan_deg": round(fan_deg, 2),
        })
    return result


def wrap_semantic_phrases(text: str, max_units: int, max_lines: int = 2) -> list[str]:
    """Wrap Chinese gameplay tags strictly by semantic phrases so terms like `木生火×1.65` are NEVER torn mid-word."""
    import re
    clean = str(text or "").replace("\r", "").replace("\n", " ").replace("【", "").replace("】", " ").strip()
    if not clean:
        return [""]
    max_units = max(10, int(max_units))

    def _u(seg: str) -> int:
        return sum(2 if ord(ch) > 127 else 1 for ch in seg)

    # First split on explicit clause separators while keeping indivisible Wu-Xing compounds intact
    raw_parts = [p.strip() for p in re.split(r"\s*[·•、|｜]\s*|\s+", clean) if p.strip()]
    # Protect key elemental reaction idioms inside each part
    compound_pat = re.compile(
        r"(?:木生火|火生土|土生金|金生水|水生木|金克木|木克土|土克水|水克火|火克金|火行|水行|木行|金行|土行|0费循环|多段连击|三连剑气|剑气斩|破防|灼烧|护盾|抽牌)(?:[×x]\d+(?:\.\d+)?)?|[+−-]?\d+(?:\.\d+)?(?:伤|盾|费|%|层)?"
    )
    tokens: list[str] = []
    for part in raw_parts:
        if _u(part) <= max_units:
            tokens.append(part)
        else:
            pos = 0
            for m in compound_pat.finditer(part):
                if m.start() > pos:
                    tokens.append(part[pos : m.start()])
                tokens.append(m.group(0))
                pos = m.end()
            if pos < len(part):
                tokens.append(part[pos:])
    tokens = [t.strip() for t in tokens if t.strip()]

    lines: list[str] = []
    cur = ""
    for tok in tokens:
        sep = " · " if cur else ""
        cand = cur + sep + tok
        if _u(cand) <= max_units:
            cur = cand
        else:
            if cur:
                lines.append(cur)
                if len(lines) >= max_lines:
                    return lines
                cur = tok
            else:
                # Single token longer than line width: keep intact without tearing if close, else clean ellipsis
                lines.append(tok)
                if len(lines) >= max_lines:
                    return lines
                cur = ""
    if cur and len(lines) < max_lines:
        lines.append(cur)
    return lines or [clean]


def short_relic_badge(name: str) -> str:
    """Extract a concise 2-4 Chinese char badge title with zero bracket characters (`【】[]()`)."""
    raw = str(name or "").strip()
    for ch in "【】[]()（）◆★":
        raw = raw.replace(ch, " ")
    raw = " ".join(raw.split()).strip()
    for sep in (":", "：", "·", " ", "-"):
        if sep in raw:
            head = raw.split(sep, 1)[0].strip()
            if len(head) >= 2:
                raw = head
                break
    if len(raw) <= 4:
        return raw or "秘宝"
    return raw[:4]


def layout_reward_cards(
    n_cards: int,
    viewport_w: float,
    viewport_h: float,
    hover_idx: int | None = None,
) -> list[dict[str, float]]:
    """Compute 16:9 centered post-combat reward card geometry (41% viewport height, >=36px gap, 1.08x hover zoom)."""
    if n_cards <= 0:
        return []
    w = float(viewport_w)
    h = float(viewport_h)
    s = ui_scale(h)

    base_ch = round(h * 0.41, 2)
    base_cw = round(base_ch * (2.0 / 3.0), 2)
    gap = max(36.0, round(46.0 * s, 2))
    avail_w = w * 0.86
    total_w = n_cards * base_cw + max(0, n_cards - 1) * gap
    if total_w > avail_w:
        base_cw = round((avail_w - max(0, n_cards - 1) * gap) / max(1, n_cards), 2)
        base_ch = round(base_cw * 1.5, 2)
        total_w = n_cards * base_cw + max(0, n_cards - 1) * gap

    start_x = (w - total_w) * 0.5
    base_y = max(round(h * 0.215, 2), round((h - base_ch) * 0.46, 2))

    out: list[dict[str, float]] = []
    for i in range(n_cards):
        is_hov = (hover_idx == i)
        zoom = 1.08 if is_hov else 1.0
        dw = round(base_cw * zoom, 2)
        dh = round(base_ch * zoom, 2)
        cx = start_x + i * (base_cw + gap) + base_cw * 0.5
        x = round(cx - dw * 0.5, 2)
        y = round(base_y - (18.0 * s if is_hov else 0.0) - (dh - base_ch) * 0.5, 2)
        out.append({
            "x": x,
            "y": y,
            "w": dw,
            "h": dh,
            "scale": round(dw / 512.0, 5),
        })
    return out


def layout_act_map_nodes(
    act_map: list[list[dict]],
    scroll_x: float,
    scroll_y: float,
    scroll_w: float,
    scroll_h: float,
) -> dict[str, dict[str, float | int | str]]:
    """Compute left-to-right 10-layer Song-scroll map node centers & hitboxes with zero overlap and 1.35x Boss seal."""
    if not act_map:
        return {}
    n_layers = len(act_map)
    sx, sy, sw, sh = float(scroll_x), float(scroll_y), float(scroll_w), float(scroll_h)
    pad_l = sw * 0.088
    pad_r = sw * 0.098
    top_y = sy + sh * 0.23
    bot_y = sy + sh * 0.78
    col_step = (sw - pad_l - pad_r) / max(1, n_layers - 1)

    max_rows = max((len(r) for r in act_map), default=1)
    base_r = min(col_step * 0.30, (bot_y - top_y) / max(1, max_rows * 2.55))
    base_r = max(20.0, min(33.0, base_r))

    nodes: dict[str, dict[str, float | int | str]] = {}
    for li, row in enumerate(act_map):
        cx = sx + pad_l + li * col_step
        n_r = len(row)
        for ni, nd in enumerate(row):
            if n_r == 1:
                cy = (top_y + bot_y) * 0.5
            else:
                cy = top_y + (bot_y - top_y) * ((ni + 0.5) / n_r)
            is_boss = (nd.get("type") == "BOSS") or (li == n_layers - 1)
            r = round(base_r * (1.35 if is_boss else 1.0), 2)
            nodes[str(nd["id"])] = {
                "cx": round(cx, 2),
                "cy": round(cy, 2),
                "r": r,
                "x": round(cx - r, 2),
                "y": round(cy - r, 2),
                "w": round(r * 2.0, 2),
                "h": round(r * 2.0, 2),
                "layer": int(nd.get("layer", li)),
                "type": str(nd.get("type", "COMBAT")),
            }
    return nodes
