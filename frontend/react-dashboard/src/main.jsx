import React, { useEffect, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { api, flameRows, makeBenchmark } from './logic.mjs';
import './style.css';

function Metric({ label, value, unit = '' }) {
  return <article className="metric"><span>{label}</span><strong>{value ?? '—'} {value == null ? '' : unit}</strong></article>;
}
function Flamegraph({ tree }) {
  const [focus, setFocus] = useState(null);
  useEffect(() => setFocus(null), [tree]);
  const rows = flameRows(focus ?? tree);
  if (!rows.length) return <p className="muted">No stack samples available. Run a profiled benchmark or choose a snapshot.</p>;
  return <><div className="flame-controls"><p className="muted">Width represents inclusive sample count. Click a frame to zoom.</p><button onClick={() => setFocus(null)} disabled={!focus}>Reset zoom</button></div>
    <div className="flame" aria-label="Sample-based flamegraph">
      {rows.map((row, depth) => <div className="flame-row" key={depth}>{row.map(({node,x,width,key}) =>
        <button className="frame" key={key} style={{left:x+'%', width:width+'%', backgroundColor:`hsl(${18+(depth*11)%34} 80% ${65-depth%3*6}%)`}}
          title={node.name + ': ' + node.value + ' inclusive / ' + node.self_value + ' self samples'}
          aria-label={node.name + ', ' + node.value + ' samples'} onClick={() => setFocus(node)}>{node.name}</button>)}</div>)}
    </div></>;
}

function App() {
  const [metrics,setMetrics] = useState(null);
  const [snapshots,setSnapshots] = useState([]);
  const [connected,setConnected] = useState(false);
  const [updated,setUpdated] = useState('');
  const [selection,setSelection] = useState('');
  const [tree,setTree] = useState(null);
  const [busy,setBusy] = useState(false);
  const [message,setMessage] = useState('');
  const [error,setError] = useState('');
  const [graphError,setGraphError] = useState('');
  const [requests,setRequests] = useState('20');
  const [concurrency,setConcurrency] = useState('5');
  const [delay,setDelay] = useState('30');

  useEffect(() => {
    let active = true;
    let timer;
    async function poll() {
      try {
        const [stats, profiles] = await Promise.all([api('/diagnostics/event-loop'),api('/snapshots')]);
        if (active) { setMetrics(stats); setSnapshots(profiles); setConnected(true); setUpdated(new Date().toLocaleTimeString()); }
      } catch { if (active) setConnected(false); }
      finally { if (active) timer = setTimeout(poll,2000); }
    }
    poll();
    return () => { active = false; clearTimeout(timer); };
  }, []);

  useEffect(() => {
    let active = true;
    setTree(null); setGraphError('');
    if (selection) api('/snapshots/'+encodeURIComponent(selection)+'/flamegraph')
      .then(data => { if(active) setTree(data); })
      .catch(e => { if(active) setGraphError(e.message); });
    return () => { active = false; };
  }, [selection]);

  async function run(action) {
    setBusy(true); setError(''); setMessage('');
    try {
      if (action === 'benchmark') {
        const body = makeBenchmark(requests, concurrency, delay);
        const result = await api('/benchmark',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
        setMessage(`Benchmark complete · ${result.requests} requests · ${result.requests_per_second.toFixed(1)} req/s · p99 ${result.p99_ms.toFixed(1)} ms`);
        if (result.snapshot) setSelection(result.snapshot.id);
      } else {
        const result = await api(action === 'cpu' ? '/cpu-spike?duration_ms=80' : '/block?blocking_ms=80');
        setMessage(`${action === 'cpu' ? 'CPU spike' : 'Blocking workload'} complete · ${result.elapsed_ms.toFixed(1)} ms elapsed`);
      }
      setSnapshots(await api('/snapshots'));
    } catch (e) { setError(e.message); }
    finally { setBusy(false); }
  }

  const selected = snapshots.find(s => s.id === selection);
  return <main>
    <header><div><div className="eyebrow">TACHYONPULSE</div><h1>Performance monitor</h1><p>Async Python profiling and workload diagnostics</p></div><div className={'status '+(connected?'online':'offline')}>{connected?'● Connected':'● Disconnected'}<small>{updated ? 'Last update '+updated : 'Waiting for local API'}</small></div></header>
    {!connected && <div className="notice">Live API unavailable. Start FastAPI on port 8000. Any displayed values are from the last successful refresh.</div>}
    <section className="metrics"><Metric label="Event-loop stalls" value={metrics?.event_count}/><Metric label="Last blocker" value={metrics?.last_blocker_ms?.toFixed(1)} unit="ms"/><Metric label="Maximum blocker" value={metrics?.max_blocker_ms?.toFixed(1)} unit="ms"/><Metric label="Stored snapshots" value={updated ? snapshots.length : null}/></section>
    <div className="columns">
      <section className="panel"><h2>Workload simulator</h2><p>Trigger controlled local tests against the existing Python backend.</p>
        <div className="actions"><button disabled={busy} onClick={()=>run('cpu')}>CPU spike · 80 ms</button><button disabled={busy} onClick={()=>run('block')}>Blocking workload · 80 ms</button></div>
        <h3>Profiled benchmark</h3><div className="inputs">
        <label>Requests<input type="number" min="1" max="500" value={requests} onChange={e=>setRequests(e.target.value)}/></label>
        <label>Concurrency<input type="number" min="1" max="100" value={concurrency} onChange={e=>setConcurrency(e.target.value)}/></label>
        <label>Blocking (ms)<input type="number" min="0" max="500" value={delay} onChange={e=>setDelay(e.target.value)}/></label></div>
        <button className="primary" disabled={busy} onClick={()=>run('benchmark')}>{busy?'Running…':'Run profiled benchmark'}</button>
        {message && <p role="status" className="success">{message}</p>}{error && <p role="alert" className="error">{error}</p>}
      </section>
      <section className="panel"><h2>Recent stalls</h2><p>Latest captured event-loop delays.</p>
        {metrics?.recent_events?.length ? <ul className="events">{[...metrics.recent_events].reverse().slice(0,5).map((e,i)=><li key={i}><span>{typeof e.top_frame==='string'?e.top_frame:'Event-loop stall'}</span><strong>{Number(e.lag_ms).toFixed(1)} ms</strong></li>)}</ul>:<p className="muted">No stall events recorded.</p>}
      </section>
    </div>
    <section className="panel"><h2>Flamegraph</h2><p>Inspect recorded stack samples from a real backend snapshot.</p>
      <label>Profile snapshot<select value={selection} onChange={e=>setSelection(e.target.value)}><option value="">Select a snapshot</option>{snapshots.map(s=><option key={s.id} value={s.id}>{s.label} · {s.sample_count} samples ({s.source})</option>)}</select></label>
      {selected && <p className="muted">Source: {selected.source} · {selected.sample_count} samples</p>}
      {graphError ? <p role="alert" className="error">{graphError}</p> : selection && !tree ? <p className="muted">Loading profile...</p> : <Flamegraph tree={tree}/>}
    </section>
    <footer>Local development dashboard · Telemetry refreshes every 2 seconds</footer>
  </main>;
}
createRoot(document.getElementById('root')).render(<App/>);
