#!/usr/bin/env python3
"""Build a self-contained interactive Chinese HTML annual reading-personality report."""
from __future__ import annotations

import argparse
import datetime as dt
import html
import json
import math
import os
from pathlib import Path
from typing import Any


def safe_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def safe_float(value: Any, default: float = 0.5) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def fmt_hours(seconds: Any) -> str:
    n = max(0, safe_int(seconds))
    h, rem = divmod(n, 3600)
    m = rem // 60
    if h:
        return f"{h} 小时 {m} 分钟"
    return f"{m} 分钟"


def fmt_date(timestamp: Any) -> str:
    if timestamp in (None, ""):
        return "日期未记录"
    try:
        n = int(float(timestamp))
        if n > 10_000_000_000:
            n //= 1000
        return dt.datetime.fromtimestamp(n).strftime("%Y-%m-%d")
    except (TypeError, ValueError, OSError, OverflowError):
        return "日期未记录"


def month_totals(stat: dict[str, Any]) -> dict[str, int]:
    daily = stat.get("dailyReadTimes")
    monthly = stat.get("readTimes")
    source = daily if isinstance(daily, dict) and daily else monthly
    totals: dict[str, int] = {}
    if not isinstance(source, dict):
        return totals
    for stamp, seconds in source.items():
        try:
            n = int(float(stamp))
            if n > 10_000_000_000:
                n //= 1000
            month = dt.datetime.fromtimestamp(n).strftime("%Y-%m")
            totals[month] = totals.get(month, 0) + max(0, safe_int(seconds))
        except (TypeError, ValueError, OSError, OverflowError):
            continue
    return dict(sorted(totals.items()))


def esc(value: Any) -> str:
    return html.escape(str(value if value is not None else ""), quote=True)


def as_list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


KIND_LABELS = {
    "highlight": "划线",
    "thought_on_highlight": "划线想法",
    "chapter_comment": "章节点评",
    "book_review": "书评",
    "personal_thought_or_comment": "想法",
}


def evidence_card(evidence_id: str, evidence_index: dict[str, Any]) -> str:
    item = evidence_index.get(evidence_id)
    if not isinstance(item, dict):
        return f'<span class="evidence missing">证据未匹配：{esc(evidence_id)}</span>'
    content = item.get("text") or item.get("related_text") or "（该条记录无可展示文本）"
    content = str(content).strip()
    if len(content) > 190:
        content = content[:187] + "…"
    related = str(item.get("related_text") or "").strip()
    kind_label = KIND_LABELS.get(str(item.get("kind") or ""), item.get("kind") or "笔记")
    return (
        '<div class="evidence">'
        f'<div class="evidence-meta"><b>{esc(item.get("book_title") or "未识别书名")}</b>'
        f'<span>{esc(fmt_date(item.get("date_ts")))}</span>'
        f'<span>{esc(kind_label)}</span></div>'
        + (f'<div class="related">关联划线：{esc(related[:150])}</div>' if related else "")
        + f'<blockquote>{esc(content)}</blockquote><small>证据编号 {esc(evidence_id)}</small></div>'
    )


def char_spans(text: str, base: float = 0.06) -> str:
    """Wrap each character in a span so the hero label can reveal one by one."""
    parts: list[str] = []
    for i, ch in enumerate(str(text)):
        delay = base + i * 0.07
        if ch.isspace():
            parts.append(f'<span class="ch ch-space" style="animation-delay:{delay:.2f}s">&nbsp;</span>')
        else:
            parts.append(f'<span class="ch" style="animation-delay:{delay:.2f}s">{esc(ch)}</span>')
    return "".join(parts)


def monthly_chart_html(monthly: dict[str, int]) -> str:
    """Small multiples: one 12-month bar panel per year. Missing months stay empty (no fake zeros);
    only the peak month of each year carries a value label, everything else lives in <title> tooltips."""
    per_year: dict[str, dict[int, float]] = {}
    for key, seconds in sorted(monthly.items()):
        try:
            year, month = key.split("-")
            m = int(month)
        except (ValueError, AttributeError):
            continue
        if not 1 <= m <= 12:
            continue
        per_year.setdefault(str(year), {})[m] = round(max(0, safe_int(seconds)) / 3600, 1)
    if not per_year:
        return '<p class="empty">接口未提供可用于月份分布的阅读时长数据。</p>'
    panels: list[str] = []
    for year in sorted(per_year):
        data = per_year[year]
        peak = max(data.values()) if data else 0
        total = sum(data.values())
        left, right, base, top = 6.0, 454.0, 160.0, 24.0
        slot = (right - left) / 12
        bw = 20.0
        scale = (base - top) / (peak or 1)
        marks: list[str] = []
        for m in range(1, 13):
            cx = left + (m - 1) * slot + slot / 2
            marks.append(f'<text x="{cx:.1f}" y="177" text-anchor="middle" font-size="9" fill="#71767b">{m}</text>')
            if m not in data:
                continue
            h = data[m]
            bh = max(1.5, h * scale)
            y = base - bh
            is_peak = h == peak and h > 0
            fill = "#a5592f" if is_peak else "#40596b"
            marks.append(
                f'<rect x="{cx - bw / 2:.1f}" y="{y:.1f}" width="{bw}" height="{bh:.1f}" rx="1.5" fill="{fill}">'
                f"<title>{year}-{m:02d}：{h:.1f} 小时</title></rect>"
            )
            if is_peak:
                label = f"{h:.1f}".rstrip("0").rstrip(".")
                marks.append(
                    f'<text x="{cx:.1f}" y="{y - 5:.1f}" text-anchor="middle" font-size="10" font-weight="600" fill="#a5592f">{label}</text>'
                )
        total_label = f"{total:.1f}".rstrip("0").rstrip(".")
        panels.append(
            '<div class="m-panel">'
            f'<div class="m-head"><b>{esc(str(year))}</b><span>共 {total_label} 小时</span></div>'
            f'<svg viewBox="0 0 460 190" role="img" aria-label="{esc(str(year))} 年每月阅读时长">'
            f'<line x1="{left}" y1="{base}" x2="{right}" y2="{base}" stroke="rgba(16,17,19,.14)"/>'
            + "".join(marks) + "</svg></div>"
        )
    return '<div class="m-grid">' + "".join(panels) + "</div>"


def count_in_corpus(corpus: str, phrase: str) -> int:
    phrase = str(phrase or "").strip()
    return corpus.count(phrase) if phrase and corpus else 0


def extra_evidence_pool(shown_ids: list[str], evidence_index: dict[str, Any], limit: int = 3) -> list[str]:
    """Pick extra notes from the same books as the shown evidence, for the 'draw another card' button."""
    shown = {str(x) for x in shown_ids}
    books = {
        str(evidence_index.get(eid, {}).get("book_id") or "")
        for eid in shown
        if isinstance(evidence_index.get(eid), dict)
    }
    books.discard("")
    if not books:
        return []
    personal: list[tuple[int, str]] = []
    highlights: list[tuple[int, str]] = []
    for eid, item in evidence_index.items():
        if eid in shown or not isinstance(item, dict):
            continue
        if str(item.get("book_id") or "") not in books:
            continue
        if not str(item.get("text") or "").strip():
            continue
        stamp = safe_int(item.get("date_ts"))
        (personal if item.get("kind") != "highlight" else highlights).append((stamp, eid))
    personal.sort(reverse=True)
    highlights.sort(reverse=True)
    pool = [eid for _, eid in personal[:limit]]
    if len(pool) < limit:
        pool += [eid for _, eid in highlights[: limit - len(pool)]]
    return pool


def evidence_pool_html(pool_ids: list[str], evidence_index: dict[str, Any], pool_id: str) -> str:
    if not pool_ids:
        return ""
    items = "".join(f'<div class="pool-item" hidden>{evidence_card(eid, evidence_index)}</div>' for eid in pool_ids)
    return (
        f'<div class="pool-wrap"><button type="button" class="more-ev" data-pool="{pool_id}">再抽一条证据</button>'
        f'<div class="ev-pool" id="{pool_id}">{items}</div></div>'
    )


def book_cover_html(book_id: Any, title: Any, cover_index: dict[str, int], size: str = "") -> str:
    """Real cover (base64 embedded via .cov-N CSS class) or a generated typographic cover."""
    bid = str(book_id or "")
    idx = cover_index.get(bid)
    name = str(title or "?").strip() or "?"
    if idx is not None:
        return f'<span class="bk-cover cov-{idx} {size}" role="img" aria-label="《{esc(name)}》封面"></span>'
    hue = (sum(ord(ch) for ch in name) * 37) % 360
    label = esc(name[:2])
    return (
        f'<span class="bk-cover gen {size}" style="--h:{hue}" role="img" aria-label="《{esc(name)}》封面">'
        f"<b>{label}</b></span>"
    )


def period_phrase(selected_years: list[Any], current_year: int) -> str:
    """Human phrase for the analyzed period, e.g. 今年 / 2025 年 / 这两年（2025–2026）."""
    years: list[int] = []
    for y in selected_years:
        try:
            years.append(int(y))
        except (TypeError, ValueError):
            continue
    years = sorted(set(years))
    if not years:
        return "这阵子"
    if len(years) == 1:
        return "今年" if years[0] == current_year else f"{years[0]} 年"
    count = {2: "两年", 3: "三年"}.get(len(years), f"{len(years)} 年")
    contiguous = years == list(range(years[0], years[-1] + 1))
    span = f"（{years[0]}–{years[-1]}）" if contiguous else ""
    return f"这{count}{span}"


def guess_block(personality: dict[str, Any], period: str = "今年") -> str:
    kws = [str(k.get("word")).strip() for k in as_list(personality.get("keywords"))
           if isinstance(k, dict) and str(k.get("word") or "").strip()]
    decoys = [str(x).strip() for x in as_list(personality.get("keyword_decoys")) if str(x).strip()]
    decoys = [d for d in decoys if d not in kws]
    if len(kws) < 2 or len(decoys) < 2:
        return ""
    mixed: list[tuple[str, bool]] = []
    i = j = 0
    while i < len(kws) or j < len(decoys):
        if i < len(kws):
            mixed.append((kws[i], True))
            i += 1
        if j < len(decoys):
            mixed.append((decoys[j], False))
            j += 1
    chips = "".join(
        f'<button type="button" class="guess-chip" data-real="{"1" if real else "0"}">{esc(word)}</button>'
        for word, real in mixed
    )
    period_gap = " " if period[:1].isdigit() else ""
    return (
        f'<div class="guess" id="guess" data-total="{len(kws)}">'
        f'<p class="guess-title">先别往下看——这几个词里，哪 {len(kws)} 个最像{period_gap}{esc(period)}的你？</p>'
        f'<div class="guess-chips">{chips}</div>'
        f'<div class="guess-bar"><span id="guess-count">已选 0 / {len(kws)}</span>'
        '<button type="button" id="guess-reveal" disabled>揭晓真相</button></div>'
        '<p class="guess-result" id="guess-result" hidden></p>'
        "</div>"
    )


def keywords_section(personality: dict[str, Any], evidence_index: dict[str, Any], period: str = "今年") -> str:
    keywords = [k for k in as_list(personality.get("keywords")) if isinstance(k, dict) and str(k.get("word") or "").strip()]
    if not keywords:
        return ""
    cards: list[str] = []
    for i, k in enumerate(keywords):
        all_ids = [str(eid) for eid in as_list(k.get("evidence_ids"))]
        shown = all_ids[:2]
        ev = "".join(evidence_card(eid, evidence_index) for eid in shown)
        pool = extra_evidence_pool(all_ids, evidence_index)
        cards.append(
            f'<details class="kw reveal" style="transition-delay:{i * 0.08:.2f}s">'
            f'<summary><b>{esc(str(k.get("word")).strip())}</b><span>展开真实笔记</span></summary>'
            f'<div class="kw-body"><p>{esc(k.get("note") or "")}</p>{ev}'
            + evidence_pool_html(pool, evidence_index, f"pl-kw-{i}")
            + "</div></details>"
        )
    summary = str(personality.get("summary") or "").strip()
    return (
        '<div class="chapter" id="s-kw">'
        '<div class="kicker">02 / 阅读性格形成</div>'
        '<h2>你是怎样成为这种读者的</h2>'
        + guess_block(personality, period)
        + (f'<p class="lead">{esc(summary)}</p>' if summary else "")
        + '<div class="kw-grid">' + "".join(cards) + "</div></div>"
    )


