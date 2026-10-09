import axios from "axios";

const API_BASE_URL = import.meta.env.VITE_API_URL || "http://localhost:8000";

export const apiClient = axios.create({
  baseURL: API_BASE_URL,
  timeout: 10000,
  headers: {
    "Content-Type": "application/json",
  },
});

// Request interceptor to attach authorization token
apiClient.interceptors.request.use((config) => {
  const userStr = localStorage.getItem("trinetra_user");
  if (userStr) {
    try {
      const user = JSON.parse(userStr);
      config.headers.Authorization = `Bearer mock-jwt-token-role-${user.role.toLowerCase()}`;
    } catch {
      // ignore
    }
  }
  return config;
});

// Helper to simulate realistic network delay for mock endpoints
export async function simulateDelay<T>(data: T, delayMs: number = 180): Promise<T> {
  return new Promise((resolve) => setTimeout(() => resolve(data), delayMs));
}
