const raw = process.env.REACT_APP_API_URL || 'http://localhost:8000';
export const API_URL = raw.replace(/\/+$/, '');