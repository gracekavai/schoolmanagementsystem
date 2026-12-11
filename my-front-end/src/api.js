const API_BASE_URL = import.meta.env.VITE_API_BASE_URL || '/api';

function getCsrfToken() {
  const csrfCookie = document.cookie
    .split('; ')
    .find((cookie) => cookie.startsWith('csrftoken='));
  return csrfCookie ? decodeURIComponent(csrfCookie.slice('csrftoken='.length)) : '';
}

async function request(method, path, body) {
  const headers = { Accept: 'application/json' };
  const csrfToken = getCsrfToken();
  const isFormData = body instanceof FormData;

  if (body !== undefined && !isFormData) headers['Content-Type'] = 'application/json';
  if (csrfToken && !['GET', 'HEAD', 'OPTIONS'].includes(method)) {
    headers['X-CSRFToken'] = csrfToken;
  }

  const response = await fetch(`${API_BASE_URL}${path}`, {
    method,
    credentials: 'include',
    headers,
    body: body === undefined ? undefined : isFormData ? body : JSON.stringify(body),
  });
  const responseText = await response.text();
  let data = null;

  if (responseText) {
    try {
      data = JSON.parse(responseText);
    } catch {
      data = responseText;
    }
  }

  if (!response.ok) {
    const error = new Error(
      data?.detail || data?.error || `Request failed with status ${response.status}.`,
    );
    error.response = { status: response.status, data };
    throw error;
  }

  return { data, status: response.status };
}

const api = {
  get: (path) => request('GET', path),
  post: (path, body) => request('POST', path, body),
  put: (path, body) => request('PUT', path, body),
  patch: (path, body) => request('PATCH', path, body),
  delete: (path) => request('DELETE', path),
};

export default api;

export const getTrialBalance = async () => {
  const response = await api.get('/reports/trial-balance/');
  return response.data;
};

export const getFeeRegister = async () => {
  const response = await api.get('/charges/');
  return response.data;
};
