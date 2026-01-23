import { create } from 'zustand';
import { persist, createJSONStorage } from 'zustand/middleware';
import AsyncStorage from '@react-native-async-storage/async-storage';
import { TileState } from '../components/game/Tile';
import { LetterStates } from '../components/game/Keyboard';
import { getRandomWord, checkGuess, isValidWord } from '../lib/words';

// Stats that we want to persist across sessions
interface GameStats {
  gamesPlayed: number;
  gamesWon: number;
  currentStreak: number;
  maxStreak: number;
  guessDistribution: Record<number, number>; // guesses -> count
  lastPlayedDate: string | null;
}

interface GameState {
  // Game state
  targetWord: string;
  guesses: string[];
  currentGuess: string;
  currentRow: number;
  boardStates: TileState[][];
  letterStates: LetterStates;
  gameStatus: 'playing' | 'won' | 'lost';
  shakeRow: number | null;

  // Timer state (for competitive scoring)
  startTime: number | null;
  endTime: number | null;

  // Penalty tracking
  backgroundPenalties: number;
  idlePenalties: number;
  invalidGuessPenalties: number;

  // Persistent stats (survives app restart)
  stats: GameStats;

  // Actions
  initGame: (word?: string) => void;
  addLetter: (letter: string) => void;
  removeLetter: () => void;
  submitGuess: () => { valid: boolean; message?: string };
  recordBackgroundPenalty: () => void;
  recordIdlePenalty: () => void;
  getScore: () => { speedScore: number; guessScore: number; penalties: number; total: number };
  clearShake: () => void;
}

// Module-level timeout tracking to prevent memory leaks
// This ensures only one shake timeout runs at a time
let shakeTimeoutId: NodeJS.Timeout | null = null;

function triggerShake(set: (state: Partial<GameState>) => void, row: number) {
  // Clear any existing shake timeout
  if (shakeTimeoutId) {
    clearTimeout(shakeTimeoutId);
  }

  set({ shakeRow: row });

  shakeTimeoutId = setTimeout(() => {
    set({ shakeRow: null });
    shakeTimeoutId = null;
  }, 300);
}

// Helper to get today's date as string
const getTodayString = () => new Date().toISOString().split('T')[0];

// Initial stats
const initialStats: GameStats = {
  gamesPlayed: 0,
  gamesWon: 0,
  currentStreak: 0,
  maxStreak: 0,
  guessDistribution: { 1: 0, 2: 0, 3: 0, 4: 0, 5: 0, 6: 0 },
  lastPlayedDate: null,
};