def mindmap_section(themes: list[Any], links: list[Any], evidence_index: dict[str, Any]) -> str:
    items = [t for t in themes if isinstance(t, dict) and str(t.get("name") or "").strip()]
    if not items:
        return ""
    width, height = 900.0, 560.0
    cx, cy = width / 2, height / 2
    n = len(items)
    pos: list[tuple[float, float, float]] = []
    for i, t in enumerate(items):
        strength = max(0.0, min(1.0, safe_float(t.get("strength"), 0.5)))
        radius = 22.0 + 14.0 * strength
        if n == 1:
            pos.append((cx, cy - 150.0, radius))
        else:
            angle = -math.pi / 2 + 2 * math.pi * i / n
            pos.append((cx + 290.0 * math.cos(angle), cy + 180.0 * math.sin(angle), radius))

    drawn: list[str] = []
    # faint spokes from the centre node to every theme
    for i, (x, y, r) in enumerate(pos):
        dx, dy = x - cx, y - cy
        dist = math.hypot(dx, dy) or 1.0
        sx, sy = cx + dx / dist * 26.0, cy + dy / dist * 26.0
        ex, ey = x - dx / dist * r, y - dy / dist * r
        seg = math.hypot(ex - sx, ey - sy)
        delay = 0.15 + i * 0.12
        drawn.append(
            f'<line class="link spoke" x1="{sx:.1f}" y1="{sy:.1f}" x2="{ex:.1f}" y2="{ey:.1f}" '
            f'style="stroke-dasharray:{seg:.0f};stroke-dashoffset:{seg:.0f};transition-delay:{delay:.2f}s"/>'
        )
    # cross-theme arcs from analysis.theme_links
    name_to_idx = {str(t.get("name")).strip(): i for i, t in enumerate(items)}
    seen_pairs: set[tuple[int, int]] = set()
    for link in links:
        if not isinstance(link, dict):
            continue
        a = name_to_idx.get(str(link.get("from") or "").strip())
        b = name_to_idx.get(str(link.get("to") or "").strip())
        if a is None or b is None or a == b or (a, b) in seen_pairs or (b, a) in seen_pairs:
            continue
        seen_pairs.add((a, b))
        x1, y1, _ = pos[a]
        x2, y2, _ = pos[b]
        qx = (x1 + x2) / 2 * 0.62 + cx * 0.38
        qy = (y1 + y2) / 2 * 0.62 + cy * 0.38
        # Bow the arc sideways so it never hides behind the centre spokes.
        chord = math.hypot(x2 - x1, y2 - y1) or 1.0
        qx += -(y2 - y1) / chord * 36.0
        qy += (x2 - x1) / chord * 36.0
        approx = math.hypot(qx - x1, qy - y1) + math.hypot(x2 - qx, y2 - qy)
        delay = 0.55 + len(seen_pairs) * 0.14
        title = str(link.get("relation") or "").strip()
        drawn.append(
            f'<path class="link arc" d="M {x1:.1f} {y1:.1f} Q {qx:.1f} {qy:.1f} {x2:.1f} {y2:.1f}" '
            f'style="stroke-dasharray:{approx:.0f};stroke-dashoffset:{approx:.0f};transition-delay:{delay:.2f}s">'
            + (f"<title>{esc(title)}</title>" if title else "")
            + "</path>"
        )

    nodes: list[str] = []
    for i, t in enumerate(items):
        x, y, r = pos[i]
        name = str(t.get("name")).strip()
        nodes.append(
            f'<g class="node" data-i="{i}" tabindex="0" role="button" aria-label="主题：{esc(name)}" '
            f'style="transition-delay:{0.25 + i * 0.1:.2f}s">'
            f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{r:.1f}"/>'
            f'<text x="{x:.1f}" y="{y + r + 22:.1f}" text-anchor="middle">{esc(name)}</text></g>'
        )

    svg = (
        f'<svg class="mindmap" viewBox="0 0 {int(width)} {int(height)}" role="img" aria-label="主题思想地图">'
        f'<circle class="centre" cx="{cx:.1f}" cy="{cy:.1f}" r="26"/>'
        f'<text class="centre-label" x="{cx:.1f}" y="{cy + 6:.1f}" text-anchor="middle">你</text>'
        + "".join(drawn) + "".join(nodes) + "</svg>"
    )

    panels: list[str] = []
    for i, t in enumerate(items):
        all_ids = [str(eid) for eid in as_list(t.get("evidence_ids"))]
        ev = "".join(evidence_card(eid, evidence_index) for eid in all_ids[:3])
        pool = extra_evidence_pool(all_ids, evidence_index)
        period = t.get("period") or (" / ".join(map(str, as_list(t.get("years")))))
        panels.append(
            f'<div class="map-panel" id="mp-{i}" hidden>'
            f'<div class="mp-head"><h3>{esc(str(t.get("name")).strip())}</h3>'
            f'<span>{esc(period)}</span></div>'
            f'<p>{esc(t.get("description") or t.get("summary") or "")}</p>{ev}'
            + evidence_pool_html(pool, evidence_index, f"pl-mp-{i}")
            + "</div>"
        )

    return (
        '<div class="chapter" id="s-map">'
        '<div class="kicker">03 / 思想地图</div>'
        '<h2>你的大脑里住着哪些主题</h2>'
        '<p class="lead">点一个节点，看这个主题读了什么、想了什么。圆越大，说明它越贯穿你的表达。</p>'
        f'<div class="map-wrap reveal" id="map-wrap">{svg}</div>'
        '<div class="map-panels">' + "".join(panels) + "</div></div>"
    )


def clash_section(
    contradictions: list[Any],
    debates: list[Any],
    evidence_index: dict[str, Any],
    cover_fn: Any = None,
) -> str:
    blocks: list[str] = []

    def side_html(side: Any, cls: str, tag_key: str = "label", text_key: str = "statement", with_cover: bool = False) -> str:
        d = side if isinstance(side, dict) else {}
        ev = "".join(evidence_card(str(eid), evidence_index) for eid in as_list(d.get("evidence_ids"))[:2])
        tag = f'<span class="side-tag">{esc(d.get(tag_key) or "")}</span>'
        cover = cover_fn(str(d.get("title") or "")) if (with_cover and cover_fn) else ""
        head = f'<div class="side-head">{cover}{tag}</div>' if cover else tag
        return f'<div class="side {cls}">{head}<p>{esc(d.get(text_key) or "")}</p>{ev}</div>'

    for c in contradictions:
        if not isinstance(c, dict):
            continue
        blocks.append(
            '<div class="clash reveal">'
            f'<h3 class="clash-title">{esc(c.get("title") or "一对矛盾")}</h3>'
            '<div class="clash-grid">'
            + side_html(c.get("left"), "left")
            + '<div class="spark"><div class="bolt">✦</div>'
              '<canvas class="fx" width="220" height="150"></canvas>'
              f'<p>{esc(c.get("spark") or "")}</p></div>'
            + side_html(c.get("right"), "right")
            + "</div></div>"
        )
    dblocks: list[str] = []
    for db in debates:
        if not isinstance(db, dict):
            continue
        dblocks.append(
            '<div class="clash reveal debate">'
            f'<h3 class="clash-title">{esc(db.get("title") or "书与书的辩论")}</h3>'
            '<div class="clash-grid">'
            + side_html(db.get("book_a"), "left", "title", "claim", with_cover=True)
            + '<div class="spark"><div class="bolt vs">VS</div><canvas class="fx" width="220" height="150"></canvas></div>'
            + side_html(db.get("book_b"), "right", "title", "claim", with_cover=True)
            + "</div>"
            + (f'<p class="verdict">{esc(db.get("verdict") or "")}</p>' if db.get("verdict") else "")
            + "</div>"
        )
    if not blocks and not dblocks:
        return ""
    body = "".join(blocks)
    if dblocks:
        body += '<h3 class="sub-head">书与书的辩论</h3>' + "".join(dblocks)
    return (
        '<div class="chapter" id="s-clash">'
        '<div class="kicker">04 / 矛盾碰撞</div>'
        '<h2>你身上的矛盾感</h2>'
        '<p class="lead">两边都是你说过的话。它们没有被解决，也不必被解决——先看清楚它们。</p>'
        + body + "</div>"
    )


def timeline_section(timeline: list[Any], evidence_index: dict[str, Any], evolution: Any = None) -> str:
    evo_html = ""
    if isinstance(evolution, dict):
        years = [y for y in as_list(evolution.get("per_year"))
                 if isinstance(y, dict) and (str(y.get("label") or "").strip() or str(y.get("year") or "").strip())]
        if years:
            cells: list[str] = []
            for idx, y in enumerate(years):
                if idx:
                    cells.append('<span class="evo-arrow">→</span>')
                cells.append(
                    '<div class="evo-yr">'
                    f'<span class="evo-year">{esc(str(y.get("year") or ""))}</span>'
                    f'<b>{esc(y.get("label") or "")}</b>'
                    + (f'<p>{esc(y.get("note") or "")}</p>' if y.get("note") else "")
                    + "</div>"
                )
            shift = str(evolution.get("shift") or "").strip()
            evo_html = (
                '<div class="evo reveal"><h3 class="evo-head">人格迁移</h3>'
                '<div class="evo-row">' + "".join(cells) + "</div>"
                + (f'<p class="evo-shift">{esc(shift)}</p>' if shift else "")
                + "</div>"
            )
    items: list[str] = []
    for t in timeline:
        if not isinstance(t, dict):
            continue
        date = str(t.get("date") or t.get("period") or "")
        year_chip = date[:4] if date[:4].isdigit() else ""
        ev = "".join(evidence_card(str(eid), evidence_index) for eid in as_list(t.get("evidence_ids"))[:2])
        items.append(
            '<article class="tl-item reveal">'
            + (f'<span class="tl-year">{esc(year_chip)}</span>' if year_chip else "")
            + f'<time>{esc(date or "时间未标注")}</time>'
            f'<h3>{esc(t.get("title") or "阶段观察")}</h3>'
            f'<p>{esc(t.get("description") or t.get("summary") or "")}</p>{ev}</article>'
        )
    if not items and not evo_html:
        return ""
    return (
        '<div class="chapter" id="s-time">'
        '<div class="kicker">05 / 时间漂移</div>'
        '<h2>这些年，你的关注点如何移动</h2>'
        '<p class="lead">时间点由笔记创建时间支持；没有证据的地方不发生位移。</p>'
        + evo_html
        + ('<div class="tl" id="timeline"><div class="tl-line"><i id="tl-fill"></i></div>'
           + "".join(items) + "</div>" if items else "")
        + "</div>"
    )



def voice_section(analysis: dict[str, Any], evidence_index: dict[str, Any], corpus: str) -> str:
    vf = analysis.get("voice_fingerprint") if isinstance(analysis.get("voice_fingerprint"), dict) else {}
    sig = analysis.get("signature_quote") if isinstance(analysis.get("signature_quote"), dict) else {}
    parts: list[str] = []

    top_words = [w for w in as_list(vf.get("top_words")) if isinstance(w, dict) and str(w.get("word") or "").strip()]
    if top_words:
        lis: list[str] = []
        for w in top_words[:8]:
            word = str(w.get("word")).strip()
            n = count_in_corpus(corpus, word)
            lis.append(f'<li><b>{esc(word)}</b>{f"<i>×{n}</i>" if n > 1 else ""}<span>{esc(w.get("note") or "")}</span></li>')
        parts.append('<div class="fp-block"><h3>高频词</h3><ul class="fp-words">' + "".join(lis) + "</ul></div>")

    catchphrases = [c for c in as_list(vf.get("catchphrases")) if isinstance(c, dict) and str(c.get("phrase") or "").strip()]
    if catchphrases:
        cards: list[str] = []
        for c in catchphrases[:4]:
            phrase = str(c.get("phrase")).strip()
            n = count_in_corpus(corpus, phrase)
            ev = "".join(evidence_card(str(eid), evidence_index) for eid in as_list(c.get("evidence_ids"))[:1])
            cards.append(
                '<div class="cp-card"><div class="cp-head">'
                f"<b>「{esc(phrase)}」</b>"
                + (f"<i>出现 {n} 次</i>" if n > 1 else "")
                + f'</div><p>{esc(c.get("note") or "")}</p>{ev}</div>'
            )
        parts.append('<div class="fp-block"><h3>口头禅</h3><div class="cp-grid">' + "".join(cards) + "</div></div>")

    patterns = [p for p in as_list(vf.get("sentence_patterns")) if isinstance(p, dict) and str(p.get("pattern") or "").strip()]
    if patterns:
        parts.append(
            '<div class="fp-block"><h3>句式习惯</h3><ul class="fp-list">'
            + "".join(f'<li><b>{esc(p.get("pattern"))}</b><span>{esc(p.get("note") or "")}</span></li>' for p in patterns)
            + "</ul></div>"
        )
    metaphors = [m for m in as_list(vf.get("metaphors")) if isinstance(m, dict) and str(m.get("image") or "").strip()]
    if metaphors:
        parts.append(
            '<div class="fp-block"><h3>反复出现的比喻</h3><ul class="fp-list">'
            + "".join(f'<li><b>{esc(m.get("image"))}</b><span>{esc(m.get("note") or "")}</span></li>' for m in metaphors)
            + "</ul></div>"
        )

    sig_cards: list[str] = []
    for key, label in (("most_like_you", "最像你的一条"), ("most_unexpected", "最不像你的一条")):
        s = sig.get(key) if isinstance(sig.get(key), dict) else {}
        eid = str(s.get("evidence_id") or "")
        if eid:
            sig_cards.append(
                f'<article class="sig-card reveal"><span class="sig-tag">{label}</span>'
                f'<p class="sig-reason">{esc(s.get("reason") or "")}</p>'
                + evidence_card(eid, evidence_index) + "</article>"
            )
    if sig_cards:
        parts.append('<div class="fp-block"><h3>两段最值得回看的你</h3><div class="sig-grid">' + "".join(sig_cards) + "</div></div>")

    if not parts:
        return ""
    return (
        '<div class="chapter" id="s-voice">'
        '<div class="kicker">06 / 你的语言指纹</div>'
        "<h2>你说话的样子</h2>"
        '<p class="lead">从你自己写下的所有想法里数出来的——不看读过的书，只看你开口的方式。</p>'
        + "".join(parts) + "</div>"
    )


