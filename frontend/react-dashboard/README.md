# Member 4 — Frontend & Testing

React review dashboard, using the existing FastAPI endpoints:
- Polls /diagnostics/event-loop and /snapshots every two seconds.
- Triggers /cpu-spike, /block and /benchmark (profile enabled).
- Displays flamegraph from /snapshots/{id}/flamegraph, with hover details and click-to-zoom.
- Displays errors and labels snapshot sources. The metrics are event-loop data, not system CPU or memory percentages.

From repository root start the backend: `python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000`.
From this folder: `npm install`, `npm test`, `npm run build`, `npm run dev`.
Open http://127.0.0.1:5173.

The Vite development proxy routes /api to localhost:8000. This is a local review application; deployment is not configured.
Existing frontend and backend files are intentionally unchanged.

Manual review: confirm connection, run both workload controls, run a profiled benchmark, inspect flamegraph and click to zoom/reset, stop backend and confirm disconnect handling. Record actual results after execution.
