"""Self-contained HTML performance report generator for TachyonPulse snapshots."""

from __future__ import annotations

import html
import json
from datetime import datetime, timezone
from typing import Any

from backend.app.analyzer.snapshot import ProfileSnapshot


def build_html_report(
    snapshot: ProfileSnapshot,
    hotspots_summary: dict[str, Any],
    flamegraph_tree: dict[str, Any],
) -> str:
    """Render a standalone, interactive HTML performance report for a snapshot."""
    escaped_label = html.escape(snapshot.label)
    escaped_id = html.escape(snapshot.id)
    escaped_source = html.escape(snapshot.source)
    created_iso = datetime.fromtimestamp(
        snapshot.created_at, tz=timezone.utc
    ).strftime("%Y-%m-%d %H:%M:%S UTC")
    duration_text = (
        f"{snapshot.duration_ms:.1f} ms"
        if snapshot.duration_ms is not None
        else "N/A"
    )
    interval_text = (
        f"{snapshot.sampling_interval_ms:.1f} ms"
        if snapshot.sampling_interval_ms is not None
        else "N/A"
    )

    hotspots = hotspots_summary.get("hotspots", [])
    hotspot_rows = "\n".join(
        (
            "<tr>"
            f"<td><code>{html.escape(str(item['frame']))}</code></td>"
            f"<td>{item['self_count']}</td>"
            f"<td>{item['self_pct']:.1f}%</td>"
            f"<td>{item['total_count']}</td>"
            f"<td>{item['total_pct']:.1f}%</td>"
            "</tr>"
        )
        for item in hotspots
    )
    if not hotspot_rows:
        hotspot_rows = '<tr><td colspan="5">No stack samples recorded.</td></tr>'

    # Escape '</' to prevent premature </script> termination inside embedded JSON.
    tree_json = json.dumps(flamegraph_tree).replace("</", "<\\/")

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>TachyonPulse Report — {escaped_label}</title>
  <style>
    :root {{
      color-scheme: dark;
      --bg: #0b1020;
      --panel: #131a2e;
      --border: #253052;
      --text: #e6ecff;
      --muted: #94a3b8;
      --accent: #38bdf8;
      --hot: #f97316;
    }}
    body {{
      margin: 0;
      padding: 24px;
      font-family: ui-sans-serif, system-ui, -apple-system, Segoe UI, Roboto, sans-serif;
      background: var(--bg);
      color: var(--text);
    }}
    .container {{ max-width: 1120px; margin: 0 auto; }}
    .card {{
      background: var(--panel);
      border: 1px solid var(--border);
      border-radius: 10px;
      padding: 18px 20px;
      margin-bottom: 18px;
    }}
    h1, h2 {{ margin: 0 0 12px 0; font-weight: 600; }}
    .meta {{
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(170px, 1fr));
      gap: 12px;
      font-size: 14px;
    }}
    .meta-item span {{ display: block; color: var(--muted); font-size: 12px; }}
    input[type="search"] {{
      width: 100%;
      max-width: 360px;
      padding: 8px 12px;
      border-radius: 6px;
      border: 1px solid var(--border);
      background: #0d1426;
      color: var(--text);
      margin-bottom: 12px;
    }}
    table {{ width: 100%; border-collapse: collapse; font-size: 13px; }}
    th, td {{
      text-align: left;
      padding: 8px 10px;
      border-bottom: 1px solid var(--border);
    }}
    th {{ color: var(--muted); font-weight: 600; }}
    .fg-row {{ position: relative; height: 22px; margin-bottom: 2px; }}
    .fg-bar {{
      position: absolute;
      height: 20px;
      line-height: 20px;
      font-size: 11px;
      padding: 0 4px;
      overflow: hidden;
      text-overflow: ellipsis;
      white-space: nowrap;
      border-radius: 3px;
      color: #0b1020;
      font-weight: 600;
      box-sizing: border-box;
      border: 1px solid rgba(11, 16, 32, 0.35);
    }}
    .fg-bar.dim {{ opacity: 0.25; }}
    .fg-bar.match {{ outline: 2px solid #ffffff; }}
  </style>
</head>
<body>
  <div class="container">
    <div class="card">
      <h1>TachyonPulse Performance Report: {escaped_label}</h1>
      <div class="meta">
        <div class="meta-item"><span>Snapshot ID</span><code>{escaped_id}</code></div>
        <div class="meta-item"><span>Source</span>{escaped_source}</div>
        <div class="meta-item"><span>Samples</span>{snapshot.sample_count}</div>
        <div class="meta-item"><span>Duration</span>{duration_text}</div>
        <div class="meta-item"><span>Sampling Interval</span>{interval_text}</div>
        <div class="meta-item"><span>Created</span>{created_iso}</div>
      </div>
    </div>

    <div class="card">
      <h2>Flamegraph</h2>
      <input id="search" type="search" placeholder="Filter frames (e.g. _decode_payload, sleep)..." />
      <div id="flamegraph"></div>
    </div>

    <div class="card">
      <h2>Top Hotspots</h2>
      <table>
        <thead>
          <tr>
            <th>Frame</th>
            <th>Self Samples</th>
            <th>Self %</th>
            <th>Total Samples</th>
            <th>Total %</th>
          </tr>
        </thead>
        <tbody>
          {hotspot_rows}
        </tbody>
      </table>
    </div>
  </div>

  <script>
    const TREE = {tree_json};
    const fgContainer = document.getElementById("flamegraph");
    const searchInput = document.getElementById("search");

    function colorFor(name) {{
      let hash = 0;
      for (let i = 0; i < name.length; i++) {{
        hash = ((hash << 5) - hash + name.charCodeAt(i)) | 0;
      }}
      const hue = 15 + (Math.abs(hash) % 35);
      return `hsl(${{hue}}, 88%, 62%)`;
    }}

    function renderFlamegraph(query) {{
      fgContainer.innerHTML = "";
      const total = TREE.value || 1;
      const levels = [];
      function walk(node, depth, offset) {{
        if (!levels[depth]) levels[depth] = [];
        levels[depth].push({{ node, offset }});
        let childOffset = offset;
        for (const child of node.children || []) {{
          walk(child, depth + 1, childOffset);
          childOffset += child.value;
        }}
      }}
      walk(TREE, 0, 0);
      const q = (query || "").trim().toLowerCase();
      for (let depth = levels.length - 1; depth >= 0; depth--) {{
        const row = document.createElement("div");
        row.className = "fg-row";
        for (const item of levels[depth]) {{
          const widthPct = (item.node.value / total) * 100;
          if (widthPct < 0.25) continue;
          const bar = document.createElement("div");
          bar.className = "fg-bar";
          if (q) {{
            bar.classList.add(item.node.name.toLowerCase().includes(q) ? "match" : "dim");
          }}
          bar.style.left = `${{(item.offset / total) * 100}}%`;
          bar.style.width = `${{widthPct}}%`;
          bar.style.background = colorFor(item.node.name);
          bar.title = `${{item.node.name}} (${{item.node.value}} samples, self ${{item.node.self_value}})`;
          bar.textContent = item.node.name;
          row.appendChild(bar);
        }}
        fgContainer.appendChild(row);
      }}
    }}

    searchInput.addEventListener("input", (e) => renderFlamegraph(e.target.value));
    renderFlamegraph("");
  </script>
</body>
</html>
"""
