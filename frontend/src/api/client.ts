export class ApiError extends Error {
  constructor(public status: number, public traceId: string | null) { super(`HTTP ${status}`); }
}
export function apiUrl(path: string): string {
  const base = (import.meta.env.VITE_API_BASE_URL || '').replace(/\/$/, '');
  return base + path;
}
export async function api<T>(path: string, payload?: unknown, method = 'GET', token = ''): Promise<T> {
  const response = await fetch(apiUrl(`/api/v1${path}`), {method, headers:{...(payload !== undefined ? {'Content-Type':'application/json'} : {}), ...(token ? {Authorization:`Bearer ${token}`} : {})}, ...(payload !== undefined ? {body:JSON.stringify(payload)} : {})});
  if (!response.ok) throw new ApiError(response.status,response.headers.get('x-trace-id'));
  return await response.json() as T;
}
