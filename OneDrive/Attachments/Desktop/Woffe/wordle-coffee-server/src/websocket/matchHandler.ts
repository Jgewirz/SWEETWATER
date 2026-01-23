import { Server, Socket } from 'socket.io';
import jwt from 'jsonwebtoken';
import { pool, redis } from '../index.js';
import {
  calculateTotalScore,
  determineWinner,
  calculatePayout,
  canPlayToday,
  getTimeUntilNextGame,
  ENTRY_AMOUNT_CENTS,
  WINNER_PAYOUT_CENTS,
} from '../services/scoring.js';

// Import word list
import { words, getRandomWord } from '../services/words.js';

// JWT_SECRET must be set in environment - no fallback for security
const JWT_SECRET = process.env.JWT_SECRET;
if (!JWT_SECRET) {
  throw new Error('JWT_SECRET environment variable is required');
}

// Match timeout configuration
const MATCH_TIMEOUT_MS = 5 * 60 * 1000; // 5 minutes
const MATCH_STATE_TTL_SECONDS = 30 * 60; // 30 minutes TTL in Redis

// ============ WebSocket Rate Limiting Configuration ============
const RATE_LIMITS = {
  JOIN_QUEUE: { windowMs: 30000, maxEvents: 1 },      // 1 per 30 seconds
  LEAVE_QUEUE: { windowMs: 5000, maxEvents: 2 },     // 2 per 5 seconds
  GUESS: { windowMs: 500, maxEvents: 1 },            // 1 per 500ms
  ANTI_CHEAT: { windowMs: 100, maxEvents: 1 },       // 1 per 100ms
} as const;

// Rate limit tracking per user per event type
const rateLimitBuckets = new Map<string, Map<string, { count: number; resetAt: number }>>();

/**
 * Check if a user's action is rate limited.
 * Returns true if allowed, false if rate limited.
 */
function checkRateLimit(userId: string, eventType: keyof typeof RATE_LIMITS): boolean {
  const config = RATE_LIMITS[eventType];
  if (!config) return true; // No limit configured

  const bucketKey = `${userId}:${eventType}`;
  let userBuckets = rateLimitBuckets.get(userId);

  if (!userBuckets) {
    userBuckets = new Map();
    rateLimitBuckets.set(userId, userBuckets);
  }

  const now = Date.now();
  let bucket = userBuckets.get(eventType);

  // Reset bucket if window has passed
  if (!bucket || now >= bucket.resetAt) {
    bucket = { count: 0, resetAt: now + config.windowMs };
    userBuckets.set(eventType, bucket);
  }

  // Check if over limit
  if (bucket.count >= config.maxEvents) {
    return false;
  }

  // Increment and allow
  bucket.count++;
  return true;
}

// Clean up old rate limit buckets periodically
setInterval(() => {
  const now = Date.now();
  for (const [userId, userBuckets] of rateLimitBuckets) {
    for (const [eventType, bucket] of userBuckets) {
      if (now >= bucket.resetAt) {
        userBuckets.delete(eventType);
      }
    }
    if (userBuckets.size === 0) {
      rateLimitBuckets.delete(userId);
    }
  }
}, 60000); // Clean up every minute

interface AuthenticatedSocket extends Socket {
  userId?: string;
  matchId?: string;
}

interface MatchState {
  id: string;
  word: string;
  player1Id: string;
  player2Id: string;
  entryAmountCents: number;
  startedAt: number | null;
  createdAt: number; // Track when match was created for timeout
  players: Map<string, PlayerState>;
}

// Serializable version for Redis storage
interface SerializedMatchState {
  id: string;
  word: string;
  player1Id: string;
  player2Id: string;
  entryAmountCents: number;
  startedAt: number | null;
  createdAt: number;
  players: Record<string, PlayerState>;
}

interface PlayerState {
  guesses: number;
  startTime: number | null;
  endTime: number | null;
  backgroundEvents: number;
  idleEvents: number;
  invalidGuesses: number;
  completed: boolean;
  forfeited: boolean;
}

// In-memory match states (for active matches) - backed by Redis
const activeMatches = new Map<string, MatchState>();

