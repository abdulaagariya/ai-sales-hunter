import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "./api";

/** Load data with loading / error state. `deps` re-run the loader. */
export function useApi(loader, deps = []) {
  const [state, setState] = useState({ data: null, error: null, loading: true });
  const seq = useRef(0);
  const run = useCallback(async () => {
    const id = ++seq.current;
    setState((s) => ({ ...s, loading: true, error: null }));
    try {
      const data = await loader();
      if (id === seq.current) setState({ data, error: null, loading: false });
    } catch (error) {
      if (id === seq.current && error.name !== "AbortError") {
        setState({ data: null, error, loading: false });
      }
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);
  useEffect(() => { run(); }, [run]);
  return { ...state, reload: run };
}

/** Poll a background job (/api/discovery/jobs/:id) until it is done or failed. */
export function useJob(jobId, onFinish) {
  const [job, setJob] = useState(null);
  const finished = useRef(onFinish);
  finished.current = onFinish;
  useEffect(() => {
    if (!jobId) { setJob(null); return undefined; }
    let stop = false;
    let timer;
    const tick = async () => {
      try {
        const j = await api(`/api/discovery/jobs/${jobId}`);
        if (stop) return;
        setJob(j);
        if (j.status === "done" || j.status === "failed") {
          finished.current?.(j);
          return;
        }
      } catch (e) {
        if (stop) return;
        setJob({ status: "failed", error: e.message });
        return;
      }
      timer = setTimeout(tick, 1200);
    };
    tick();
    return () => { stop = true; clearTimeout(timer); };
  }, [jobId]);
  return job;
}

/** Run an async action with a busy flag and error message. */
export function useAction() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const run = useCallback(async (fn) => {
    setBusy(true);
    setError(null);
    try {
      return await fn();
    } catch (e) {
      setError(e.message || String(e));
      return undefined;
    } finally {
      setBusy(false);
    }
  }, []);
  return { busy, error, run, setError };
}
