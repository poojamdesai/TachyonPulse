// Same-origin relative paths are proxied to the local FastAPI application.
export async function api(path, options = {}, request = fetch) {
  const response = await request('/api' + path, options);
  if (!response.ok) throw new Error(`API request failed (${response.status})`);
  return response.json();
}

export function makeBenchmark(requests, concurrency, blockingMs) {
  const values = [Number(requests), Number(concurrency), Number(blockingMs)];
  const [r, c, b] = values;
  if (!Number.isInteger(r) || r < 1 || r > 500 ||
      !Number.isInteger(c) || c < 1 || c > Math.min(r, 100) ||
      !Number.isFinite(b) || b < 0 || b > 500) {
    throw new Error('Use 1–500 requests, 1–100 concurrency (not above requests), and 0–500 ms delay.');
  }
  return { requests: r, concurrency: c, blocking_ms: b, profile: true, label: 'Member 4 benchmark' };
}

export function flameRows(root) {
  if (!root || !(root.value > 0)) return [];
  const rows = [];
  function visit(node, x, width, depth, key) {
    if (!(node.value > 0) || width <= 0) return;
    (rows[depth] ??= []).push({ node, x, width, key });
    let position = x;
    for (const [index, child] of (node.children ?? []).entries()) {
      const childWidth = width * Math.max(0, child.value) / node.value;
      visit(child, position, childWidth, depth + 1, key + '-' + index);
      position += childWidth;
    }
  }
  visit(root, 0, 100, 0, 'root');
  return rows;
}
