/**
 * Authentication service using expo-secure-store for secure token storage
 * This provides a secure foundation for user authentication
 */

import * as SecureStore from 'expo-secure-store';
import { Platform } from 'react-native';

// Storage keys
const TOKEN_KEY = 'woffe_auth_token';
const USER_KEY = 'woffe_user_data';

// API configuration - should be moved to env in production
const API_BASE_URL = process.env.EXPO_PUBLIC_API_URL || 'http://localhost:3000';

export interface User {
  id: string;
  email: string;
  displayName: string;
  balanceCents: number;
  coffeeCreditsCents: number;
}

export interface AuthResponse {
  token: string;
  user: User;
}

export interface LoginCredentials {
  email: string;
  password: string;
}

export interface RegisterCredentials {
  email: string;
  password: string;
  displayName: string;
}

/**
 * Secure token storage
 * Uses SecureStore on mobile, falls back to localStorage on web (less secure)
 */
class TokenStorage {
  async getToken(): Promise<string | null> {
    try {
      if (Platform.OS === 'web') {
        // Web fallback - localStorage is not as secure
        return localStorage.getItem(TOKEN_KEY);
      }
      return await SecureStore.getItemAsync(TOKEN_KEY);
    } catch (error) {
      console.error('Error reading token:', error);
      return null;
    }
  }

  async setToken(token: string): Promise<void> {
    try {
      if (Platform.OS === 'web') {
        localStorage.setItem(TOKEN_KEY, token);
        return;
      }
      await SecureStore.setItemAsync(TOKEN_KEY, token);
    } catch (error) {
      console.error('Error storing token:', error);
      throw error;
    }
  }

  async removeToken(): Promise<void> {
    try {
      if (Platform.OS === 'web') {
        localStorage.removeItem(TOKEN_KEY);
        return;
      }
      await SecureStore.deleteItemAsync(TOKEN_KEY);
    } catch (error) {
      console.error('Error removing token:', error);
    }
  }

  async getUser(): Promise<User | null> {
    try {
      let data: string | null;
      if (Platform.OS === 'web') {
        data = localStorage.getItem(USER_KEY);
      } else {
        data = await SecureStore.getItemAsync(USER_KEY);
      }
      return data ? JSON.parse(data) : null;
    } catch (error) {
      console.error('Error reading user:', error);
      return null;
    }
  }

  async setUser(user: User): Promise<void> {
    try {
      const data = JSON.stringify(user);
      if (Platform.OS === 'web') {
        localStorage.setItem(USER_KEY, data);
        return;
      }
      await SecureStore.setItemAsync(USER_KEY, data);
    } catch (error) {
      console.error('Error storing user:', error);
      throw error;
    }
  }

  async removeUser(): Promise<void> {
    try {
      if (Platform.OS === 'web') {
        localStorage.removeItem(USER_KEY);
        return;
      }
      await SecureStore.deleteItemAsync(USER_KEY);
    } catch (error) {
      console.error('Error removing user:', error);
    }
  }

  async clear(): Promise<void> {
    await this.removeToken();
    await this.removeUser();
  }
}

export const tokenStorage = new TokenStorage();

/**
 * Authentication API service
 */
class AuthService {
  private baseUrl: string;

  constructor(baseUrl: string = API_BASE_URL) {
    this.baseUrl = baseUrl;
  }

  private async request<T>(
    endpoint: string,
    options: RequestInit = {}
  ): Promise<T> {
    const token = await tokenStorage.getToken();

    const headers: HeadersInit = {
      'Content-Type': 'application/json',
      ...(token && { Authorization: `Bearer ${token}` }),
      ...options.headers,
    };

    const response = await fetch(`${this.baseUrl}${endpoint}`, {
      ...options,
      headers,
    });

    if (!response.ok) {
      const error = await response.json().catch(() => ({ error: 'Request failed' }));
      throw new Error(error.error || 'Request failed');
    }

    return response.json();
  }

  async login(credentials: LoginCredentials): Promise<AuthResponse> {
    const response = await this.request<AuthResponse>('/api/auth/login', {
      method: 'POST',
      body: JSON.stringify(credentials),
    });

    // Store token and user securely
    await tokenStorage.setToken(response.token);
    await tokenStorage.setUser(response.user);

    return response;
  }

  async register(credentials: RegisterCredentials): Promise<AuthResponse> {
    const response = await this.request<AuthResponse>('/api/auth/register', {
      method: 'POST',
      body: JSON.stringify(credentials),
    });

    // Store token and user securely
    await tokenStorage.setToken(response.token);
    await tokenStorage.setUser(response.user);

    return response;
  }

  async logout(): Promise<void> {
    await tokenStorage.clear();
  }

  async getProfile(): Promise<User> {
    return this.request<User>('/api/auth/me');
  }

  async refreshUser(): Promise<User | null> {
    try {
      const user = await this.getProfile();
      await tokenStorage.setUser(user);
      return user;
    } catch (error) {
      // Token might be expired, clear storage
      await tokenStorage.clear();
      return null;
    }
  }

  async isAuthenticated(): Promise<boolean> {
    const token = await tokenStorage.getToken();
    return !!token;
  }

  /**
   * Initialize auth state from storage
   * Call this on app startup to restore session
   */
  async initialize(): Promise<{ token: string | null; user: User | null }> {
    const token = await tokenStorage.getToken();
    const user = await tokenStorage.getUser();

    if (token && user) {
      // Optionally verify token is still valid
      try {
        const freshUser = await this.getProfile();
        await tokenStorage.setUser(freshUser);
        return { token, user: freshUser };
      } catch (error) {
        // Token expired, clear storage
        await tokenStorage.clear();
        return { token: null, user: null };
      }
    }

    return { token, user };
  }
}

export const authService = new AuthService();
export default authService;