def future_section(
    analysis: dict[str, Any],
    personality: dict[str, Any],
    questions: list[Any],
    focus: list[Any],
    year_label: str,
    foot_note: str,
) -> tuple[str, str]:
    """Return (section html, share-card JSON or '')."""
    letter = analysis.get("future_letter") if isinstance(analysis.get("future_letter"), dict) else {}
    fcards: list[str] = []
    for no, (key, title) in enumerate(
        [("one_line", "给这一年的一句话"), ("untraveled_path", "一条你没有走的路"), ("blind_spot", "如果继续这样读下去")], 1
    ):
        text = str(letter.get(key) or "").strip()
        if text:
            fcards.append(
                f'<article class="fcard reveal"><span class="fn">0{no}</span>'
                f"<h3>{title}</h3><p>{esc(text)}</p></article>"
            )

    share_html = ""
    card_json = ""
    if personality:
        label = str(personality.get("primary_label") or "").strip()
        tagline = str(personality.get("tagline") or "").strip()
        kws = [str(k.get("word")).strip() for k in as_list(personality.get("keywords"))
               if isinstance(k, dict) and str(k.get("word") or "").strip()][:4]
        card = {"label": label, "tagline": tagline, "kws": kws, "years": year_label, "foot": foot_note}
        card_json = json.dumps(card, ensure_ascii=False).replace("</", "<\\/")
        chips = "".join(f"<span>{esc(k)}</span>" for k in kws)
        share_html = (
            '<div class="share-wrap reveal">'
            '<div class="skin-pick">'
            '<button type="button" class="skin-btn active" data-skin="night">夜幕</button>'
            '<button type="button" class="skin-btn" data-skin="paper">纸本</button>'
            '<button type="button" class="skin-btn" data-skin="ticket">票根</button>'
            "</div>"
            '<div class="share-card skin-night" id="share-card">'
            '<div class="sc-top">WEREAD INSIGHT · 年度阅读人格</div>'
            f'<div class="sc-years">{esc(year_label)}</div>'
            f'<div class="sc-label">{esc(label)}</div>'
            f'<div class="sc-tagline">{esc(tagline)}</div>'
            f'<div class="sc-kws">{chips}</div>'
            f'<div class="sc-foot">{esc(foot_note)}</div>'
            "</div>"
            '<button type="button" id="dl-card" class="dl-btn">下载当前款式 PNG</button>'
            "</div>"
        )

    q_html = "".join(f"<li>{esc(q.get('question') if isinstance(q, dict) else q)}</li>" for q in questions)
    focus_html = "".join(
        f"<li>{esc(x.get('focus') or x.get('title') or x.get('description') or '')}</li>" if isinstance(x, dict) else f"<li>{esc(x)}</li>"
        for x in focus
    )

    parts: list[str] = []
    if fcards:
        parts.append('<div class="future-grid">' + "".join(fcards) + "</div>")
    if share_html:
        parts.append(share_html)
    if q_html:
        parts.append('<h3 style="font:22px var(--serif);margin:34px 0 12px">还没完成的问题</h3>'
                     f'<ol class="question-list">{q_html}</ol>')
    if focus_html:
        parts.append('<h3 style="font:22px var(--serif);margin:30px 0 10px">下一阶段可以继续试验的方向</h3>'
                     f"<ul>{focus_html}</ul>")
    if not parts:
        return "", ""
    return (
        '<div class="chapter" id="s-future">'
        '<div class="kicker">07 / 写给未来的自己</div>'
        "<h2>写给未来的自己</h2>"
        + "".join(parts) + "</div>",
        card_json,
    )


