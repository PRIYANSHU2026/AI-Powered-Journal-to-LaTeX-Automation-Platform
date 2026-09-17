import axios from 'axios';

const API_BASE_URL = '/api/v1';

const client = axios.create({
  baseURL: API_BASE_URL,
  headers: {
    'Content-Type': 'application/json',
    'Cache-Control': 'no-cache, no-store, must-revalidate',
    'Pragma': 'no-cache',
    'Expires': '0',
  },
});

// Request interceptor — attach JWT token
client.interceptors.request.use((config) => {
  const token = localStorage.getItem('autolatex_token');
  if (token) {
    config.headers.Authorization = `Bearer ${token}`;
  }
  return config;
});

// Response interceptor — handle auth errors
client.interceptors.response.use(
  (response) => response,
  (error) => {
    if (error.response?.status === 401) {
      localStorage.removeItem('autolatex_token');
      localStorage.removeItem('autolatex_user');
      window.location.href = '/';
    }
    return Promise.reject(error);
  }
);

export default client;

// ============ Auth API ============
export const authAPI = {
  register: (data) => client.post('/auth/register', data),
  login: (data) => client.post('/auth/login', data),
  getMe: () => client.get('/auth/me'),
};

// ============ Projects API ============
export const projectsAPI = {
  list: (skip = 0, limit = 50) => client.get(`/projects?skip=${skip}&limit=${limit}`),
  get: (id) => client.get(`/projects/${id}`),
  create: (data) => client.post('/projects', data),
  update: (id, data) => client.put(`/projects/${id}`, data),
  delete: (id) => client.delete(`/projects/${id}`),
  save: (id, data) => client.post(`/projects/${id}/save`, data),
  listSaved: () => client.get('/projects/saved'),
  getVersions: (id) => client.get(`/projects/${id}/versions`),
};

// ============ Upload API ============
export const uploadAPI = {
  uploadFiles: (projectId, files, onProgress) => {
    const formData = new FormData();
    formData.append('project_id', projectId);
    files.forEach((file) => formData.append('files', file));
    return client.post('/upload/files', formData, {
      headers: { 'Content-Type': 'multipart/form-data' },
      onUploadProgress: onProgress,
    });
  },
  reextractDocument: (documentId, projectId) => {
    const formData = new FormData();
    formData.append('project_id', projectId);
    return client.post(`/upload/document/${documentId}/reextract`, formData, {
      headers: { 'Content-Type': 'multipart/form-data' },
    });
  },
};

// ============ Templates API ============
export const templatesAPI = {
  list: () => client.get('/templates'),
  get: (id) => client.get(`/templates/${id}`),
  listJournal: () => client.get('/templates/journal'),
  listSaved: () => client.get('/templates/saved'),
  save: (data) => client.post('/templates/save', data),
  upload: (file, name, onProgress) => {
    const formData = new FormData();
    formData.append('file', file);
    if (name) formData.append('name', name);
    return client.post('/templates/upload', formData, {
      headers: { 'Content-Type': 'multipart/form-data' },
      onUploadProgress: onProgress,
    });
  },
  rename: (id, name) => client.put(`/templates/${id}/rename`, { name }),
  delete: (id) => client.delete(`/templates/${id}`),
};

// ============ LaTeX API ============
export const latexAPI = {
  analyze: (projectId) => client.post(`/latex/analyze?project_id=${projectId}`),
  classify: (projectId) => client.post(`/latex/classify?project_id=${projectId}`),
  updateClassification: (data) => client.post('/latex/classify/update', data),
  fillTemplate: (data) => client.post('/latex/fill-template', data),
  detectModels: () => client.get('/latex/detect-models'),
  getModelProfiles: () => client.get('/latex/model-profiles'),
  aiEnhance: (data) => client.post('/latex/ai-enhance', data),
  generate: (data) => client.post('/latex/generate', data),
  generateTemplate: (data) => client.post('/latex/generate-template', data),
  compile: (data) => client.post('/latex/compile', data),
  getDrafts: (projectId) => client.get(`/latex/drafts/${projectId}`),
  deleteDraft: (draftId) => client.delete(`/latex/drafts/${draftId}`),
  generateCitations: (data) => client.post('/latex/generate-citations', data),
  getCitationStyles: () => client.get('/latex/citation-styles'),
  reformatReferences: (data) => client.post('/latex/reformat-references', data),
  restyleDocument: (data) => client.post('/latex/restyle-document', data),
  runOCR: (documentId, engine = 'tesseract') =>
    client.post(`/latex/ocr?document_id=${documentId}&engine=${engine}`),
};

// ============ Exports API ============
export const exportsAPI = {
  download: (exportId) => client.get(`/exports/download/${exportId}`, { responseType: 'blob' }),
  getPdf: (projectId) => client.get(`/exports/pdf/${projectId}`, { responseType: 'blob' }),
};

// ============ AI Chat API ============
export const chatAPI = {
  getModels: () => client.get('/chat/models'),
};

// ============ Validation API ============
export const validateAPI = {
  validateProject: (projectId) => client.get(`/validate/${projectId}`),
};