// Match timeout timers
const matchTimeouts = new Map<string, NodeJS.Timeout>();

// Socket to user mapping
const socketToUser = new Map<string, string>();
const userToSocket = new Map<string, string>();

// ============ Redis Match State Persistence ============

function getMatchRedisKey(matchId: string): string {
  return `match:state:${matchId}`;
}

function getUserActiveMatchKey(userId: string): string {
  return `user:active_match:${userId}`;
}

async function saveMatchStateToRedis(match: MatchState): Promise<void> {
  const serialized: SerializedMatchState = {
    id: match.id,
    word: match.word,
    player1Id: match.player1Id,
    player2Id: match.player2Id,
    entryAmountCents: match.entryAmountCents,
    startedAt: match.startedAt,
    createdAt: match.createdAt,
    players: Object.fromEntries(match.players),
  };

  const key = getMatchRedisKey(match.id);
  await redis.setex(key, MATCH_STATE_TTL_SECONDS, JSON.stringify(serialized));

  // Track which match each user is in
  await redis.setex(getUserActiveMatchKey(match.player1Id), MATCH_STATE_TTL_SECONDS, match.id);
  await redis.setex(getUserActiveMatchKey(match.player2Id), MATCH_STATE_TTL_SECONDS, match.id);
}

async function loadMatchStateFromRedis(matchId: string): Promise<MatchState | null> {
  const key = getMatchRedisKey(matchId);
  const data = await redis.get(key);

  if (!data) return null;

  const serialized: SerializedMatchState = JSON.parse(data);
  return {
    ...serialized,
    players: new Map(Object.entries(serialized.players)),
  };
}

async function deleteMatchStateFromRedis(matchId: string, player1Id: string, player2Id: string): Promise<void> {
  await redis.del(getMatchRedisKey(matchId));
  await redis.del(getUserActiveMatchKey(player1Id));
  await redis.del(getUserActiveMatchKey(player2Id));
}

// ============ Distributed Locking for Match Completion ============

function getMatchCompletionLockKey(matchId: string): string {
  return `match:completion_lock:${matchId}`;
}

/**
 * Attempts to acquire a distributed lock for match completion.
 * Uses Redis SETNX for atomic lock acquisition.
 * Returns true if lock acquired, false if another process holds it.
 */
async function acquireMatchCompletionLock(matchId: string): Promise<boolean> {
  const lockKey = getMatchCompletionLockKey(matchId);
  // SET with NX (only if not exists) and EX (expiry in seconds)
  // Lock expires after 30 seconds as a safety measure
  const result = await redis.set(lockKey, Date.now().toString(), 'EX', 30, 'NX');
  return result === 'OK';
}

/**
 * Releases the match completion lock.
 */
async function releaseMatchCompletionLock(matchId: string): Promise<void> {
  await redis.del(getMatchCompletionLockKey(matchId));
}

async function getUserActiveMatchId(userId: string): Promise<string | null> {
  return await redis.get(getUserActiveMatchKey(userId));
}

// Load active matches from Redis on startup
async function recoverActiveMatches(): Promise<void> {
  console.log('Recovering active matches from Redis...');

  // Scan for all match state keys
  let cursor = '0';
  let recoveredCount = 0;

  do {
    const [newCursor, keys] = await redis.scan(cursor, 'MATCH', 'match:state:*', 'COUNT', 100);
    cursor = newCursor;

    for (const key of keys) {
      const matchId = key.replace('match:state:', '');
      const matchState = await loadMatchStateFromRedis(matchId);

      if (matchState) {
        // Check if match is still within timeout window
        const elapsed = Date.now() - matchState.createdAt;
        if (elapsed < MATCH_TIMEOUT_MS) {
          activeMatches.set(matchId, matchState);

          // Set up timeout for remaining time
          const remainingTime = MATCH_TIMEOUT_MS - elapsed;
          // Note: timeout will be set up when io is available in setupMatchHandler
          recoveredCount++;
        } else {
          // Match has timed out, clean up
          await deleteMatchStateFromRedis(matchId, matchState.player1Id, matchState.player2Id);
        }
      }
    }
  } while (cursor !== '0');

  console.log(`Recovered ${recoveredCount} active matches from Redis`);
}

