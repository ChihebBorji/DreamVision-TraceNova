import { ApiError, apiUrl } from '../api/client';
type Kind = 'API_ERROR' | 'NETWORK_ERROR' | 'JS_ERROR' | 'UNHANDLED_REJECTION';
export async function report(kind: Kind, trace_id: string | null = null): Promise<void> {
  if (!import.meta.env.DEV && import.meta.env.VITE_BROWSER_COLLECTOR !== "1") return;
  try {
    const response = await fetch(apiUrl('/api/v1/telemetry/browser'),{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({kind,trace_id})});
    if (!response.ok) console.warn('TraceNova collector unavailable:',response.status);
  } catch { console.warn('TraceNova collector unreachable'); }
}
export function reportApiError(error: unknown): Promise<void> {
  if (error instanceof ApiError && error.traceId) return report('API_ERROR',error.traceId);
  if (error instanceof TypeError) return report('NETWORK_ERROR');
  return Promise.resolve();
}
export function installBrowserCollector() {
  if (!import.meta.env.DEV && import.meta.env.VITE_BROWSER_COLLECTOR !== "1") return;
  window.addEventListener('error',()=>{void report('JS_ERROR');});
  window.addEventListener('unhandledrejection',()=>{void report('UNHANDLED_REJECTION');});
}
