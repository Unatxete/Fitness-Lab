// Cliente de la API del núcleo (mismo origen: /api/v1). La clave se guarda solo en
// sessionStorage: se borra al cerrar la pestaña y nunca va en una URL.

const KEY = 'fitlab_api_key';
export const getKey = () => sessionStorage.getItem(KEY);
export const setKey = (k) => sessionStorage.setItem(KEY, k);
export const clearKey = () => sessionStorage.removeItem(KEY);

export class ApiError extends Error {
  constructor(status, message) {
    super(message);
    this.status = status;
  }
}

async function req(path, { method = 'GET', body, raw = false } = {}) {
  const headers = {};
  const key = getKey();
  if (key) headers['X-API-Key'] = key; // sin clave: solo vale si el servidor no exige autenticación
  if (body !== undefined) headers['Content-Type'] = 'application/json';
  let res;
  try {
    res = await fetch(`/api/v1${path}`, {
      method,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new ApiError(0, 'No se pudo conectar con el servidor.');
  }
  if (res.status === 401) throw new ApiError(401, 'Clave de acceso no válida.');
  if (!res.ok) {
    let detail = `Error ${res.status}`;
    try {
      const j = await res.json();
      detail = typeof j.detail === 'string' ? j.detail : JSON.stringify(j.detail);
    } catch {
      /* respuesta sin JSON */
    }
    throw new ApiError(res.status, detail);
  }
  if (raw) return res;
  return res.status === 204 ? null : res.json();
}

const post = (path, body) => req(path, { method: 'POST', body: body ?? {} });

export const api = {
  athletes: () => req('/athletes'),
  createAthlete: (b) => post('/athletes', b),
  stations: () => req('/stations'),
  modules: () => req('/modules'),
  sessions: (athleteId) => req(`/sessions${athleteId ? `?athlete_id=${encodeURIComponent(athleteId)}` : ''}`),
  session: (id) => req(`/sessions/${id}`),
  createSession: (b) => post('/sessions', b),
  startSession: (id) => post(`/sessions/${id}/start`),
  stopSession: (id) => post(`/sessions/${id}/stop`),
  media: (sessionId) => req(`/media?session_id=${encodeURIComponent(sessionId)}`),
  ptsReport: (sessionId) => req(`/sessions/${sessionId}/pts-report`),
  wsTicket: (sessionId) => post(`/sessions/${sessionId}/ws-ticket`),
  // El vídeo necesita la cabecera de la clave: se descarga y se reproduce desde un blob.
  playback: async (mediaId) => (await req(`/media/${mediaId}/playback`, { raw: true })).blob(),
};
