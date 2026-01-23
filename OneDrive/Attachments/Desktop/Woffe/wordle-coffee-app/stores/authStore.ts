/**
 * Authentication store using Zustand
 * Manages user authentication state across the app
 */

import { create } from 'zustand';
import { authService, tokenStorage, User, LoginCredentials, RegisterCredentials } from '../lib/auth';

interface AuthState {
  // State
  user: User | null;
  token: string | null;
  isLoading: boolean;
  isInitialized: boolean;
  error: string | null;

  // Actions
  initialize: () => Promise<void>;
  login: (credentials: LoginCredentials) => Promise<boolean>;
  register: (credentials: RegisterCredentials) => Promise<boolean>;
  logout: () => Promise<void>;
  refreshUser: () => Promise<void>;
  clearError: () => void;
  updateBalance: (balanceCents: number, coffeeCreditsCents: number) => void;
}

export const useAuthStore = create<AuthState>((set, get) => ({
  // Initial state
  user: null,
  token: null,
  isLoading: false,
  isInitialized: false,
  error: null,

  /**
   * Initialize auth state from secure storage
   * Call this on app startup
   */
  initialize: async () => {
    set({ isLoading: true, error: null });

    try {
      const { token, user } = await authService.initialize();
      set({
        token,
        user,
        isInitialized: true,
        isLoading: false,
      });
    } catch (error) {
      console.error('Auth initialization error:', error);
      set({
        token: null,
        user: null,
        isInitialized: true,
        isLoading: false,
        error: 'Failed to restore session',
      });
    }
  },

  /**
   * Login with email and password
   * Returns true on success, false on failure
   */
  login: async (credentials: LoginCredentials) => {
    set({ isLoading: true, error: null });

    try {
      const response = await authService.login(credentials);
      set({
        user: response.user,
        token: response.token,
        isLoading: false,
        error: null,
      });
      return true;
    } catch (error) {
      const message = error instanceof Error ? error.message : 'Login failed';
      set({
        isLoading: false,
        error: message,
      });
      return false;
    }
  },

  /**
   * Register a new account
   * Returns true on success, false on failure
   */
  register: async (credentials: RegisterCredentials) => {
    set({ isLoading: true, error: null });

    try {
      const response = await authService.register(credentials);
      set({
        user: response.user,
        token: response.token,
        isLoading: false,
        error: null,
      });
      return true;
    } catch (error) {
      const message = error instanceof Error ? error.message : 'Registration failed';
      set({
        isLoading: false,
        error: message,
      });
      return false;
    }
  },

  /**
   * Logout and clear all auth state
   */
  logout: async () => {
    set({ isLoading: true });

    try {
      await authService.logout();
    } catch (error) {
      console.error('Logout error:', error);
    }

    set({
      user: null,
      token: null,
      isLoading: false,
      error: null,
    });
  },

  /**
   * Refresh user data from server
   */
  refreshUser: async () => {
    const { token } = get();
    if (!token) return;

    try {
      const user = await authService.refreshUser();
      if (user) {
        set({ user });
      } else {
        // Token was invalid, clear state
        set({ user: null, token: null });
      }
    } catch (error) {
      console.error('Refresh user error:', error);
    }
  },

  /**
   * Clear error state
   */
  clearError: () => {
    set({ error: null });
  },

  /**
   * Update balance locally (after match result, deposit, etc.)
   * Avoids need for full user refresh
   */
  updateBalance: (balanceCents: number, coffeeCreditsCents: number) => {
    const { user } = get();
    if (user) {
      set({
        user: {
          ...user,
          balanceCents,
          coffeeCreditsCents,
        },
      });
      // Also update stored user
      tokenStorage.setUser({
        ...user,
        balanceCents,
        coffeeCreditsCents,
      });
    }
  },
}));

// Selector hooks for convenience
export const useIsAuthenticated = () => useAuthStore((state) => !!state.token);
export const useUser = () => useAuthStore((state) => state.user);
export const useAuthLoading = () => useAuthStore((state) => state.isLoading);
export const useAuthError = () => useAuthStore((state) => state.error);