export async function setupMatchHandler(io: Server) {
  // Recover active matches from Redis on startup
  await recoverActiveMatches();

  // Set up timeouts for recovered matches
  for (const [matchId, match] of activeMatches) {
    const elapsed = Date.now() - match.createdAt;
    const remainingTime = Math.max(MATCH_TIMEOUT_MS - elapsed, 1000); // At least 1 second
    setupMatchTimeout(io, matchId, remainingTime);
  }

  // Authentication middleware
  io.use((socket: AuthenticatedSocket, next) => {
    const token = socket.handshake.auth.token || socket.handshake.query.token;

    if (!token) {
      return next(new Error('Authentication required'));
    }

    try {
      const decoded = jwt.verify(token as string, JWT_SECRET!) as { id: string };
      socket.userId = decoded.id;
      next();
    } catch (error) {
      return next(new Error('Invalid token'));
    }
  });

  io.on('connection', async (socket: AuthenticatedSocket) => {
    const userId = socket.userId!;
    console.log(`User ${userId} connected`);

    // Track socket mapping
    socketToUser.set(socket.id, userId);
    userToSocket.set(userId, socket.id);

    // Check if user has an active match to reconnect to
    const activeMatchId = await getUserActiveMatchId(userId);
    if (activeMatchId) {
      let match: MatchState | null | undefined = activeMatches.get(activeMatchId);

      // Try to load from Redis if not in memory
      if (!match) {
        match = await loadMatchStateFromRedis(activeMatchId);
        if (match) {
          activeMatches.set(activeMatchId, match);
          // Set up timeout for remaining time
          const elapsed = Date.now() - match.createdAt;
          const remainingTime = Math.max(MATCH_TIMEOUT_MS - elapsed, 1000);
          setupMatchTimeout(io, activeMatchId, remainingTime);
        }
      }

      if (match) {
        const playerState = match.players.get(userId);
        if (playerState && !playerState.completed) {
          // Reconnect user to their active match
          socket.matchId = activeMatchId;
          const opponentId = match.player1Id === userId ? match.player2Id : match.player1Id;

          // Get opponent name
          const namesResult = await pool.query(
            'SELECT id, display_name FROM users WHERE id = $1',
            [opponentId]
          );
          const opponentName = namesResult.rows[0]?.display_name || 'Opponent';

          socket.emit('MATCH_RECONNECT', {
            matchId: activeMatchId,
            opponent: { id: opponentId, name: opponentName },
            // SECURITY: Word is NEVER sent to clients - only guess feedback is returned
            entryAmountCents: match.entryAmountCents,
            winnerPayout: WINNER_PAYOUT_CENTS,
            currentGuesses: playerState.guesses,
            timeElapsed: match.startedAt ? Date.now() - match.startedAt : 0,
          });
          console.log(`User ${userId} reconnected to match ${activeMatchId}`);
        }
      }
    }

    // Join matchmaking queue - Fixed $5 entry only
    socket.on('JOIN_QUEUE', async () => {
      // Rate limit check
      if (!checkRateLimit(userId, 'JOIN_QUEUE')) {
        socket.emit('ERROR', { message: 'Too many queue requests. Try again in 30 seconds.', code: 'RATE_LIMITED' });
        return;
      }

      try {
        // Check user data
        const userResult = await pool.query(
          'SELECT balance_cents, last_game_date FROM users WHERE id = $1',
          [userId]
        );

        if (userResult.rows.length === 0) {
          socket.emit('ERROR', { message: 'User not found' });
          return;
        }

        const { balance_cents, last_game_date } = userResult.rows[0];

        // Check daily limit
        if (!canPlayToday(last_game_date)) {
          const timeUntil = getTimeUntilNextGame();
          socket.emit('ERROR', {
            message: 'Daily limit reached',
            code: 'DAILY_LIMIT',
            nextGameIn: timeUntil,
          });
          return;
        }

        // Check user has sufficient balance
        if (balance_cents < ENTRY_AMOUNT_CENTS) {
          socket.emit('ERROR', {
            message: 'Insufficient balance. Need $5.00 to play.',
            code: 'INSUFFICIENT_BALANCE',
            required: ENTRY_AMOUNT_CENTS,
            current: balance_cents,
          });
          return;
        }

        // Add to queue (single queue for $5 games)
        const queueKey = 'matchmaking:queue:500';
        await redis.sadd(queueKey, userId);

        // Store user's socket
        await redis.hset(`user:${userId}`, {
          socketId: socket.id,
          entryAmount: ENTRY_AMOUNT_CENTS.toString(),
        });

        socket.emit('QUEUE_JOINED', { entryAmount: ENTRY_AMOUNT_CENTS });
        console.log(`User ${userId} joined queue`);

        // Try to match
        await tryMatch(io);
      } catch (error) {
        console.error('Join queue error:', error);
        socket.emit('ERROR', { message: 'Failed to join queue' });
      }
    });

    // Leave queue
    socket.on('LEAVE_QUEUE', async () => {
      // Rate limit check
      if (!checkRateLimit(userId, 'LEAVE_QUEUE')) {
        socket.emit('ERROR', { message: 'Too many requests. Try again shortly.', code: 'RATE_LIMITED' });
        return;
      }

      await removeFromQueues(userId);
      socket.emit('QUEUE_LEFT');
    });

    // Submit a guess
    socket.on('GUESS', async (data: { guess: string; timestamp: number }) => {
      // Rate limit check - prevent rapid-fire guessing
      if (!checkRateLimit(userId, 'GUESS')) {
        socket.emit('ERROR', { message: 'Slow down! Wait before your next guess.', code: 'RATE_LIMITED' });
        return;
      }

      const { guess, timestamp } = data;
      const matchId = socket.matchId;

      if (!matchId) {
        socket.emit('ERROR', { message: 'Not in a match' });
        return;
      }

      const match = activeMatches.get(matchId);
      if (!match) {
        socket.emit('ERROR', { message: 'Match not found' });
        return;
      }

      const playerState = match.players.get(userId);
      if (!playerState || playerState.completed) {
        return;
      }

      // Validate guess is a real word
      if (!words.contains(guess.toLowerCase())) {
        playerState.invalidGuesses++;
        socket.emit('INVALID_GUESS', { guess });
        return;
      }

      // Start timer on first guess
      if (!playerState.startTime) {
        playerState.startTime = timestamp;
      }

      playerState.guesses++;

      // Check if correct
      const isCorrect = guess.toLowerCase() === match.word.toLowerCase();

      // Calculate letter states for feedback
      const result = calculateGuessResult(guess.toLowerCase(), match.word.toLowerCase());

      socket.emit('GUESS_RESULT', {
        guess,
        result,
        guessNumber: playerState.guesses,
        isCorrect,
      });

      // Notify opponent of progress
      const opponentId = match.player1Id === userId ? match.player2Id : match.player1Id;
      const opponentSocketId = userToSocket.get(opponentId);
      if (opponentSocketId) {
        io.to(opponentSocketId).emit('OPPONENT_PROGRESS', {
          guesses: playerState.guesses,
        });
      }

      // Check if player completed
      if (isCorrect || playerState.guesses >= 6) {
        playerState.completed = true;
        playerState.endTime = timestamp;

        if (opponentSocketId) {
          io.to(opponentSocketId).emit('OPPONENT_COMPLETE', {
            guesses: playerState.guesses,
            solved: isCorrect,
          });
        }

        // Persist state before checking completion
        await saveMatchStateToRedis(match);

        // Check if both players done
        await checkMatchCompletion(io, match);
      } else {
        // Persist state after each guess for recovery
        await saveMatchStateToRedis(match);
      }
    });

    // Anti-cheat events (kept for logging, but not used in scoring)
    socket.on('ANTI_CHEAT', async (data: { type: 'background' | 'idle'; timestamp: number }) => {
      // Rate limit check - prevent event spam
      if (!checkRateLimit(userId, 'ANTI_CHEAT')) {
        return; // Silently ignore excess anti-cheat events
      }

      const matchId = socket.matchId;
      if (!matchId) return;

      const match = activeMatches.get(matchId);
      if (!match) return;

      const playerState = match.players.get(userId);
      if (!playerState || playerState.completed) return;

      if (data.type === 'background') {
        playerState.backgroundEvents++;
      } else if (data.type === 'idle') {
        playerState.idleEvents++;
      }

      // Log to database (for analysis, not used in scoring)
      await pool.query(
        `INSERT INTO anticheat_events (match_id, user_id, event_type, timestamp_ms, penalty_applied)
         VALUES ($1, $2, $3, $4, $5)`,
        [matchId, userId, data.type, data.timestamp, 0]
      );
    });

    // Disconnect
    socket.on('disconnect', async () => {
      console.log(`User ${userId} disconnected`);

      // Remove from queues
      await removeFromQueues(userId);

      // Handle mid-match disconnect
      const matchId = socket.matchId;
      if (matchId) {
        const match = activeMatches.get(matchId);
        if (match) {
          const playerState = match.players.get(userId);
          if (playerState && !playerState.completed) {
            playerState.forfeited = true;
            playerState.completed = true;

            // Persist state before completing
            await saveMatchStateToRedis(match);

            await checkMatchCompletion(io, match);
          }
        }
      }

      // Clean up mappings
      socketToUser.delete(socket.id);
      userToSocket.delete(userId);

      // Clean up rate limit buckets for this user
      rateLimitBuckets.delete(userId);
    });
  });

  // Matchmaking loop
  setInterval(async () => {
    await tryMatch(io);
  }, 1000);
}