def build(collection: dict[str, Any], analysis: dict[str, Any], output: Path) -> None:
    selected_years = collection.get("selected_years") or []
    annual = collection.get("annual_stats") if isinstance(collection.get("annual_stats"), dict) else {}
    evidence_index = collection.get("evidence_index") if isinstance(collection.get("evidence_index"), dict) else {}
    coverage = collection.get("coverage") if isinstance(collection.get("coverage"), dict) else {}
    errors = as_list(collection.get("errors"))
    notes = as_list(collection.get("notes"))
    current_year = safe_int(collection.get("current_year"), dt.datetime.now().year)
    as_of = collection.get("as_of_date") or dt.date.today().isoformat()

    total_seconds = 0
    read_days = 0
    has_total_seconds = False
    has_read_days = False
    had_id_lists_complete = True
    finish_id_lists_complete = True
    had_counts_complete = True
    finish_counts_complete = True
    read_book_ids: set[str] = set()
    finish_book_ids: set[str] = set()
    read_book_count_fallback = 0
    finish_book_count_fallback = 0
    monthly: dict[str, int] = {}
    for year in selected_years:
        stat = annual.get(str(year), {})
        if "totalReadTime" in stat:
            has_total_seconds = True
            total_seconds += max(0, safe_int(stat.get("totalReadTime")))
        if "readDays" in stat:
            has_read_days = True
            read_days += max(0, safe_int(stat.get("readDays")))
        share = stat.get("shareInfo") if isinstance(stat.get("shareInfo"), dict) else {}
        had_id_fields = "hadReadingBookIds" in share and "hadReadingAlbumIds" in share
        finish_id_fields = "finishReadingBookIds" in share and "finishReadingAlbumIds" in share
        had_id_lists_complete = had_id_lists_complete and had_id_fields
        finish_id_lists_complete = finish_id_lists_complete and finish_id_fields
        had_counts_complete = had_counts_complete and "hadReadingCount" in share
        finish_counts_complete = finish_counts_complete and "finishReadingCount" in share
        had_ids = [str(x) for x in (share.get("hadReadingBookIds") or [])] + ["album:" + str(x) for x in (share.get("hadReadingAlbumIds") or [])]
        finish_ids = [str(x) for x in (share.get("finishReadingBookIds") or [])] + ["album:" + str(x) for x in (share.get("finishReadingAlbumIds") or [])]
        read_book_ids.update(had_ids)
        finish_book_ids.update(finish_ids)
        read_book_count_fallback += safe_int(share.get("hadReadingCount"))
        finish_book_count_fallback += safe_int(share.get("finishReadingCount"))
        for month, seconds in month_totals(stat).items():
            monthly[month] = monthly.get(month, 0) + seconds

    if selected_years and had_id_lists_complete:
        read_books_label = str(len(read_book_ids))
    elif selected_years and had_counts_complete:
        read_books_label = str(read_book_count_fallback)
    else:
        read_books_label = "未提供"
    if selected_years and finish_id_lists_complete:
        finish_books_label = str(len(finish_book_ids))
    elif selected_years and finish_counts_complete:
        finish_books_label = str(finish_book_count_fallback)
    else:
        finish_books_label = "未提供"
    reading_days_label = str(read_days) if has_read_days else "未提供"
    total_time_label = fmt_hours(total_seconds) if has_total_seconds else "未提供"
    year_label = "、".join(str(y) for y in selected_years) if selected_years else "暂无有效年度数据"
    as_of_label = f"当前年度数据截至 {as_of}" if current_year in selected_years else f"数据采集日期 {as_of}"

    # Present only actual ranked titles returned by WeRead; no title is inferred
    # from an opaque book ID.
    top_read_entries: list[dict[str, Any]] = []
    category_entries: list[dict[str, Any]] = []
    book_meta = collection.get("book_metadata") if isinstance(collection.get("book_metadata"), dict) else {}
    # ---- real book covers: embedded once as CSS classes, reused everywhere ----
    cover_index: dict[str, int] = {}
    cover_css_parts: list[str] = []
    title_to_book_id: dict[str, str] = {}
    for bid, meta in book_meta.items():
        if not isinstance(meta, dict):
            continue
        meta_title = str(meta.get("title") or "").strip()
        if meta_title and meta_title not in title_to_book_id:
            title_to_book_id[meta_title] = str(bid)
        cover_data = meta.get("cover_data")
        if isinstance(cover_data, str) and cover_data.startswith("data:image/"):
            cover_index[str(bid)] = len(cover_css_parts)
            cover_css_parts.append(f'.cov-{len(cover_css_parts)}{{background-image:url("{cover_data}")}}')
    cover_css = "".join(cover_css_parts)

    def cover_for_title(title: str) -> str:
        return book_cover_html(title_to_book_id.get(title), title, cover_index, "sm")

    for year in selected_years:
        stat = annual.get(str(year), {})
        for row in as_list(stat.get("readLongest"))[:10]:
            if not isinstance(row, dict):
                continue
            book = row.get("book") if isinstance(row.get("book"), dict) else {}
            album = row.get("albumInfo") if isinstance(row.get("albumInfo"), dict) else {}
            book_id = str(book.get("bookId") or "")
            meta = book_meta.get(book_id, {}) if book_id else {}
            name = book.get("title") or meta.get("title") or album.get("name") or "未提供名称"
            author = book.get("author") or meta.get("author") or album.get("authorName") or ""
            content_type = "有声内容" if album or (row.get("albumInfo") is not None) else "电子书 / 阅读内容"
            top_read_entries.append({
                "cover": book_cover_html(book_id, name, cover_index, "sm"),
                "name": str(name),
                "sub": " · ".join(x for x in (str(author), str(year), content_type) if x),
                "secs": max(0, safe_int(row.get("readTime"))),
            })
        for cat in as_list(stat.get("preferCategory"))[:8]:
            if isinstance(cat, dict) and cat.get("categoryTitle"):
                category_entries.append({
                    "name": str(cat.get("categoryTitle")),
                    "sub": str(year),
                    "count": str(cat.get("readingCount") or "未提供"),
                    "secs": max(0, safe_int(cat.get("readingTime"))),
                })

    def hbar_rows(entries: list[dict[str, Any]], limit: int) -> str:
        entries.sort(key=lambda r: -r["secs"])
        top_max = max((r["secs"] for r in entries), default=0) or 1
        out = []
        for r in entries[:limit]:
            width = max(2, round(r["secs"] / top_max * 100))
            out.append(
                '<div class="hbar-row">'
                f'<div class="hbar-label book">{r.get("cover", "")}<span><b>{esc(r["name"])}</b>'
                f'<em>{esc(r.get("sub", ""))}</em></span></div>'
                f'<div class="hbar-track"><i style="width:{width}%"></i></div>'
                f'<span class="hbar-val">{esc(r.get("val") or fmt_hours(r["secs"]))}</span></div>'
            )
        return "".join(out)

    if top_read_entries:
        top_reads_html = '<div class="hbars books">' + hbar_rows(top_read_entries, 12) + "</div>"
    else:
        top_reads_html = '<p class="empty">年度接口未返回可展示的读书排行。</p>'
    if category_entries:
        for r in category_entries:
            r["val"] = f'{r["count"]} 本 · {fmt_hours(r["secs"])}'
            r["cover"] = ""
        categories_html = '<div class="hbars cat">' + hbar_rows(category_entries, 10) + "</div>"
    else:
        categories_html = '<p class="empty">年度接口未提供足够的偏好分类数据。</p>'

    # --- per-book highlight/thought counts → 沉默与喧哗 ---
    corpus = "\n".join(str(item.get("text") or "") for item in notes if isinstance(item, dict) and item.get("kind") != "highlight")
    book_stats: dict[str, dict[str, Any]] = {}
    for item in notes:
        if not isinstance(item, dict):
            continue
        bid = str(item.get("book_id") or "")
        if not bid:
            continue
        st = book_stats.setdefault(bid, {"id": bid, "title": str(item.get("book_title") or "").strip() or "未识别书名", "highlights": 0, "thoughts": 0})
        if item.get("kind") == "highlight":
            st["highlights"] += 1
        else:
            st["thoughts"] += 1
    silent_books = sorted((b for b in book_stats.values() if b["thoughts"] == 0 and b["highlights"] >= 2), key=lambda b: -b["highlights"])[:4]
    loud_books = sorted((b for b in book_stats.values() if b["thoughts"] > 0), key=lambda b: (-b["thoughts"], -b["highlights"]))[:4]
    sn = analysis.get("silence_and_noise") if isinstance(analysis.get("silence_and_noise"), dict) else {}
    sn_html = ""
    if silent_books or loud_books:
        chart_rows = silent_books[:3] + loud_books[:3]
        sn_max = max((max(b["highlights"], b["thoughts"]) for b in chart_rows), default=0) or 1
        d_rows = []
        for b in chart_rows:
            hl_w = round(b["highlights"] / sn_max * 100) if b["highlights"] else 0
            th_w = round(b["thoughts"] / sn_max * 100) if b["thoughts"] else 0
            d_rows.append(
                '<div class="dbar-row">'
                f'<span class="dbar-val">{b["highlights"]}</span>'
                f'<div class="dbar-track left"><i style="width:{hl_w}%"></i></div>'
                f'<div class="dbar-label">{book_cover_html(b.get("id"), b["title"], cover_index, "sm")}'
                f'<b>{esc(b["title"])}</b></div>'
                f'<div class="dbar-track right"><i style="width:{th_w}%"></i></div>'
                f'<span class="dbar-val">{b["thoughts"]}</span></div>'
            )
        comments = ""
        if sn.get("silent_comment"):
            comments += f'<p class="note"><b>沉默区</b> · 只划线不开口：{esc(sn.get("silent_comment"))}</p>'
        if sn.get("loud_comment"):
            comments += f'<p class="note"><b>喧哗区</b> · 写得最多：{esc(sn.get("loud_comment"))}</p>'
        sn_html = (
            '<h3 style="font:20px var(--serif);margin:26px 0 10px">沉默与喧哗</h3>'
            '<p class="sn-legend"><span>← 沉默区 · 只划线不开口（划线数）</span>'
            '<span>（想法数）喧哗区 · 写得最多 →</span></p>'
            '<div class="dbar">' + "".join(d_rows) + "</div>" + comments
        )

    # --- reading footprint: finish rate + books read without a trace ---
    footprint_html = ""
    if selected_years and had_id_lists_complete and finish_id_lists_complete and read_book_ids:
        notebook_ids = {str(b.get("bookId") or b.get("bookid") or "") for b in as_list(collection.get("notebooks")) if isinstance(b, dict)}
        rate = round(len(finish_book_ids) / len(read_book_ids) * 100)
        untraced = [bid for bid in read_book_ids if not bid.startswith("album:") and bid not in notebook_ids]
        untraced_html = ""
        if untraced:
            chips: list[str] = []
            for bid in untraced[:12]:
                title = str((book_meta.get(bid) or {}).get("title") or "").strip()
                if title:
                    chips.append(f'<span class="un-book">{book_cover_html(bid, title, cover_index, "sm")}<i>{esc(title)}</i></span>')
            examples = f'<div class="un-books">{"".join(chips)}</div>' if chips else ""
            untraced_html = (
                f'<p class="note">其中 {len(untraced)} 本没有留下任何笔记。这些书你翻过，但什么都没带走：</p>{examples}'
            )
        circumference = 2 * math.pi * 50
        ring = (
            f'<svg class="ring" viewBox="0 0 120 120" role="img" aria-label="读完率 {rate}%">'
            '<circle class="ring-bg" cx="60" cy="60" r="50"/>'
            f'<circle class="ring-fg" cx="60" cy="60" r="50" stroke-dasharray="{rate / 100 * circumference:.1f} {circumference:.1f}"/>'
            f'<text x="60" y="66" text-anchor="middle">{rate}%</text></svg>'
        )
        footprint_html = (
            '<h3 style="font:20px var(--serif);margin:26px 0 10px">阅读足迹</h3>'
            '<div class="foot-row">' + ring
            + f'<div><p>翻开 {len(read_book_ids)} 本，读完 {len(finish_book_ids)} 本，完成率 {rate}%。</p>{untraced_html}</div></div>'
        )

    themes = as_list(analysis.get("themes"))
    theme_links = as_list(analysis.get("theme_links"))
    timeline = as_list(analysis.get("timeline"))
    claims = as_list(analysis.get("claims"))
    quotes = as_list(analysis.get("quotes"))
    sections = as_list(analysis.get("narrative_sections")) or as_list(analysis.get("sections"))
    questions = as_list(analysis.get("next_questions")) or as_list(analysis.get("questions"))
    focus = as_list(analysis.get("next_year_focus"))
    contradictions = as_list(analysis.get("contradictions"))
    personality = analysis.get("personality") if isinstance(analysis.get("personality"), dict) else {}

    def section_html(section: Any) -> str:
        if not isinstance(section, dict):
            return ""
        title = esc(section.get("title") or section.get("heading") or "思考片段")
        body = esc(section.get("body") or section.get("content") or section.get("text") or "")
        bullets = "".join(f"<li>{esc(x)}</li>" for x in as_list(section.get("bullets")))
        return f'<article class="prose-card"><h3>{title}</h3><p>{body}</p>{f"<ul>{bullets}</ul>" if bullets else ""}</article>'

    def render_claim(c: dict[str, Any]) -> str:
        evidence_ids = [str(x) for x in as_list(c.get("evidence_ids"))[:6]]
        counter_ids = [str(x) for x in as_list(c.get("counter_evidence_ids"))[:4]]
        dates = {d for eid in evidence_ids if eid in evidence_index for d in [fmt_date(evidence_index.get(eid, {}).get("date_ts"))] if d != "日期未记录"}
        warning = ""
        if len(dates) < 2:
            warning = '<p class="caveat">证据提示：目前不足两个不同日期的个人表达，按单点观察阅读，不应据此断言观点已经发生变化。</p>'
        support = "".join(evidence_card(eid, evidence_index) for eid in evidence_ids)
        counter = ""
        if counter_ids:
            counter = '<p class="caveat"><strong>相反表达 / 反证</strong></p>' + "".join(evidence_card(eid, evidence_index) for eid in counter_ids)
        return (
            '<article class="claim-card">'
            f'<div class="claim-head"><h3>{esc(c.get("title") or "一个观察")}</h3><span class="confidence">置信度：{esc(c.get("confidence") or "未评估")}</span></div>'
            f'<p>{esc(c.get("statement") or c.get("claim") or "")}</p>'
            + warning
            + (f'<p class="caveat">边界 / 反证：{esc(c.get("caveat") or c.get("counterpoint") or "未提供")}</p>')
            + ('<p class="caveat"><strong>支持证据</strong></p>' if support else "") + support + counter
            + "</article>"
        )

    claims_html = "".join(render_claim(c) for c in claims if isinstance(c, dict)) or '<p class="empty">暂未形成有充分证据支持的观点变化结论。</p>'

    quotes_html = "".join(
        '<article class="quote-card">'
        f'<p>{esc(evidence_index.get(str(q.get("evidence_id")), {}).get("text") or "该证据未匹配到原始笔记文本")}</p>'
        f'<div>{esc(q.get("interpretation") or q.get("note") or "")}</div>'
        f'<small>{esc(evidence_index.get(str(q.get("evidence_id")), {}).get("book_title") or q.get("source") or "")}'
        f' · {esc(fmt_date(evidence_index.get(str(q.get("evidence_id")), {}).get("date_ts")))}</small></article>'
        for q in quotes if isinstance(q, dict) and str(q.get("evidence_id") or "") in evidence_index
    ) or '<p class="empty">没有匹配到可核验的代表笔记。</p>'

    limitations = as_list(analysis.get("limitations"))
    limitations.extend([
        "微信读书接口不提供书签正文；书签仅保留数量。",
        "逐本想法接口无法保证覆盖所有非书籍个人想法；统计数量与已导出内容不可混为一谈。",
        "年度读过 ID 可能包含公众号、云书等非普通电子书内容，未能识别的条目不会臆造书名。",
    ])
    if errors:
        limitations.append(f"采集过程中记录到 {len(errors)} 项接口或数据问题，详细情况在采集 manifest 中。")
    if collection.get("upgrade_notices"):
        limitations.append("本次接口响应包含官方版本更新提示；当前数据仍已完成处理。")
    lookup_limits = collection.get("metadata_lookup_limits") if isinstance(collection.get("metadata_lookup_limits"), dict) else {}
    if safe_int(lookup_limits.get("annual_book_info_not_attempted_due_to_limit")) > 0:
        limitations.append(f"有 {lookup_limits.get('annual_book_info_not_attempted_due_to_limit')} 个年度普通内容 ID 因详情补查上限未查询书名；原始 ID 仍保留在临时采集数据中。")
    if safe_int(lookup_limits.get("annual_album_info_not_attempted_due_to_limit")) > 0:
        limitations.append(f"有 {lookup_limits.get('annual_album_info_not_attempted_due_to_limit')} 个有声专辑 ID 因详情补查上限未查询专辑资料。")
    if not limitations:
        limitations = ["本档案仅代表当前 API 可访问的数据，不等同于微信读书账户的完整历史原始备份。"]
    limitations_html = "".join(f"<li>{esc(x)}</li>" for x in dict.fromkeys(str(x) for x in limitations))

    def metric_html(value_label: str, count: int | None) -> str:
        if count is not None:
            return f'<b data-count="{count}">0</b>'
        return f"<b>{esc(value_label)}</b>"

    # --- caliber (口径) comparison: notebook overview vs actually exported ---
    reported_thoughts = safe_int(coverage.get("notebook_reported_thought_count"))
    reported_highlights = safe_int(coverage.get("notebook_reported_highlight_count"))
    exported_thoughts = safe_int(coverage.get("exported_personal_expressions"))
    exported_highlights = safe_int(coverage.get("exported_highlights"))
    caliber_html = (
        '<table class="caliber"><thead><tr><th>口径</th><th>个人表达（想法 / 点评 / 书评）</th><th>划线</th></tr></thead><tbody>'
        f'<tr><td>笔记本概览统计（接口汇总，含全部年份）</td><td>{reported_thoughts}</td><td>{reported_highlights}</td></tr>'
        f'<tr><td>本次实际导出（可回溯到证据编号）</td><td>{exported_thoughts}</td><td>{exported_highlights}</td></tr>'
        "</tbody></table>"
        '<p class="note">两行数字不相等是正常的：概览统计包含全部年份，以及无法逐条导出的非书籍想法和接口未返回的内容。本报告的分析只基于「本次实际导出」的证据；引用概览口径的统计时会另行注明。</p>'
    )
    coverage_line = (
        f'<p class="note">已导出划线：{safe_int(coverage.get("exported_highlights"))} 条；'
        f'已导出个人想法 / 点评：{safe_int(coverage.get("exported_personal_expressions"))} 条；'
        f'涉及有笔记书籍：{safe_int(coverage.get("notebook_books"))} 本；采集问题：{len(errors)} 项。'
        f'笔记本概览统计：个人想法 / 点评 {reported_thoughts} 条、划线 {reported_highlights} 条、'
        f'书签 {safe_int(coverage.get("bookmark_counts_total"))} 条（仅数量，不含正文）。</p>'
    )

    summary_text = str(analysis.get("executive_summary") or "本次可用数据不足以支持完整的年度思想结论。")

    appendix_html = (
        '<details class="acc"><summary>最代表你的十段话</summary><div class="acc-body">' + quotes_html + "</div></details>"
        '<details class="acc"><summary>阅读数据全景</summary><div class="acc-body">'
        '<div class="metrics">'
        f'<div class="metric">{metric_html(total_time_label, None)}<span>累计阅读 / 收听时长</span></div>'
        f'<div class="metric">{metric_html(reading_days_label, read_days if has_read_days else None)}<span>有效阅读天数（跨年度合计）</span></div>'
        f'<div class="metric">{metric_html(read_books_label, int(read_books_label) if read_books_label.isdigit() else None)}<span>读过的内容数（接口统计）</span></div>'
        f'<div class="metric">{metric_html(finish_books_label, int(finish_books_label) if finish_books_label.isdigit() else None)}<span>读完的内容数（接口统计）</span></div>'
        "</div>"
        '<div class="chart-card">' + monthly_chart_html(monthly)
        + '<div class="chart-labels"><span>月份累计阅读时长（小时）· 每年一图，标红柱为当年峰值</span><span>未出现的月份无数据 · 不补 0</span></div></div>'
        + sn_html + footprint_html +
        '<h3 style="font:20px var(--serif);margin:14px 0">年度阅读 / 收听排行</h3>'
        f'<div class="grid">{top_reads_html}</div>'
        '<h3 style="font:20px var(--serif);margin:26px 0 10px">分类偏好</h3>'
        f'<div class="grid">{categories_html}</div>'
        "</div></details>"
        '<details class="acc"><summary>叙事分析</summary><div class="acc-body">'
        f'<p class="note">{esc(summary_text)}</p>'
        '<div class="grid">' + ("".join(section_html(s) for s in sections) or '<p class="empty">没有足够数据生成稳定的叙事段落。</p>') + "</div></div></details>"
        '<details class="acc"><summary>观点与证据</summary><div class="acc-body">' + claims_html + "</div></details>"
        '<details class="acc"><summary>方法、口径与局限</summary><div class="acc-body">'
        + caliber_html + "<ul>" + limitations_html + "</ul>" + coverage_line +
        "</div></details>"
    )

    # --- cover ---
    primary_label = str(personality.get("primary_label") or "").strip()
    tagline_text = str(personality.get("tagline") or "").strip()
    if primary_label:
        cover_label_html = char_spans(primary_label)
        cover_label_plain = primary_label
        cover_tagline = tagline_text or str(analysis.get("subtitle") or "")
        doc_title = f"{primary_label} · 微信读书年度阅读人格"
    else:
        fallback_title = str(analysis.get("title") or f"微信读书年度阅读人格 · {year_label}")
        cover_label_html = esc(fallback_title)
        cover_label_plain = fallback_title
        cover_tagline = str(analysis.get("subtitle") or f"阅读记录与个人表达的交叉观察 · 数据截至 {as_of}")
        doc_title = fallback_title

    cover_meta = (
        f"<span>分析区间：{esc(year_label)}</span>"
        f"<span>{esc(as_of_label)}</span>"
        "<span>基于个人阅读记录与笔记证据</span>"
    )

    period = period_phrase(selected_years, current_year)
    kw_html = keywords_section(personality, evidence_index, period) if personality else ""
    map_html = mindmap_section(themes, theme_links, evidence_index)
    clash_html = clash_section(contradictions, as_list(analysis.get("book_debates")), evidence_index, cover_for_title)
    time_html = timeline_section(timeline, evidence_index, analysis.get("evolution"))
    voice_html = voice_section(analysis, evidence_index, corpus)
    foot_note = f"基于 {exported_thoughts} 条笔记与 {exported_highlights} 条划线证据"
    future_html, card_json = future_section(analysis, personality, questions, focus, year_label, foot_note)

    nav_entries: list[tuple[str, str]] = [("s-cover", "人格")]
    if kw_html:
        nav_entries.append(("s-kw", "性格"))
    if map_html:
        nav_entries.append(("s-map", "地图"))
    if clash_html:
        nav_entries.append(("s-clash", "矛盾"))
    if time_html:
        nav_entries.append(("s-time", "时间"))
    if voice_html:
        nav_entries.append(("s-voice", "指纹"))
    if future_html:
        nav_entries.append(("s-future", "未来"))
    nav_entries.append(("s-appendix", "附录"))
    nav_html = '<nav id="chap-nav" aria-label="章节导航">' + "".join(
        f'<a href="#{sid}" data-target="{sid}"><span>{esc(label)}</span><i></i></a>' for sid, label in nav_entries
    ) + "</nav>"

    ghost_year = ""
    year_nums = [str(y) for y in selected_years if str(y).isdigit()]
    if year_nums:
        ghost_year = year_nums[-1]


    html_doc = PAGE_TEMPLATE
    replacements = {
        "__DOC_TITLE__": esc(doc_title),
        "__COVER_YEARS__": esc(year_label),
        "__COVER_LABEL__": cover_label_html,
        "__COVER_LABEL_PLAIN__": esc(cover_label_plain),
        "__COVER_TAGLINE__": esc(cover_tagline),
        "__COVER_META__": cover_meta,
        "__KW_SECTION__": kw_html,
        "__MAP_SECTION__": map_html,
        "__CLASH_SECTION__": clash_html,
        "__TIME_SECTION__": time_html,
        "__VOICE_SECTION__": voice_html,
        "__FUTURE_SECTION__": future_html,
        "__APPENDIX_DETAILS__": appendix_html,
        "__NAV__": nav_html,
        "__GHOST_YEAR__": esc(ghost_year),
        "__COVER_CSS__": cover_css,
        "__CARD_JSON__": card_json or "null",
    }
    for key, value in replacements.items():
        html_doc = html_doc.replace(key, value)
    api_key = os.environ.get("WEREAD_API_KEY", "").strip()
    if api_key and api_key in html_doc:
        raise ValueError("安全检查失败：HTML 内容疑似包含 WEREAD_API_KEY，已阻止写出。")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(html_doc, encoding="utf-8")