export const useGameStore = create<GameState>()(
  persist(
    (set, get) => ({
      // Initial state (NOT persisted - fresh each session)
      targetWord: '',
      guesses: [],
      currentGuess: '',
      currentRow: 0,
      boardStates: [],
      letterStates: {},
      gameStatus: 'playing',
      shakeRow: null,
      startTime: null,
      endTime: null,
      backgroundPenalties: 0,
      idlePenalties: 0,
      invalidGuessPenalties: 0,

      // Persistent stats
      stats: initialStats,

  // Initialize a new game
  initGame: (word?: string) => {
    set({
      targetWord: word || getRandomWord(),
      guesses: [],
      currentGuess: '',
      currentRow: 0,
      boardStates: [],
      letterStates: {},
      gameStatus: 'playing',
      shakeRow: null,
      startTime: null,
      endTime: null,
      backgroundPenalties: 0,
      idlePenalties: 0,
      invalidGuessPenalties: 0,
    });
  },

  // Add a letter to current guess
  addLetter: (letter: string) => {
    const { currentGuess, gameStatus, startTime } = get();

    if (gameStatus !== 'playing') return;
    if (currentGuess.length >= 5) return;

    // Start timer on first input
    const updates: Partial<GameState> = {
      currentGuess: currentGuess + letter.toLowerCase(),
    };

    if (!startTime) {
      updates.startTime = Date.now();
    }

    set(updates);
  },

  // Remove last letter
  removeLetter: () => {
    const { currentGuess, gameStatus } = get();

    if (gameStatus !== 'playing') return;
    if (currentGuess.length === 0) return;

    set({ currentGuess: currentGuess.slice(0, -1) });
  },

  // Submit current guess
  submitGuess: () => {
    const state = get();
    const { currentGuess, targetWord, guesses, currentRow, boardStates, letterStates, gameStatus } = state;

    if (gameStatus !== 'playing') {
      return { valid: false, message: 'Game is over' };
    }

    if (currentGuess.length !== 5) {
      triggerShake(set, currentRow);
      return { valid: false, message: 'Not enough letters' };
    }

    if (!isValidWord(currentGuess)) {
      set({ invalidGuessPenalties: state.invalidGuessPenalties + 1 });
      triggerShake(set, currentRow);
      return { valid: false, message: 'Not in word list' };
    }

    // Check the guess
    const result = checkGuess(currentGuess, targetWord);

    // Update board states
    const newBoardStates = [...boardStates];
    newBoardStates[currentRow] = result;

    // Update letter states (keyboard colors)
    const newLetterStates = { ...letterStates };
    currentGuess.split('').forEach((letter, i) => {
      const currentState = newLetterStates[letter];
      const newState = result[i];

      // Only upgrade state (correct > present > absent)
      if (
        !currentState ||
        currentState === 'empty' ||
        currentState === 'tbd' ||
        (currentState === 'absent' && newState !== 'absent') ||
        (currentState === 'present' && newState === 'correct')
      ) {
        newLetterStates[letter] = newState;
      }
    });

    // Check win/lose
    const isWin = currentGuess.toLowerCase() === targetWord.toLowerCase();
    const isLoss = currentRow >= 5 && !isWin;

    const newGuesses = [...guesses, currentGuess];
    const newRow = currentRow + 1;
    const gameEnded = isWin || isLoss;

    // Update stats if game ended
    if (gameEnded) {
      const today = getTodayString();
      const stats = get().stats;
      const isNewDay = stats.lastPlayedDate !== today;

      const newStats: GameStats = {
        gamesPlayed: stats.gamesPlayed + 1,
        gamesWon: isWin ? stats.gamesWon + 1 : stats.gamesWon,
        currentStreak: isWin ? stats.currentStreak + 1 : 0,
        maxStreak: isWin
          ? Math.max(stats.maxStreak, stats.currentStreak + 1)
          : stats.maxStreak,
        guessDistribution: isWin
          ? {
              ...stats.guessDistribution,
              [newGuesses.length]: (stats.guessDistribution[newGuesses.length] || 0) + 1,
            }
          : stats.guessDistribution,
        lastPlayedDate: today,
      };

      set({
        guesses: newGuesses,
        currentGuess: '',
        currentRow: newRow,
        boardStates: newBoardStates,
        letterStates: newLetterStates,
        gameStatus: isWin ? 'won' : 'lost',
        endTime: Date.now(),
        stats: newStats,
      });
    } else {
      set({
        guesses: newGuesses,
        currentGuess: '',
        currentRow: newRow,
        boardStates: newBoardStates,
        letterStates: newLetterStates,
        gameStatus: 'playing',
      });
    }

    return { valid: true };
  },

  // Penalty tracking
  recordBackgroundPenalty: () => {
    set((state) => ({
      backgroundPenalties: state.backgroundPenalties + 1,
    }));
  },

  recordIdlePenalty: () => {
    set((state) => ({
      idlePenalties: state.idlePenalties + 1,
    }));
  },

  // Clear shake animation (useful for cleanup)
  clearShake: () => {
    if (shakeTimeoutId) {
      clearTimeout(shakeTimeoutId);
      shakeTimeoutId = null;
    }
    set({ shakeRow: null });
  },

  // Calculate score based on the scoring system
  getScore: () => {
    const state = get();
    const { startTime, endTime, guesses, backgroundPenalties, idlePenalties, invalidGuessPenalties, gameStatus } = state;

    if (gameStatus !== 'won' || !startTime || !endTime) {
      return { speedScore: 0, guessScore: 0, penalties: 0, total: 0 };
    }

    const timeMs = endTime - startTime;
    const seconds = timeMs / 1000;

    // Speed score
    let speedScore = 0;
    if (seconds <= 30) speedScore = 100;
    else if (seconds <= 45) speedScore = 80;
    else if (seconds <= 60) speedScore = 60;
    else if (seconds <= 90) speedScore = 40;
    else if (seconds <= 120) speedScore = 20;

    // Guess score
    const guessScores: Record<number, number> = {
      1: 100, 2: 80, 3: 60, 4: 40, 5: 20, 6: 10,
    };
    const guessScore = guessScores[guesses.length] || 0;

    // Penalties
    const penalties =
      (backgroundPenalties * 20) +
      (idlePenalties * 10) +
      (invalidGuessPenalties * 5);

    const total = Math.max(0, speedScore + guessScore - penalties);

    return { speedScore, guessScore, penalties, total };
  },
    }),
    {
      name: 'wordle-coffee-game-storage',
      storage: createJSONStorage(() => AsyncStorage),
      // SECURITY: Only persist stats, NOT game state
      // This prevents cheating by viewing persisted data
      partialize: (state) => ({
        stats: state.stats,
      }),
    }
  )
);