async function removeFromQueues(userId: string) {
  await redis.srem('matchmaking:queue:500', userId);
  await redis.del(`user:${userId}`);
}

// ============ Match Timeout Handler ============

function setupMatchTimeout(io: Server, matchId: string, timeoutMs: number = MATCH_TIMEOUT_MS) {
  // Clear any existing timeout
  const existingTimeout = matchTimeouts.get(matchId);
  if (existingTimeout) {
    clearTimeout(existingTimeout);
  }

  const timeout = setTimeout(async () => {
    console.log(`Match ${matchId} timed out after ${timeoutMs}ms`);
    await handleMatchTimeout(io, matchId);
  }, timeoutMs);

  matchTimeouts.set(matchId, timeout);
}

function clearMatchTimeout(matchId: string) {
  const timeout = matchTimeouts.get(matchId);
  if (timeout) {
    clearTimeout(timeout);
    matchTimeouts.delete(matchId);
  }
}

async function handleMatchTimeout(io: Server, matchId: string) {
  const match = activeMatches.get(matchId);
  if (!match) return;

  const player1State = match.players.get(match.player1Id)!;
  const player2State = match.players.get(match.player2Id)!;

  // If match already completed, do nothing
  if (player1State.completed && player2State.completed) return;

  console.log(`Handling timeout for match ${matchId}`);

  // Mark incomplete players as forfeited
  if (!player1State.completed) {
    player1State.forfeited = true;
    player1State.completed = true;
  }
  if (!player2State.completed) {
    player2State.forfeited = true;
    player2State.completed = true;
  }

  // Save state before completing
  await saveMatchStateToRedis(match);

  // Process match completion
  await checkMatchCompletion(io, match);
}