PAGE_TEMPLATE = r'''<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="color-scheme" content="light"><title>__DOC_TITLE__</title>
<style>
:root{--paper:#f5f1e8;--paper2:#ece7db;--ink:#182b3b;--muted:#69747b;--line:#d8d1c4;--accent:#b66b45;--blue:#526d80;--white:#fffdf8;--night:#0f1720;--serif:"Noto Serif SC","Songti SC","STSong","SimSun",serif;--sans:system-ui,-apple-system,"Segoe UI","Microsoft YaHei",sans-serif}
*{box-sizing:border-box}html{scroll-behavior:smooth}body{margin:0;background:var(--paper);color:var(--ink);font-family:var(--sans);line-height:1.75}
.wrap{max-width:1060px;margin:auto;padding:0 28px}
.cover{background:radial-gradient(1100px 620px at 72% -10%,#20374d 0%,var(--night) 55%,#0a1016 100%);color:#f2ede3;min-height:92vh;display:flex;flex-direction:column;justify-content:center;padding:76px 0 56px;position:relative;overflow:hidden}
.cover:after{content:"";position:absolute;right:-140px;top:-140px;width:420px;height:420px;border:1px solid rgba(201,160,122,.28);border-radius:50%;box-shadow:0 0 0 40px rgba(15,23,32,.01),0 0 0 41px rgba(201,160,122,.16),0 0 0 82px rgba(15,23,32,.01),0 0 0 83px rgba(201,160,122,.1)}
.cover .eyebrow{font-size:11px;letter-spacing:.24em;text-transform:uppercase;color:#c9a07a;font-weight:700}
.cover .years{margin-top:18px;font-size:13px;letter-spacing:.34em;color:#8fa1b3}
.cover h1{font:clamp(50px,10vw,100px)/1.14 var(--serif);margin:12px 0 14px;letter-spacing:.05em;color:#f5f1e8;position:relative;z-index:1}
.cover .tagline{font:clamp(20px,2.7vw,30px)/1.65 var(--serif);color:#d8cfc0;max-width:820px;margin:0;opacity:0;filter:blur(12px);animation:tgIn 1.4s ease 1s forwards}
.cover-meta{display:flex;gap:20px;flex-wrap:wrap;margin-top:34px;color:#8fa1b3;font-size:12px}
.cover-meta span{border-left:2px solid #c9a07a;padding-left:9px}
.scroll-cue{margin-top:52px;color:#8fa1b3;font-size:12px;letter-spacing:.28em;animation:cue 2.2s ease-in-out infinite}
.ch{display:inline-block;opacity:0;transform:translateY(.34em);animation:chIn .7s cubic-bezier(.2,.75,.25,1) forwards}
.ch-space{width:.35em}
@keyframes chIn{to{opacity:1;transform:none}}
@keyframes tgIn{to{opacity:1;filter:blur(0)}}
@keyframes cue{0%,100%{transform:translateY(0);opacity:.65}50%{transform:translateY(7px);opacity:1}}
.chapter{padding:84px 0 66px;border-bottom:1px solid var(--line)}
.kicker{font-size:11px;letter-spacing:.22em;text-transform:uppercase;color:var(--accent);font-weight:700}
.chapter h2{font:clamp(28px,4.4vw,46px)/1.25 var(--serif);margin:10px 0 18px;letter-spacing:-.01em}
.lead{font-size:16px;color:#42505b;max-width:780px;margin:0}
.reveal{opacity:0;transform:translateY(26px);transition:opacity .75s ease,transform .75s ease}
.reveal.in{opacity:1;transform:none}
.kw-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px;margin-top:28px}
details.kw{background:var(--white);border:1px solid var(--line)}
details.kw summary{cursor:pointer;list-style:none;display:flex;align-items:baseline;justify-content:space-between;gap:12px;padding:20px 22px}
details.kw summary::-webkit-details-marker{display:none}
details.kw summary b{font:22px var(--serif)}
details.kw summary span{font-size:11px;color:var(--muted);flex:1}
details.kw summary:after{content:"＋";color:var(--accent);font-size:16px}
details.kw[open] summary:after{content:"－"}
details.kw[open]{border-color:var(--accent)}
.kw-body{padding:0 22px 20px}
.kw-body p{margin:0 0 10px;color:#46545e;font-size:14px}
.map-wrap{margin-top:26px;background:var(--white);border:1px solid var(--line);padding:10px}
.mindmap{width:100%;height:auto;display:block}
.mindmap .link{fill:none;stroke:#b9c4cc;stroke-width:1;transition:stroke-dashoffset 1.3s ease}
.mindmap .arc{stroke:var(--accent);stroke-width:1.6;opacity:.75}
.map-wrap.in .link{stroke-dashoffset:0!important}
.mindmap .node{cursor:pointer;opacity:0;transition:opacity .7s ease}
.map-wrap.in .node{opacity:1}
.mindmap .node circle{fill:#eef2f5;stroke:var(--blue);stroke-width:1.5;transition:fill .25s ease}
.mindmap .node:hover circle,.mindmap .node.active circle{fill:var(--accent);stroke:var(--accent)}
.mindmap .node text{font:500 15px var(--serif);fill:var(--ink)}
.mindmap .centre{fill:var(--ink)}
.mindmap .centre-label{fill:#f5f1e8;font:600 15px var(--serif)}
.map-panel{margin-top:14px;background:var(--white);border:1px solid var(--line);border-left:3px solid var(--accent);padding:20px 22px}
.map-panel h3{font:20px var(--serif);margin:0}
.map-panel p{margin:6px 0 0;color:#46545e;font-size:14px}
.mp-head{display:flex;justify-content:space-between;align-items:baseline;gap:10px}
.mp-head span{font-size:11px;color:var(--accent)}
.clash{background:var(--white);border:1px solid var(--line);padding:28px;margin-top:26px}
.clash-title{font:22px var(--serif);margin:0 0 20px;text-align:center}
.clash-grid{display:grid;grid-template-columns:1fr 200px 1fr;gap:18px;align-items:start}
.side{padding:18px;border:1px solid var(--line);background:#faf7f1;transition:opacity .8s ease,transform .8s ease}
.side.left{transform:translateX(-46px);opacity:0}
.side.right{transform:translateX(46px);opacity:0;transition-delay:.18s}
.clash.in .side{transform:none;opacity:1}
.side-tag{display:inline-block;font-size:11px;letter-spacing:.12em;color:var(--accent);border:1px solid var(--accent);padding:2px 8px;margin-bottom:10px}
.side p{font-size:14px;color:#39485a;margin:0}
.spark{opacity:0;transform:scale(.88);transition:opacity .8s ease .45s,transform .8s ease .45s;text-align:center;padding:6px 4px 0}
.clash.in .spark{opacity:1;transform:none}
.spark .bolt{font-size:28px;color:var(--accent)}
.spark p{font:17px/1.8 var(--serif);color:var(--ink);margin:8px 0 0}
.tl{position:relative;padding-left:36px;margin-top:34px}
.tl-line{position:absolute;left:8px;top:0;bottom:0;width:2px;background:var(--line)}
.tl-line i{position:absolute;left:0;top:0;width:100%;height:0;background:var(--accent);transition:height .15s linear}
.tl-item{position:relative;padding:0 0 42px}
.tl-item:before{content:"";position:absolute;left:-33px;top:7px;width:12px;height:12px;border-radius:50%;background:var(--white);border:2px solid var(--accent)}
.tl-year{display:inline-block;font:700 13px var(--sans);background:var(--ink);color:#f2ede8;padding:2px 9px;margin-right:10px;letter-spacing:.12em}
.tl-item time{font-size:12px;color:var(--accent);font-weight:700;letter-spacing:.05em}
.tl-item h3{font:21px var(--serif);margin:5px 0 8px}
.tl-item p{margin:0;color:#46545e;font-size:14px}
.future-grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:16px;margin:30px 0 46px}
.fcard{background:var(--white);border:1px solid var(--line);padding:24px}
.fcard .fn{font:700 12px var(--serif);letter-spacing:.2em;color:var(--accent)}
.fcard h3{font:20px var(--serif);margin:10px 0}
.fcard p{margin:0;color:#46545e;font-size:14px}
.share-wrap{text-align:center;margin:10px 0 30px}
.share-card{max-width:520px;margin:0 auto;background:radial-gradient(620px 420px at 80% 0%,#22384c,#0f1720 72%);color:#f2ede3;padding:46px 38px 40px;border-radius:4px;box-shadow:0 20px 50px rgba(15,23,32,.3);position:relative;overflow:hidden}
.share-card:before{content:"";position:absolute;inset:14px;border:1px solid rgba(201,160,122,.35);pointer-events:none}
.share-card .sc-top{font-size:11px;letter-spacing:.26em;color:#c9a07a}
.share-card .sc-years{margin:16px 0 6px;font-size:12px;letter-spacing:.3em;color:#8fa1b3}
.share-card .sc-label{font:clamp(40px,7vw,58px)/1.15 var(--serif)}
.share-card .sc-tagline{margin-top:12px;font:18px/1.7 var(--serif);color:#d8cfc0}
.share-card .sc-kws{margin-top:24px;display:flex;gap:8px;justify-content:center;flex-wrap:wrap}
.share-card .sc-kws span{border:1px solid rgba(201,160,122,.55);color:#ecdfc9;padding:4px 12px;font-size:12px;border-radius:99px}
.share-card .sc-foot{margin-top:26px;font-size:11px;color:#8fa1b3}
.dl-btn{display:inline-block;margin-top:18px;background:var(--ink);color:#f2ede3;border:0;padding:12px 28px;font-size:13px;letter-spacing:.1em;cursor:pointer}
.dl-btn:hover{background:var(--accent)}
.question-list{columns:2;column-gap:44px;padding-left:22px;margin-top:8px}
.question-list li{break-inside:avoid;padding:0 0 12px 4px}
.appendix{padding:26px 0 70px}
.appendix h2{font:clamp(26px,3.6vw,38px)/1.25 var(--serif);margin:10px 0 22px}
details.acc{border:1px solid var(--line);background:var(--white);margin-bottom:12px}
details.acc summary{cursor:pointer;padding:16px 20px;font:18px var(--serif)}
details.acc[open]{border-color:var(--accent)}
.acc-body{padding:4px 20px 22px}
.metrics{display:grid;grid-template-columns:repeat(4,1fr);gap:1px;background:var(--line);border:1px solid var(--line);margin:10px 0 26px}
.metric{background:var(--white);padding:22px 20px}
.metric b{display:block;font:30px/1.25 var(--serif)}
.metric span{font-size:12px;color:var(--muted)}
.chart-card{background:var(--white);border:1px solid var(--line);padding:20px;margin-bottom:24px}
.chart{width:100%;height:auto;display:block}
.chart-labels{display:flex;justify-content:space-between;color:var(--muted);font-size:10px}
.grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px}
.theme-card,.claim-card,.quote-card,.prose-card{background:var(--white);border:1px solid var(--line);padding:22px}
.prose-card h3,.theme-card h3,.claim-card h3{font:20px/1.4 var(--serif);margin:0 0 12px}
.prose-card p,.theme-card p,.claim-card p{margin:0;color:#46545e;font-size:14px;white-space:pre-wrap}
.theme-top,.claim-head{display:flex;align-items:start;justify-content:space-between;gap:10px}
.theme-top span,.confidence{color:var(--accent);font-size:11px;white-space:nowrap}
.theme-strength{height:4px;background:#e9e3d8;margin-top:18px}
.theme-strength i{display:block;height:100%;background:var(--blue)}
.claim-card{margin-bottom:14px}
.claim-card .caveat{font-size:12px;color:var(--muted);margin:12px 0}
.evidence{margin-top:10px;padding:12px 14px;background:#f6f3ed;border-left:2px solid var(--blue);font-size:12px}
.evidence-meta{display:flex;gap:12px;flex-wrap:wrap;color:var(--muted)}
.evidence-meta b{color:var(--ink)}
.evidence blockquote{margin:7px 0;color:#394b58;font:14px/1.7 var(--serif)}
.evidence small{color:#8a8c88}
.related{color:var(--muted);margin-top:8px}
.missing{color:#a34d3d}
.quote-card{margin-bottom:12px}
.quote-card p{font:18px/1.8 var(--serif);margin:0 0 10px}
.quote-card div{font-size:13px;color:#59656e}
.quote-card small{display:block;margin-top:12px;color:var(--muted)}
.empty{color:var(--muted);font-size:13px;padding:18px;background:var(--white);border:1px dashed var(--line)}
table.caliber{width:100%;border-collapse:collapse;font-size:13px;margin:10px 0 14px}
table.caliber th,table.caliber td{border:1px solid var(--line);padding:10px 12px;text-align:left}
table.caliber th{background:var(--paper2)}
.note{font-size:12px;color:var(--muted)}
.footer{padding:34px 0 60px;color:var(--muted);font-size:11px}
.footer strong{color:var(--ink)}
#progress-bar{position:fixed;top:0;left:0;height:3px;width:0;background:var(--accent);z-index:99}
#chap-nav{position:fixed;right:16px;top:50%;transform:translateY(-50%);display:flex;flex-direction:column;gap:12px;z-index:90}
#chap-nav a{display:flex;align-items:center;justify-content:flex-end;gap:8px;text-decoration:none;color:var(--muted);font-size:11px;letter-spacing:.06em}
#chap-nav a i{display:block;width:9px;height:9px;border-radius:50%;background:var(--line);transition:background .25s ease,transform .25s ease}
#chap-nav a span{opacity:0;transition:opacity .2s ease;white-space:nowrap;background:rgba(255,253,248,.92);padding:2px 8px;border:1px solid var(--line)}
#chap-nav a:hover span,#chap-nav a.active span{opacity:1}
#chap-nav a.active i{background:var(--accent);transform:scale(1.3)}
.guess{margin:26px 0 6px;padding:22px;background:var(--white);border:1px solid var(--line);border-left:3px solid var(--accent)}
.guess-title{font:17px var(--serif);margin:0 0 14px}
.guess-chips{display:flex;flex-wrap:wrap;gap:10px}
.guess-chip{border:1px solid var(--line);background:#faf7f1;color:var(--ink);padding:8px 16px;font-size:14px;cursor:pointer;border-radius:99px;transition:border-color .2s ease,background .2s ease}
.guess-chip:hover{border-color:var(--accent)}
.guess-chip.picked{background:var(--ink);color:#f2ede3;border-color:var(--ink)}
.guess-chip.is-real{border-color:var(--accent);box-shadow:0 0 0 2px rgba(182,107,69,.25)}
.guess-chip.picked.is-real{background:var(--accent);color:#fff}
.guess-chip:disabled{cursor:default;opacity:.9}
.guess-bar{display:flex;align-items:center;gap:14px;margin-top:14px}
.guess-bar span{font-size:12px;color:var(--muted)}
#guess-reveal{border:0;background:var(--accent);color:#fff;padding:8px 20px;font-size:13px;cursor:pointer;letter-spacing:.06em}
#guess-reveal:disabled{background:var(--line);cursor:default}
.guess-result{margin:14px 0 0;font:15px/1.7 var(--serif);color:var(--ink)}
.pool-wrap{margin-top:12px}
.more-ev{border:1px dashed var(--blue);background:transparent;color:var(--blue);padding:6px 14px;font-size:12px;cursor:pointer}
.more-ev:disabled{opacity:.5;cursor:default}
.pool-item{margin-top:8px}
.spark{position:relative}
.spark canvas.fx{position:absolute;left:50%;top:-14px;transform:translateX(-50%);width:220px;height:150px;pointer-events:none}
.sub-head{font:24px var(--serif);margin:42px 0 6px}
.verdict{margin:18px 0 0;text-align:center;font:17px/1.8 var(--serif);color:var(--ink);border-top:1px dashed var(--line);padding-top:16px}
.bolt.vs{font-size:20px;letter-spacing:.12em;color:var(--accent);font-weight:700}
.evo{background:var(--white);border:1px solid var(--line);padding:22px 24px;margin:26px 0 8px}
.evo-head{font:20px var(--serif);margin:0 0 14px}
.evo-row{display:flex;align-items:stretch;gap:12px;flex-wrap:wrap}
.evo-yr{flex:1;min-width:180px;border:1px solid var(--line);padding:14px 16px;background:#faf7f1}
.evo-year{display:inline-block;font-size:11px;letter-spacing:.18em;color:var(--accent);font-weight:700}
.evo-yr b{display:block;font:24px var(--serif);margin:4px 0}
.evo-yr p{margin:0;font-size:13px;color:#46545e}
.evo-arrow{align-self:center;font-size:22px;color:var(--accent)}
.evo-shift{margin:16px 0 0;font:16px/1.8 var(--serif);color:var(--ink)}
.fp-block{margin-top:30px}
.fp-block>h3{font:20px var(--serif);margin:0 0 12px}
.fp-words{list-style:none;padding:0;margin:0;display:flex;flex-direction:column;gap:8px}
.fp-words li{background:var(--white);border:1px solid var(--line);padding:10px 14px;display:flex;align-items:baseline;gap:10px;flex-wrap:wrap}
.fp-words b{font:20px var(--serif)}
.fp-words i{font-style:normal;color:var(--accent);font-size:12px}
.fp-words span{color:var(--muted);font-size:12px}
.cp-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px}
.cp-card{background:var(--white);border:1px solid var(--line);padding:20px 22px}
.cp-head{display:flex;align-items:baseline;justify-content:space-between;gap:10px}
.cp-head b{font:24px var(--serif)}
.cp-head i{font-style:normal;font-size:12px;color:var(--accent);white-space:nowrap}
.cp-card p{margin:8px 0 0;font-size:14px;color:#46545e}
.fp-list{list-style:none;padding:0;margin:0;display:flex;flex-direction:column;gap:8px}
.fp-list li{background:var(--white);border:1px solid var(--line);padding:10px 14px}
.fp-list b{font:16px var(--serif)}
.fp-list span{display:block;color:var(--muted);font-size:12px;margin-top:2px}
.sig-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px}
.sig-card{background:var(--white);border:1px solid var(--line);padding:20px 22px}
.sig-tag{display:inline-block;font-size:11px;letter-spacing:.12em;color:var(--accent);border:1px solid var(--accent);padding:2px 8px}
.sig-reason{margin:10px 0 0;font-size:14px;color:#39485a}
.sn-list{list-style:none;padding:0;margin:12px 0 0}
.sn-list li{display:flex;justify-content:space-between;gap:10px;padding:8px 0;border-top:1px solid var(--line);font-size:13px}
.sn-list li span{color:var(--muted);white-space:nowrap}
.skin-pick{display:flex;gap:8px;justify-content:center;margin:0 0 14px}
.skin-btn{border:1px solid var(--line);background:var(--white);color:var(--ink);padding:7px 18px;font-size:12px;cursor:pointer;letter-spacing:.08em}
.skin-btn.active{border-color:var(--accent);color:var(--accent)}
.share-card.skin-paper{background:linear-gradient(160deg,#fbf8f0,#efe9dc);color:var(--ink);box-shadow:0 14px 34px rgba(24,43,59,.16)}
.share-card.skin-paper:before{border-color:rgba(24,43,59,.22)}
.share-card.skin-paper .sc-top{color:var(--accent)}
.share-card.skin-paper .sc-years{color:var(--muted)}
.share-card.skin-paper .sc-tagline{color:#46545e}
.share-card.skin-paper .sc-kws span{border-color:var(--accent);color:var(--ink)}
.share-card.skin-paper .sc-foot{color:var(--muted)}
.share-card.skin-ticket{background:#fffdf6;color:var(--ink);border:2px dashed rgba(24,43,59,.6);box-shadow:none;border-radius:0}
.share-card.skin-ticket:before{display:none}
.share-card.skin-ticket .sc-top{color:var(--accent);letter-spacing:.34em}
.share-card.skin-ticket .sc-years{color:var(--muted)}
.share-card.skin-ticket .sc-tagline{color:#46545e}
.share-card.skin-ticket .sc-kws span{border-color:var(--ink);color:var(--ink);border-radius:0}
.share-card.skin-ticket .sc-foot{color:var(--muted)}
.bk-cover{display:inline-block;flex:none;width:64px;height:88px;border-radius:2px 4px 4px 2px;background-size:cover;background-position:center;box-shadow:2px 3px 10px rgba(24,43,59,.25);position:relative;overflow:hidden}
.bk-cover.gen{background:linear-gradient(135deg,hsl(var(--h) 30% 44%),hsl(var(--h) 36% 30%))}
.bk-cover.gen b{position:absolute;left:7px;top:7px;writing-mode:vertical-rl;font:600 15px/1.2 var(--serif);color:#f5f1e8;letter-spacing:.06em;max-height:74px;overflow:hidden}
.bk-cover.md{width:52px;height:72px}
.bk-cover.sm{width:34px;height:47px;box-shadow:1px 2px 6px rgba(24,43,59,.22)}
.bk-cover.sm b{font-size:10px;left:4px;top:4px;max-height:40px;letter-spacing:0}
.book-card{display:flex;gap:16px;align-items:flex-start}
.book-info{flex:1;min-width:0}
.book-card h3{font-size:18px}
.side-head{display:flex;align-items:center;gap:10px;margin-bottom:10px}
.side-head .side-tag{margin-bottom:0}
.sn-list li{align-items:center}
.sn-list li b{flex:1}
.ring{width:112px;height:112px;flex:none}
.ring circle{fill:none;stroke-width:10}
.ring .ring-bg{stroke:#e4dfd4}
.ring .ring-fg{stroke:var(--accent);stroke-linecap:round;transform:rotate(-90deg);transform-origin:60px 60px}
.ring text{font:700 26px var(--serif);fill:var(--ink)}
.foot-row{display:flex;gap:24px;align-items:center;flex-wrap:wrap}
.foot-row p{margin:0 0 6px}
.un-books{display:flex;flex-wrap:wrap;gap:12px;margin:8px 0}
.un-book{display:flex;flex-direction:column;align-items:center;gap:5px;width:74px}
.un-book i{font-style:normal;font-size:11px;color:#46545e;text-align:center;line-height:1.35;max-height:2.7em;overflow:hidden}
@media(max-width:1100px){#chap-nav{display:none}}
@media(max-width:820px){
 .wrap{padding:0 18px}
 .cover h1{font-size:clamp(42px,13vw,72px)}
 .kw-grid,.grid,.future-grid,.cp-grid,.sig-grid{grid-template-columns:1fr}
 .clash-grid{grid-template-columns:1fr}
 .side.left{transform:translateX(-30px)}
 .side.right{transform:translateX(30px)}
 .metrics{grid-template-columns:repeat(2,1fr)}
 .question-list{columns:1}
 .chapter{padding:60px 0 48px}
 .map-wrap{overflow-x:auto}
 .mindmap{min-width:620px}
 .evo-row{flex-direction:column}
 .evo-arrow{align-self:center;transform:rotate(90deg)}
}
@media (prefers-reduced-motion: reduce){
 .ch,.tagline,.scroll-cue{animation:none!important;opacity:1!important;filter:none!important;transform:none!important}
 .reveal{opacity:1!important;transform:none!important;transition:none!important}
 .side{opacity:1!important;transform:none!important;transition:none!important}
 .spark{opacity:1!important;transform:none!important;transition:none!important}
 .link{stroke-dashoffset:0!important;transition:none!important}
 .node{opacity:1!important;transition:none!important}
}
@media print{body{background:white}.cover{background:#0f1720;-webkit-print-color-adjust:exact;print-color-adjust:exact}.reveal{opacity:1!important;transform:none!important}}
</style>
</style>
<style>
/* v2 · 电子杂志 × 墨水经典 视觉精修 */
:root{--paper:#f1eee6;--paper2:#e8e3d5;--white:#faf8f1;--ink:#101113;--muted:#71767b;--line:rgba(16,17,19,.14);--accent:#a5592f;--blue:#40596b;--night:#0c0d0f;--serif:"Noto Serif SC","Songti SC","STSong","SimSun",Georgia,serif;--mono:ui-monospace,"Cascadia Code","SF Mono",Consolas,"Courier New",monospace}
body::after{content:"";position:fixed;inset:0;z-index:998;pointer-events:none;opacity:.045;mix-blend-mode:multiply;background-image:url("data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' width='160' height='160'><filter id='n'><feTurbulence type='fractalNoise' baseFrequency='.9' numOctaves='2'/><feColorMatrix values='0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 .9 0'/></filter><rect width='160' height='160' filter='url(%23n)'/></svg>")}
.cover{background:radial-gradient(1050px 580px at 80% -12%,#22242a 0%,#0f1013 55%,#09090b 100%)}
.cover:after{display:none}
.cover .ghost{position:absolute;right:-.03em;bottom:-.16em;font:700 clamp(170px,34vw,400px)/1 var(--serif);letter-spacing:-.04em;color:rgba(242,238,226,.05);pointer-events:none;user-select:none;z-index:0}
.cover .wrap{position:relative;z-index:2}
.cover .eyebrow{display:flex;align-items:center;gap:14px;font-family:var(--mono);letter-spacing:.26em}
.cover .eyebrow:after{content:"";flex:1;max-width:200px;height:1px;background:rgba(201,160,122,.45)}
.cover .years{font-family:var(--mono);letter-spacing:.42em;color:#93999f}
.cover h1{font-weight:600}
.cover .tagline{color:#cbc4b4}
.cover-meta{font-family:var(--mono);font-size:11px;letter-spacing:.12em;color:#8b9198}
.scroll-cue{font-family:var(--mono);letter-spacing:.32em}
.kicker{display:flex;align-items:center;gap:12px;font-family:var(--mono);letter-spacing:.24em;font-weight:600}
.kicker:before{content:"";width:24px;height:1px;background:currentColor;opacity:.55}
.chapter h2{font-weight:600;letter-spacing:.015em}
.chapter h2:after{content:"";display:block;width:56px;height:2px;background:var(--accent);margin-top:18px}
.lead{color:#4a4e52}
.evidence{background:#f3efe4;border-left:2px solid var(--accent)}
.evidence-meta,.theme-top span,.mp-head span,.side-tag,.sig-tag,.fn,.tl-year,.evo-year,.sc-top,.sc-years,.sc-foot,.chart-labels,table.caliber th{font-family:var(--mono);letter-spacing:.16em}
.evidence-meta{font-size:10px;text-transform:uppercase}
.evidence blockquote{color:#2c3034}
.prose-card p,.theme-card p,.claim-card p,.cp-card p,.side p{color:#43474c}
.quote-card p{font-size:19px;color:#26292d}
.tl-item time{font-family:var(--mono);font-size:11px;letter-spacing:.1em}
.tl-year,.evo-year{font-weight:600}
.metric span{font-family:var(--mono);font-size:10px;letter-spacing:.14em;text-transform:uppercase}
.metric b{font-feature-settings:"tnum"}
.guess-title{font-family:var(--serif)}
#guess-reveal,.dl-btn,.skin-btn{font-family:var(--mono);letter-spacing:.16em;font-size:12px}
.more-ev{font-family:var(--mono);letter-spacing:.08em}
#chap-nav a span{font-family:var(--mono);font-size:10px;letter-spacing:.14em}
.mindmap .link{stroke:rgba(16,17,19,.3)}
.mindmap .arc{stroke:var(--accent)}
.mindmap .node circle{fill:#f2efe5;stroke:var(--ink)}
.mindmap .node text{fill:var(--ink)}
details.acc summary{list-style:none;display:flex;justify-content:space-between;align-items:center;gap:12px}
details.acc summary::-webkit-details-marker{display:none}
details.acc summary:after{content:"＋";font-family:var(--mono);font-size:14px;color:var(--accent)}
details.acc[open] summary:after{content:"－"}
.share-card{background:radial-gradient(640px 430px at 80% 0%,#24262b,#0c0d0f 74%)}
.footer{font-family:var(--mono);font-size:10px;letter-spacing:.1em}
.footer strong{letter-spacing:.28em}
table.caliber th{font-size:11px;text-transform:uppercase}
.hbars{display:flex;flex-direction:column;gap:9px;margin:6px 0 4px}
.hbar-row{display:grid;grid-template-columns:150px 1fr 96px;align-items:center;gap:12px}
.hbars.books .hbar-row{grid-template-columns:230px 1fr 96px}
.hbars.cat .hbar-row{grid-template-columns:170px 1fr 130px}
.hbar-label{min-width:0;display:flex;flex-direction:column;gap:1px}
.hbar-label.book{flex-direction:row;align-items:center;gap:10px}
.hbar-label.book>span{min-width:0;display:flex;flex-direction:column;gap:1px}
.hbar-label b{font:600 13px/1.35 var(--serif);color:var(--ink);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.hbar-label em{font-style:normal;font-size:11px;color:var(--muted);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.hbar-track{height:14px;background:var(--paper2);position:relative}
.hbar-track i{position:absolute;left:0;top:0;bottom:0;background:var(--accent);display:block}
.hbar-val{font-family:var(--mono);font-size:11px;color:var(--muted);text-align:right;white-space:nowrap}
.dbar{display:flex;flex-direction:column;gap:8px;margin:10px 0 4px}
.dbar-row{display:grid;grid-template-columns:34px 1fr 170px 1fr 34px;align-items:center;gap:8px}
.dbar-val{font-family:var(--mono);font-size:11px;color:var(--muted);text-align:center}
.dbar-track{height:12px;background:var(--paper2);position:relative}
.dbar-track i{position:absolute;top:0;bottom:0;display:block}
.dbar-track.left i{right:0;background:var(--blue)}
.dbar-track.right i{left:0;background:var(--accent)}
.dbar-label{display:flex;align-items:center;gap:8px;justify-content:center;min-width:0}
.dbar-label b{font:600 13px var(--serif);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.sn-legend{display:flex;justify-content:space-between;gap:10px;font-family:var(--mono);font-size:10px;letter-spacing:.12em;color:var(--muted);margin:0 0 4px}
.m-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:16px 20px;margin:6px 0 10px}
.m-panel{border:1px solid var(--line);padding:14px 14px 8px;background:var(--white)}
.m-head{display:flex;align-items:baseline;justify-content:space-between;margin-bottom:4px}
.m-head b{font:600 20px var(--serif);color:var(--ink)}
.m-head span{font-family:var(--mono);font-size:10px;letter-spacing:.14em;color:var(--muted)}
.m-panel svg{width:100%;height:auto;display:block}
@media(max-width:820px){
 .hbar-row,.hbars.books .hbar-row,.hbars.cat .hbar-row{grid-template-columns:1fr 84px}
 .hbar-label{grid-column:1 / -1}
 .dbar-row{grid-template-columns:26px 1fr 96px 1fr 26px}
 .dbar-label b{font-size:11px}
 .m-grid{grid-template-columns:1fr}
}
@media print{body::after{display:none}}
</style>
<style>__COVER_CSS__</style>
<noscript><style>.reveal{opacity:1!important;transform:none!important}.side{opacity:1!important;transform:none!important}.spark{opacity:1!important;transform:none!important}.ch,.tagline{animation:none!important;opacity:1!important;filter:none!important;transform:none!important}.link{stroke-dashoffset:0!important}.node{opacity:1!important}.map-panel[hidden]{display:block!important}.tl-line i{height:100%!important}.scroll-cue{animation:none!important}</style></noscript>
</head><body>
<div id="progress-bar"></div>
<header class="cover" id="s-cover"><div class="ghost" aria-hidden="true">__GHOST_YEAR__</div><div class="wrap">
<div class="eyebrow">01 / 人格揭晓 · WEREAD INSIGHT</div>
<div class="years">__COVER_YEARS__</div>
<h1 aria-label="__COVER_LABEL_PLAIN__">__COVER_LABEL__</h1>
<p class="tagline">__COVER_TAGLINE__</p>
<div class="cover-meta">__COVER_META__</div>
<div class="scroll-cue">向下滚动 · 揭晓你的阅读人格 ↓</div>
</div></header>
<main class="wrap">
__KW_SECTION__
__MAP_SECTION__
__CLASH_SECTION__
__TIME_SECTION__
__VOICE_SECTION__
__FUTURE_SECTION__
<section class="chapter appendix" id="s-appendix"><div class="kicker">附录 / APPENDIX</div><h2>数据、证据与方法</h2>
__APPENDIX_DETAILS__
</section>
</main>
<footer class="footer"><div class="wrap"><strong>WEREAD INSIGHT</strong> · 本地生成的个人阅读人格档案。所有统计均来自本次可访问的微信读书接口数据；分析结论不等同于人格或心理诊断。</div></footer>
__NAV__
<script>
const REDUCE=window.matchMedia&&window.matchMedia('(prefers-reduced-motion: reduce)').matches;
const CARD=__CARD_JSON__;
(function(){
  const reveals=document.querySelectorAll('.reveal');
  if(REDUCE||!('IntersectionObserver' in window)){reveals.forEach(function(el){el.classList.add('in');});return;}
  const io=new IntersectionObserver(function(es){es.forEach(function(e){if(e.isIntersecting){e.target.classList.add('in');io.unobserve(e.target);}});},{threshold:.16});
  reveals.forEach(function(el){io.observe(el);});
})();
(function(){
  const nodes=document.querySelectorAll('.node');
  const panels=document.querySelectorAll('.map-panel');
  nodes.forEach(function(g){
    function open(){
      const i=g.getAttribute('data-i');
      const panel=document.getElementById('mp-'+i);
      if(!panel)return;
      const wasOpen=!panel.hidden;
      panels.forEach(function(p){p.hidden=true;});
      nodes.forEach(function(n){n.classList.remove('active');});
      if(!wasOpen){panel.hidden=false;g.classList.add('active');}
    }
    g.addEventListener('click',open);
    g.addEventListener('keydown',function(e){if(e.key==='Enter'||e.key===' '){e.preventDefault();open();}});
  });
})();
(function(){
  const tl=document.getElementById('timeline'),fill=document.getElementById('tl-fill');
  if(!tl||!fill)return;
  if(REDUCE){fill.style.height='100%';return;}
  let raf=false;
  function upd(){
    const r=tl.getBoundingClientRect(),vh=window.innerHeight||800;
    const passed=Math.min(Math.max(vh*.72-r.top,0),r.height);
    fill.style.height=(r.height?Math.round(passed/r.height*100):0)+'%';
  }
  window.addEventListener('scroll',function(){if(!raf){raf=true;requestAnimationFrame(function(){upd();raf=false;});}},{passive:true});
  upd();
})();
(function(){
  document.querySelectorAll('[data-count]').forEach(function(el){
    const target=parseInt(el.getAttribute('data-count'),10)||0;
    if(REDUCE){el.textContent=String(target);return;}
    let done=false;
    function run(){
      if(done)return;done=true;
      const t0=performance.now(),dur=900;
      function step(now){
        const k=Math.min(1,(now-t0)/dur);
        el.textContent=String(Math.round(target*(1-Math.pow(1-k,3))));
        if(k<1)requestAnimationFrame(step);
      }
      requestAnimationFrame(step);
    }
    if('IntersectionObserver' in window){
      const o=new IntersectionObserver(function(es){es.forEach(function(e){if(e.isIntersecting){run();o.disconnect();}});},{threshold:.4});
      o.observe(el);
    }else run();
  });
})();
(function(){
  const btn=document.getElementById('dl-card');
  const card=document.getElementById('share-card');
  if(!btn||!CARD)return;
  let skin='night';
  const skinBtns=[].slice.call(document.querySelectorAll('.skin-btn'));
  skinBtns.forEach(function(b){
    b.addEventListener('click',function(){
      skin=b.getAttribute('data-skin')||'night';
      skinBtns.forEach(function(x){x.classList.toggle('active',x===b);});
      if(card){card.classList.remove('skin-night','skin-paper','skin-ticket');card.classList.add('skin-'+skin);}
    });
  });
  btn.addEventListener('click',function(){
    const c=document.createElement('canvas');c.width=1080;c.height=1350;
    const g=c.getContext('2d');
    const dark=skin==='night';
    const grad=g.createLinearGradient(0,0,1080,1350);
    grad.addColorStop(0,dark?'#1c3145':'#f7f3ea');
    grad.addColorStop(dark?0.55:1,dark?'#0f1720':'#efe9dc');
    if(dark)grad.addColorStop(1,'#0b1117');
    g.fillStyle=grad;g.fillRect(0,0,1080,1350);
    if(skin==='ticket'){g.setLineDash([20,14]);g.strokeStyle='rgba(24,43,59,.55)';g.lineWidth=4;g.strokeRect(40,40,1000,1270);g.setLineDash([]);}
    else{g.strokeStyle=dark?'rgba(242,237,227,.22)':'rgba(24,43,59,.2)';g.lineWidth=2;g.strokeRect(40,40,1000,1270);}
    const ink=dark?'#f2ede3':'#182b3b';
    const sub=dark?'rgba(242,237,227,.55)':'rgba(24,43,59,.5)';
    const accent=dark?'#c9a07a':'#b66b45';
    g.textAlign='center';g.textBaseline='middle';
    const serif='"Noto Serif SC","Songti SC","SimSun",serif';
    const sans='system-ui,-apple-system,"Segoe UI","Microsoft YaHei",sans-serif';
    g.fillStyle=accent;g.font='500 30px '+sans;g.fillText('WEREAD INSIGHT · 年度阅读人格',540,150);
    g.fillStyle=sub;g.font='26px '+sans;g.fillText(CARD.years,540,215);
    g.fillStyle=ink;g.font='700 132px '+serif;g.fillText(CARD.label,540,520,940);
    g.fillStyle=accent;g.font='46px '+serif;g.fillText(CARD.tagline,540,650,920);
    g.fillStyle=dark?'rgba(242,237,227,.82)':'rgba(24,43,59,.8)';g.font='36px '+sans;
    (CARD.kws||[]).forEach(function(k,i){g.fillText('◆  '+k,540,810+i*70);});
    g.fillStyle=sub;g.font='26px '+sans;g.fillText(CARD.foot,540,1240);
    const a=document.createElement('a');
    a.download='阅读人格_'+skin+'_'+CARD.label+'.png';
    a.href=c.toDataURL('image/png');
    document.body.appendChild(a);a.click();a.remove();
  });
})();
(function(){
  const box=document.getElementById('guess');
  if(!box)return;
  const chips=[].slice.call(box.querySelectorAll('.guess-chip'));
  const total=parseInt(box.getAttribute('data-total'),10)||0;
  const countEl=document.getElementById('guess-count');
  const rev=document.getElementById('guess-reveal');
  const result=document.getElementById('guess-result');
  function picked(){return chips.filter(function(c){return c.classList.contains('picked');});}
  chips.forEach(function(ch){
    ch.addEventListener('click',function(){
      if(box.classList.contains('revealed'))return;
      ch.classList.toggle('picked');
      let p=picked();
      if(p.length>total){p[0].classList.remove('picked');p=picked();}
      countEl.textContent='已选 '+p.length+' / '+total;
      rev.disabled=p.length===0;
    });
  });
  rev.addEventListener('click',function(){
    box.classList.add('revealed');
    let hit=0;
    chips.forEach(function(ch){
      const real=ch.getAttribute('data-real')==='1';
      ch.disabled=true;
      if(real)ch.classList.add('is-real');
      if(real&&ch.classList.contains('picked'))hit++;
    });
    const reals=chips.filter(function(c){return c.getAttribute('data-real')==='1';}).map(function(c){return c.textContent;});
    result.hidden=false;
    result.textContent='猜中 '+hit+' / '+total+'。真正的关键词是：'+reals.join('、')+'。往下看它们从哪来。';
    countEl.textContent='已揭晓';
    rev.disabled=true;
  });
})();
(function(){
  document.querySelectorAll('.more-ev').forEach(function(btn){
    btn.addEventListener('click',function(){
      const pool=document.getElementById(btn.getAttribute('data-pool'));
      if(!pool)return;
      const hidden=[].slice.call(pool.querySelectorAll('.pool-item[hidden]'));
      if(!hidden.length){btn.disabled=true;btn.textContent='已抽完';return;}
      const pick=hidden[Math.floor(Math.random()*hidden.length)];
      pick.hidden=false;
      if(!pool.querySelector('.pool-item[hidden]')){btn.disabled=true;btn.textContent='已抽完';}
    });
  });
})();
(function(){
  const clashes=[].slice.call(document.querySelectorAll('.clash'));
  if(!clashes.length||REDUCE||!('IntersectionObserver' in window))return;
  function burst(cv){
    if(!cv||!cv.getContext)return;
    const g=cv.getContext('2d'),w=cv.width,h=cv.height;
    const parts=[];
    for(let i=0;i<44;i++){
      const a=Math.random()*Math.PI*2,sp=1.2+Math.random()*3.4;
      parts.push({x:w/2,y:h*0.42,vx:Math.cos(a)*sp,vy:Math.sin(a)*sp-0.6,life:1,r:1+Math.random()*2.2});
    }
    let t=0;
    (function step(){
      g.clearRect(0,0,w,h);t++;let alive=false;
      parts.forEach(function(p){
        p.x+=p.vx;p.y+=p.vy;p.vy+=0.025;p.life-=0.017;
        if(p.life>0){alive=true;g.globalAlpha=Math.max(0,p.life);g.fillStyle=p.life>0.55?'#b66b45':'#e6c79c';g.beginPath();g.arc(p.x,p.y,p.r,0,7);g.fill();}
      });
      g.globalAlpha=1;
      if(alive&&t<130)requestAnimationFrame(step);else g.clearRect(0,0,w,h);
    })();
  }
  const o=new IntersectionObserver(function(es){
    es.forEach(function(e){
      if(e.isIntersecting){burst(e.target.querySelector('canvas.fx'));o.unobserve(e.target);}
    });
  },{threshold:.4});
  clashes.forEach(function(c){o.observe(c);});
})();
(function(){
  const bar=document.getElementById('progress-bar');
  if(!bar)return;
  let raf=false;
  function upd(){
    const h=document.documentElement;
    const max=h.scrollHeight-h.clientHeight;
    bar.style.width=(max>0?Math.min(100,(h.scrollTop||document.body.scrollTop)/max*100):0)+'%';
  }
  window.addEventListener('scroll',function(){if(!raf){raf=true;requestAnimationFrame(function(){upd();raf=false;});}},{passive:true});
  upd();
})();
(function(){
  const nav=document.getElementById('chap-nav');
  if(!nav||!('IntersectionObserver' in window))return;
  const links=[].slice.call(nav.querySelectorAll('a'));
  const secs=links.map(function(a){return document.getElementById(a.getAttribute('data-target'));}).filter(Boolean);
  const o=new IntersectionObserver(function(es){
    es.forEach(function(e){
      if(e.isIntersecting){
        links.forEach(function(a){a.classList.toggle('active',a.getAttribute('data-target')===e.target.id);});
      }
    });
  },{rootMargin:'-35% 0px -55% 0px'});
  secs.forEach(function(s){o.observe(s);});
})();
</script></body></html>'''


def main() -> int:
    parser = argparse.ArgumentParser(description="生成互动式微信读书年度阅读人格 HTML")
    parser.add_argument("--collection", required=True)
    parser.add_argument("--analysis", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    collection = load_json(Path(args.collection))
    analysis = load_json(Path(args.analysis))
    if not isinstance(collection, dict) or not isinstance(analysis, dict):
        raise SystemExit("collection.json 和 analysis.json 顶层必须是 JSON 对象")
    build(collection, analysis, Path(args.output))
    print(f"HTML 已生成：{Path(args.output).resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