async function tryMatch(io: Server) {
  const queueKey = 'matchmaking:queue:500';
  const members = await redis.smembers(queueKey);

  if (members.length < 2) return;

  // Get first two players
  const [player1Id, player2Id] = members.slice(0, 2);

  // Remove from queue
  await redis.srem(queueKey, player1Id, player2Id);

  // Create match
  await createMatch(io, player1Id, player2Id);
}

async function createMatch(io: Server, player1Id: string, player2Id: string) {
  const client = await pool.connect();

  try {
    await client.query('BEGIN');

    // Get random word
    const word = getRandomWord();

    // Deduct entry from both players (escrow)
    await client.query(
      'UPDATE users SET balance_cents = balance_cents - $1 WHERE id = $2',
      [ENTRY_AMOUNT_CENTS, player1Id]
    );
    await client.query(
      'UPDATE users SET balance_cents = balance_cents - $1 WHERE id = $2',
      [ENTRY_AMOUNT_CENTS, player2Id]
    );

    // Update last_game_date for both players
    const today = new Date().toISOString().split('T')[0]; // YYYY-MM-DD format
    await client.query(
      'UPDATE users SET last_game_date = $1 WHERE id = $2',
      [today, player1Id]
    );
    await client.query(
      'UPDATE users SET last_game_date = $1 WHERE id = $2',
      [today, player2Id]
    );

    // Create match record
    const matchResult = await client.query(
      `INSERT INTO matches (player1_id, player2_id, word, entry_amount_cents, status)
       VALUES ($1, $2, $3, $4, 'active')
       RETURNING id`,
      [player1Id, player2Id, word, ENTRY_AMOUNT_CENTS]
    );
    const matchId = matchResult.rows[0].id;

    // Create escrow transactions
    await client.query(
      `INSERT INTO transactions (user_id, type, amount_cents, match_id, description)
       VALUES ($1, 'escrow_hold', $2, $3, $4)`,
      [player1Id, -ENTRY_AMOUNT_CENTS, matchId, 'Match entry $5.00']
    );
    await client.query(
      `INSERT INTO transactions (user_id, type, amount_cents, match_id, description)
       VALUES ($1, 'escrow_hold', $2, $3, $4)`,
      [player2Id, -ENTRY_AMOUNT_CENTS, matchId, 'Match entry $5.00']
    );

    // Create match result placeholders
    await client.query(
      `INSERT INTO match_results (match_id, user_id) VALUES ($1, $2), ($1, $3)`,
      [matchId, player1Id, player2Id]
    );

    await client.query('COMMIT');

    // Get player names
    const namesResult = await pool.query(
      'SELECT id, display_name FROM users WHERE id IN ($1, $2)',
      [player1Id, player2Id]
    );
    const names = new Map(namesResult.rows.map(r => [r.id, r.display_name]));

    // Create in-memory match state
    const matchState: MatchState = {
      id: matchId,
      word,
      player1Id,
      player2Id,
      entryAmountCents: ENTRY_AMOUNT_CENTS,
      startedAt: null,
      createdAt: Date.now(),
      players: new Map([
        [player1Id, createPlayerState()],
        [player2Id, createPlayerState()],
      ]),
    };
    activeMatches.set(matchId, matchState);

    // Persist match state to Redis for recovery
    await saveMatchStateToRedis(matchState);

    // Set up match timeout (5 minutes)
    setupMatchTimeout(io, matchId);

    // Notify both players
    const player1SocketId = userToSocket.get(player1Id);
    const player2SocketId = userToSocket.get(player2Id);

    const matchFoundPayload = (opponentId: string) => ({
      matchId,
      opponent: {
        id: opponentId,
        name: names.get(opponentId),
      },
      // SECURITY: Word is NEVER sent to clients - only guess feedback is returned
      entryAmountCents: ENTRY_AMOUNT_CENTS,
      winnerPayout: WINNER_PAYOUT_CENTS, // $9.90
    });

    if (player1SocketId) {
      const socket = io.sockets.sockets.get(player1SocketId) as AuthenticatedSocket;
      if (socket) {
        socket.matchId = matchId;
        socket.emit('MATCH_FOUND', matchFoundPayload(player2Id));
      }
    }

    if (player2SocketId) {
      const socket = io.sockets.sockets.get(player2SocketId) as AuthenticatedSocket;
      if (socket) {
        socket.matchId = matchId;
        socket.emit('MATCH_FOUND', matchFoundPayload(player1Id));
      }
    }

    console.log(`Match ${matchId} created: ${player1Id} vs ${player2Id}`);
  } catch (error) {
    await client.query('ROLLBACK');
    console.error('Create match error:', error);

    // Return players to queue
    await redis.sadd('matchmaking:queue:500', player1Id, player2Id);
  } finally {
    client.release();
  }
}

function createPlayerState(): PlayerState {
  return {
    guesses: 0,
    startTime: null,
    endTime: null,
    backgroundEvents: 0,
    idleEvents: 0,
    invalidGuesses: 0,
    completed: false,
    forfeited: false,
  };
}

function calculateGuessResult(guess: string, word: string): string[] {
  const result = Array(5).fill('absent'); // gray
  const wordChars = word.split('');
  const guessChars = guess.split('');

  // First pass: correct positions (green)
  for (let i = 0; i < 5; i++) {
    if (guessChars[i] === wordChars[i]) {
      result[i] = 'correct';
      wordChars[i] = '$';
      guessChars[i] = '#';
    }
  }

  // Second pass: present but wrong position (yellow)
  for (let i = 0; i < 5; i++) {
    if (guessChars[i] !== '#') {
      const pos = wordChars.indexOf(guessChars[i]);
      if (pos >= 0) {
        result[i] = 'present';
        wordChars[pos] = '$';
      }
    }
  }

  return result;
}

async function checkMatchCompletion(io: Server, match: MatchState) {
  const player1State = match.players.get(match.player1Id)!;
  const player2State = match.players.get(match.player2Id)!;

  // Check if both done
  if (!player1State.completed || !player2State.completed) {
    return;
  }

  // CRITICAL: Acquire distributed lock to prevent race conditions
  // This ensures only one process handles match completion even if
  // both players complete simultaneously
  const lockAcquired = await acquireMatchCompletionLock(match.id);
  if (!lockAcquired) {
    console.log(`Match ${match.id} completion already being processed by another handler`);
    return;
  }

  try {
    // Double-check match hasn't already been completed (in case of race)
    const existingMatch = await pool.query(
      'SELECT status FROM matches WHERE id = $1',
      [match.id]
    );
    if (existingMatch.rows.length > 0 && existingMatch.rows[0].status === 'completed') {
      console.log(`Match ${match.id} already completed, skipping`);
      return;
    }

  // Calculate times
  const player1Time = player1State.endTime && player1State.startTime
    ? player1State.endTime - player1State.startTime
    : Infinity;
  const player2Time = player2State.endTime && player2State.startTime
    ? player2State.endTime - player2State.startTime
    : Infinity;

  // Create score objects (for compatibility)
  const player1Score = calculateTotalScore({
    timeMs: player1State.forfeited ? Infinity : player1Time,
    guesses: player1State.guesses,
    backgroundCount: player1State.backgroundEvents,
    idleCount: player1State.idleEvents,
    invalidGuessCount: player1State.invalidGuesses,
    completed: !player1State.forfeited && player1State.guesses <= 6 && player1Time < Infinity,
  });

  const player2Score = calculateTotalScore({
    timeMs: player2State.forfeited ? Infinity : player2Time,
    guesses: player2State.guesses,
    backgroundCount: player2State.backgroundEvents,
    idleCount: player2State.idleEvents,
    invalidGuessCount: player2State.invalidGuesses,
    completed: !player2State.forfeited && player2State.guesses <= 6 && player2Time < Infinity,
  });

  // Determine winner - TIME ONLY
  const { winnerId, reason } = determineWinner(
    {
      id: match.player1Id,
      score: player1Score,
      timeMs: player1Time,
      guesses: player1State.guesses,
      completed: !player1State.forfeited,
    },
    {
      id: match.player2Id,
      score: player2Score,
      timeMs: player2Time,
      guesses: player2State.guesses,
      completed: !player2State.forfeited,
    }
  );

  // Calculate payout
  const payout = calculatePayout(match.entryAmountCents);

  // Update database
  const client = await pool.connect();
  try {
    await client.query('BEGIN');

    // Update match
    await client.query(
      `UPDATE matches SET status = 'completed', winner_id = $1, completed_at = NOW()
       WHERE id = $2`,
      [winnerId, match.id]
    );

    // Update player 1 result
    await client.query(
      `UPDATE match_results SET
        guesses = $1, time_ms = $2, speed_score = 0, guess_score = 0,
        background_penalty = 0, idle_penalty = 0, invalid_spam_penalty = 0,
        total_score = $3, completed = $4, forfeited = $5
       WHERE match_id = $6 AND user_id = $7`,
      [
        player1State.guesses,
        player1Time === Infinity ? null : player1Time,
        player1Time === Infinity ? null : player1Time,
        !player1State.forfeited,
        player1State.forfeited,
        match.id,
        match.player1Id,
      ]
    );

    // Update player 2 result
    await client.query(
      `UPDATE match_results SET
        guesses = $1, time_ms = $2, speed_score = 0, guess_score = 0,
        background_penalty = 0, idle_penalty = 0, invalid_spam_penalty = 0,
        total_score = $3, completed = $4, forfeited = $5
       WHERE match_id = $6 AND user_id = $7`,
      [
        player2State.guesses,
        player2Time === Infinity ? null : player2Time,
        player2Time === Infinity ? null : player2Time,
        !player2State.forfeited,
        player2State.forfeited,
        match.id,
        match.player2Id,
      ]
    );

    // Credit winner
    if (winnerId) {
      await client.query(
        'UPDATE users SET coffee_credits_cents = coffee_credits_cents + $1 WHERE id = $2',
        [payout.winnerCreditsCents, winnerId]
      );

      await client.query(
        `INSERT INTO transactions (user_id, type, amount_cents, match_id, description)
         VALUES ($1, 'win_credit', $2, $3, $4)`,
        [winnerId, payout.winnerCreditsCents, match.id, 'Match win: $9.90 coffee credit']
      );

      // Record platform fee
      await client.query(
        `INSERT INTO transactions (user_id, type, amount_cents, match_id, description)
         VALUES ($1, 'platform_fee', $2, $3, $4)`,
        [winnerId, -payout.platformFeeCents, match.id, 'Platform fee: $0.10']
      );
    } else {
      // Tie - refund both players
      await client.query(
        'UPDATE users SET balance_cents = balance_cents + $1 WHERE id = $2',
        [ENTRY_AMOUNT_CENTS, match.player1Id]
      );
      await client.query(
        'UPDATE users SET balance_cents = balance_cents + $1 WHERE id = $2',
        [ENTRY_AMOUNT_CENTS, match.player2Id]
      );

      await client.query(
        `INSERT INTO transactions (user_id, type, amount_cents, match_id, description)
         VALUES ($1, 'escrow_release', $2, $3, $4)`,
        [match.player1Id, ENTRY_AMOUNT_CENTS, match.id, 'Match tie - refund']
      );
      await client.query(
        `INSERT INTO transactions (user_id, type, amount_cents, match_id, description)
         VALUES ($1, 'escrow_release', $2, $3, $4)`,
        [match.player2Id, ENTRY_AMOUNT_CENTS, match.id, 'Match tie - refund']
      );
    }

    await client.query('COMMIT');

    // Notify players
    const resultPayload = {
      matchId: match.id,
      word: match.word,
      winnerId,
      reason,
      player1: {
        id: match.player1Id,
        timeMs: player1Time === Infinity ? null : player1Time,
        guesses: player1State.guesses,
        completed: !player1State.forfeited,
      },
      player2: {
        id: match.player2Id,
        timeMs: player2Time === Infinity ? null : player2Time,
        guesses: player2State.guesses,
        completed: !player2State.forfeited,
      },
      payout: winnerId ? {
        winnerCreditsCents: payout.winnerCreditsCents,
        platformFeeCents: payout.platformFeeCents,
      } : null,
    };

    const player1SocketId = userToSocket.get(match.player1Id);
    const player2SocketId = userToSocket.get(match.player2Id);

    if (player1SocketId) {
      io.to(player1SocketId).emit('MATCH_RESULT', resultPayload);
    }
    if (player2SocketId) {
      io.to(player2SocketId).emit('MATCH_RESULT', resultPayload);
    }

    // Clean up in-memory state
    activeMatches.delete(match.id);

    // Clean up Redis state
    await deleteMatchStateFromRedis(match.id, match.player1Id, match.player2Id);

    // Clear timeout timer
    clearMatchTimeout(match.id);

    console.log(`Match ${match.id} completed. Winner: ${winnerId || 'tie (refunded)'}`);
  } catch (error) {
    await client.query('ROLLBACK');
    console.error('Complete match error:', error);
  } finally {
    client.release();
  }
  } catch (outerError) {
    console.error('Match completion outer error:', outerError);
  } finally {
    // CRITICAL: Always release the distributed lock
    await releaseMatchCompletionLock(match.id);
  }
}
