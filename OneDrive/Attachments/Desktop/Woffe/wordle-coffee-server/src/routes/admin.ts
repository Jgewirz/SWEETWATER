import { Router, Request, Response, NextFunction } from 'express';
import bcrypt from 'bcrypt';
import jwt from 'jsonwebtoken';
import { pool } from '../index.js';
import {
  sendRedemptionCompletedEmail,
  sendRedemptionFailedEmail,
} from '../services/email.js';

const router = Router();

// Admin JWT uses a separate secret for isolation
const ADMIN_JWT_SECRET = process.env.ADMIN_JWT_SECRET;
if (!ADMIN_JWT_SECRET) {
  throw new Error('ADMIN_JWT_SECRET environment variable is required');
}

// ============ Types ============

interface AdminRequest extends Request {
  admin?: { id: string; email: string; role: string };
}

interface AuditLogEntry {
  adminId: string;
  action: string;
  targetType?: string;
  targetId?: string;
  details?: Record<string, unknown>;
  ipAddress?: string;
}

// ============ Middleware ============

const adminAuthMiddleware = async (
  req: AdminRequest,
  res: Response,
  next: NextFunction
) => {
  const authHeader = req.headers.authorization;

  if (!authHeader || !authHeader.startsWith('Bearer ')) {
    return res.status(401).json({ error: 'Admin authentication required' });
  }

  const token = authHeader.split(' ')[1];

  try {
    const decoded = jwt.verify(token, ADMIN_JWT_SECRET!) as {
      id: string;
      email: string;
      role: string;
    };

    // Verify admin still exists and is active
    const result = await pool.query(
      'SELECT id, email, role, is_active FROM admin_users WHERE id = $1',
      [decoded.id]
    );

    if (result.rows.length === 0 || !result.rows[0].is_active) {
      return res.status(401).json({ error: 'Admin account not found or inactive' });
    }

    req.admin = decoded;
    next();
  } catch (error) {
    return res.status(401).json({ error: 'Invalid admin token' });
  }
};

// Super admin only middleware
const superAdminOnly = (req: AdminRequest, res: Response, next: NextFunction) => {
  if (req.admin?.role !== 'super_admin') {
    return res.status(403).json({ error: 'Super admin access required' });
  }
  next();
};

// ============ Audit Logging ============

async function logAdminAction(entry: AuditLogEntry): Promise<void> {
  try {
    await pool.query(
      `INSERT INTO admin_audit_log (admin_id, action, target_type, target_id, details, ip_address)
       VALUES ($1, $2, $3, $4, $5, $6)`,
      [
        entry.adminId,
        entry.action,
        entry.targetType || null,
        entry.targetId || null,
        entry.details ? JSON.stringify(entry.details) : null,
        entry.ipAddress || null,
      ]
    );
  } catch (error) {
    console.error('Failed to log admin action:', error);
  }
}

// ============ Admin Authentication ============

// Admin login
router.post('/login', async (req: Request, res: Response) => {
  const { email, password } = req.body;

  if (!email || !password) {
    return res.status(400).json({ error: 'Email and password required' });
  }

  try {
    const result = await pool.query(
      `SELECT id, email, password_hash, display_name, role, is_active
       FROM admin_users WHERE email = $1`,
      [email.toLowerCase()]
    );

    if (result.rows.length === 0) {
      return res.status(401).json({ error: 'Invalid credentials' });
    }

    const admin = result.rows[0];

    if (!admin.is_active) {
      return res.status(401).json({ error: 'Admin account is disabled' });
    }

    const validPassword = await bcrypt.compare(password, admin.password_hash);
    if (!validPassword) {
      return res.status(401).json({ error: 'Invalid credentials' });
    }

    // Update last login
    await pool.query(
      'UPDATE admin_users SET last_login_at = NOW() WHERE id = $1',
      [admin.id]
    );

    // Generate admin JWT (shorter expiry than user tokens)
    const token = jwt.sign(
      { id: admin.id, email: admin.email, role: admin.role },
      ADMIN_JWT_SECRET!,
      { expiresIn: '8h' } // 8 hour sessions for admins
    );

    // Log the login
    await logAdminAction({
      adminId: admin.id,
      action: 'admin_login',
      ipAddress: req.ip,
    });

    res.json({
      token,
      admin: {
        id: admin.id,
        email: admin.email,
        displayName: admin.display_name,
        role: admin.role,
      },
    });
  } catch (error) {
    console.error('Admin login error:', error);
    res.status(500).json({ error: 'Login failed' });
  }
});

// Get current admin profile
router.get('/me', adminAuthMiddleware, async (req: AdminRequest, res: Response) => {
  try {
    const result = await pool.query(
      `SELECT id, email, display_name, role, last_login_at, created_at
       FROM admin_users WHERE id = $1`,
      [req.admin!.id]
    );

    if (result.rows.length === 0) {
      return res.status(404).json({ error: 'Admin not found' });
    }

    const admin = result.rows[0];
    res.json({
      id: admin.id,
      email: admin.email,
      displayName: admin.display_name,
      role: admin.role,
      lastLoginAt: admin.last_login_at,
      createdAt: admin.created_at,
    });
  } catch (error) {
    console.error('Get admin profile error:', error);
    res.status(500).json({ error: 'Failed to get profile' });
  }
});

// ============ Redemption Management ============

// List redemptions with filtering
router.get('/redemptions', adminAuthMiddleware, async (req: AdminRequest, res: Response) => {
  const { status, limit = 50, offset = 0 } = req.query;

  try {
    let query = `
      SELECT r.*, u.email as user_email_current, u.display_name as user_display_name
      FROM redemptions r
      JOIN users u ON r.user_id = u.id
    `;
    const params: (string | number)[] = [];
    let paramIndex = 1;

    if (status) {
      query += ` WHERE r.status = $${paramIndex}`;
      params.push(status as string);
      paramIndex++;
    }

    query += ` ORDER BY r.created_at DESC LIMIT $${paramIndex} OFFSET $${paramIndex + 1}`;
    params.push(Number(limit), Number(offset));

    const result = await pool.query(query, params);

    // Get total count
    let countQuery = 'SELECT COUNT(*) FROM redemptions';
    const countParams: string[] = [];
    if (status) {
      countQuery += ' WHERE status = $1';
      countParams.push(status as string);
    }
    const countResult = await pool.query(countQuery, countParams);

    res.json({
      redemptions: result.rows.map(row => ({
        id: row.id,
        userId: row.user_id,
        userEmail: row.user_email_current,
        userDisplayName: row.user_display_name,
        amountCents: row.amount_cents,
        provider: row.provider,
        status: row.status,
        giftCardCode: row.gift_card_code,
        notes: row.notes,
        failureReason: row.failure_reason,
        createdAt: row.created_at,
        processedAt: row.processed_at,
        processedBy: row.processed_by,
      })),
      total: parseInt(countResult.rows[0].count),
      limit: Number(limit),
      offset: Number(offset),
    });
  } catch (error) {
    console.error('List redemptions error:', error);
    res.status(500).json({ error: 'Failed to list redemptions' });
  }
});

// Get single redemption details
router.get('/redemptions/:id', adminAuthMiddleware, async (req: AdminRequest, res: Response) => {
  try {
    const result = await pool.query(
      `SELECT r.*, u.email as user_email_current, u.display_name as user_display_name,
              u.coffee_credits_cents as user_current_credits
       FROM redemptions r
       JOIN users u ON r.user_id = u.id
       WHERE r.id = $1`,
      [req.params.id]
    );

    if (result.rows.length === 0) {
      return res.status(404).json({ error: 'Redemption not found' });
    }

    const row = result.rows[0];
    res.json({
      id: row.id,
      userId: row.user_id,
      userEmail: row.user_email_current,
      userDisplayName: row.user_display_name,
      userCurrentCredits: row.user_current_credits,
      amountCents: row.amount_cents,
      provider: row.provider,
      status: row.status,
      giftCardCode: row.gift_card_code,
      notes: row.notes,
      failureReason: row.failure_reason,
      createdAt: row.created_at,
      processedAt: row.processed_at,
      processedBy: row.processed_by,
    });
  } catch (error) {
    console.error('Get redemption error:', error);
    res.status(500).json({ error: 'Failed to get redemption' });
  }
});

// Mark redemption as processing
router.post('/redemptions/:id/process', adminAuthMiddleware, async (req: AdminRequest, res: Response) => {
  try {
    const result = await pool.query(
      `UPDATE redemptions
       SET status = 'processing', processed_by = $1
       WHERE id = $2 AND status = 'pending'
       RETURNING *`,
      [req.admin!.id, req.params.id]
    );

    if (result.rows.length === 0) {
      return res.status(400).json({ error: 'Redemption not found or not in pending status' });
    }

    await logAdminAction({
      adminId: req.admin!.id,
      action: 'redemption_processing',
      targetType: 'redemption',
      targetId: req.params.id,
      ipAddress: req.ip,
    });

    res.json({ success: true, redemption: result.rows[0] });
  } catch (error) {
    console.error('Process redemption error:', error);
    res.status(500).json({ error: 'Failed to process redemption' });
  }
});

// Complete redemption with gift card code
router.post('/redemptions/:id/complete', adminAuthMiddleware, async (req: AdminRequest, res: Response) => {
  const { giftCardCode, notes } = req.body;

  if (!giftCardCode) {
    return res.status(400).json({ error: 'Gift card code is required' });
  }

  const client = await pool.connect();

  try {
    await client.query('BEGIN');

    const result = await client.query(
      `UPDATE redemptions
       SET status = 'completed', gift_card_code = $1, notes = $2,
           processed_at = NOW(), processed_by = $3
       WHERE id = $4 AND status IN ('pending', 'processing')
       RETURNING *`,
      [giftCardCode, notes || null, req.admin!.id, req.params.id]
    );

    if (result.rows.length === 0) {
      await client.query('ROLLBACK');
      return res.status(400).json({ error: 'Redemption not found or already completed/failed' });
    }

    await client.query('COMMIT');

    await logAdminAction({
      adminId: req.admin!.id,
      action: 'redemption_completed',
      targetType: 'redemption',
      targetId: req.params.id,
      details: { giftCardCode: '***REDACTED***' },
      ipAddress: req.ip,
    });

    const redemption = result.rows[0];

    // Get user details for email
    const userResult = await pool.query(
      'SELECT email, display_name FROM users WHERE id = $1',
      [redemption.user_id]
    );

    if (userResult.rows.length > 0) {
      const { email, display_name } = userResult.rows[0];
      // Send email with gift card code (async, don't block response)
      sendRedemptionCompletedEmail(
        email,
        display_name,
        redemption.amount_cents,
        redemption.provider,
        giftCardCode
      ).catch(err => {
        console.error('Failed to send redemption completed email:', err);
      });
    }

    res.json({ success: true, redemption });
  } catch (error) {
    await client.query('ROLLBACK');
    console.error('Complete redemption error:', error);
    res.status(500).json({ error: 'Failed to complete redemption' });
  } finally {
    client.release();
  }
});

// Fail redemption (refund credits)
router.post('/redemptions/:id/fail', adminAuthMiddleware, async (req: AdminRequest, res: Response) => {
  const { reason, refundCredits = true } = req.body;

  if (!reason) {
    return res.status(400).json({ error: 'Failure reason is required' });
  }

  const client = await pool.connect();

  try {
    await client.query('BEGIN');

    // Get redemption details
    const redemptionResult = await client.query(
      'SELECT * FROM redemptions WHERE id = $1 AND status IN ($2, $3)',
      [req.params.id, 'pending', 'processing']
    );

    if (redemptionResult.rows.length === 0) {
      await client.query('ROLLBACK');
      return res.status(400).json({ error: 'Redemption not found or already completed/failed' });
    }

    const redemption = redemptionResult.rows[0];

    // Update redemption status
    await client.query(
      `UPDATE redemptions
       SET status = 'failed', failure_reason = $1, processed_at = NOW(), processed_by = $2
       WHERE id = $3`,
      [reason, req.admin!.id, req.params.id]
    );

    // Refund credits if requested
    if (refundCredits) {
      await client.query(
        'UPDATE users SET coffee_credits_cents = coffee_credits_cents + $1 WHERE id = $2',
        [redemption.amount_cents, redemption.user_id]
      );

      // Record refund transaction
      await client.query(
        `INSERT INTO transactions (user_id, type, amount_cents, description)
         VALUES ($1, 'redemption', $2, $3)`,
        [redemption.user_id, redemption.amount_cents, `Redemption refund: ${reason}`]
      );
    }

    await client.query('COMMIT');

    await logAdminAction({
      adminId: req.admin!.id,
      action: 'redemption_failed',
      targetType: 'redemption',
      targetId: req.params.id,
      details: { reason, refundCredits },
      ipAddress: req.ip,
    });

    // Get user details for email
    const userResult = await pool.query(
      'SELECT email, display_name FROM users WHERE id = $1',
      [redemption.user_id]
    );

    if (userResult.rows.length > 0) {
      const { email, display_name } = userResult.rows[0];
      // Send failure notification email (async, don't block response)
      sendRedemptionFailedEmail(
        email,
        display_name,
        redemption.amount_cents,
        redemption.provider,
        reason,
        refundCredits
      ).catch(err => {
        console.error('Failed to send redemption failed email:', err);
      });
    }

    res.json({ success: true, refunded: refundCredits });
  } catch (error) {
    await client.query('ROLLBACK');
    console.error('Fail redemption error:', error);
    res.status(500).json({ error: 'Failed to process failure' });
  } finally {
    client.release();
  }
});

// ============ User Management ============

// List users with search and filters
router.get('/users', adminAuthMiddleware, async (req: AdminRequest, res: Response) => {
  const { search, suspended, limit = 50, offset = 0 } = req.query;

  try {
    let query = `
      SELECT id, email, display_name, balance_cents, coffee_credits_cents,
             last_game_date, suspended_at, suspension_reason, created_at
      FROM users
      WHERE 1=1
    `;
    const params: (string | number | boolean)[] = [];
    let paramIndex = 1;

    if (search) {
      query += ` AND (email ILIKE $${paramIndex} OR display_name ILIKE $${paramIndex})`;
      params.push(`%${search}%`);
      paramIndex++;
    }

    if (suspended === 'true') {
      query += ` AND suspended_at IS NOT NULL`;
    } else if (suspended === 'false') {
      query += ` AND suspended_at IS NULL`;
    }

    query += ` ORDER BY created_at DESC LIMIT $${paramIndex} OFFSET $${paramIndex + 1}`;
    params.push(Number(limit), Number(offset));

    const result = await pool.query(query, params);

    // Get total count
    let countQuery = 'SELECT COUNT(*) FROM users WHERE 1=1';
    const countParams: string[] = [];
    let countParamIndex = 1;

    if (search) {
      countQuery += ` AND (email ILIKE $${countParamIndex} OR display_name ILIKE $${countParamIndex})`;
      countParams.push(`%${search}%`);
      countParamIndex++;
    }
    if (suspended === 'true') {
      countQuery += ` AND suspended_at IS NOT NULL`;
    } else if (suspended === 'false') {
      countQuery += ` AND suspended_at IS NULL`;
    }

    const countResult = await pool.query(countQuery, countParams);

    res.json({
      users: result.rows.map(row => ({
        id: row.id,
        email: row.email,
        displayName: row.display_name,
        balanceCents: row.balance_cents,
        coffeeCreditsCents: row.coffee_credits_cents,
        lastGameDate: row.last_game_date,
        suspendedAt: row.suspended_at,
        suspensionReason: row.suspension_reason,
        createdAt: row.created_at,
      })),
      total: parseInt(countResult.rows[0].count),
      limit: Number(limit),
      offset: Number(offset),
    });
  } catch (error) {
    console.error('List users error:', error);
    res.status(500).json({ error: 'Failed to list users' });
  }
});

// Get user details with match history
router.get('/users/:id', adminAuthMiddleware, async (req: AdminRequest, res: Response) => {
  try {
    // Get user
    const userResult = await pool.query(
      `SELECT id, email, display_name, balance_cents, coffee_credits_cents,
              last_game_date, suspended_at, suspension_reason, created_at
       FROM users WHERE id = $1`,
      [req.params.id]
    );

    if (userResult.rows.length === 0) {
      return res.status(404).json({ error: 'User not found' });
    }

    const user = userResult.rows[0];

    // Get match history
    const matchesResult = await pool.query(
      `SELECT m.id, m.word, m.status, m.winner_id, m.created_at, m.completed_at,
              mr.guesses, mr.time_ms, mr.completed, mr.forfeited,
              CASE WHEN m.player1_id = $1 THEN m.player2_id ELSE m.player1_id END as opponent_id
       FROM matches m
       JOIN match_results mr ON m.id = mr.match_id AND mr.user_id = $1
       WHERE m.player1_id = $1 OR m.player2_id = $1
       ORDER BY m.created_at DESC
       LIMIT 20`,
      [req.params.id]
    );

    // Get transaction history
    const transactionsResult = await pool.query(
      `SELECT id, type, amount_cents, description, created_at
       FROM transactions WHERE user_id = $1
       ORDER BY created_at DESC LIMIT 20`,
      [req.params.id]
    );

    // Calculate stats
    const statsResult = await pool.query(
      `SELECT
         COUNT(*) FILTER (WHERE m.winner_id = $1) as wins,
         COUNT(*) FILTER (WHERE m.winner_id IS NOT NULL AND m.winner_id != $1) as losses,
         COUNT(*) FILTER (WHERE m.winner_id IS NULL AND m.status = 'completed') as ties,
         AVG(mr.time_ms) FILTER (WHERE mr.completed = true) as avg_time_ms
       FROM matches m
       JOIN match_results mr ON m.id = mr.match_id AND mr.user_id = $1
       WHERE m.status = 'completed'`,
      [req.params.id]
    );

    const stats = statsResult.rows[0];

    res.json({
      user: {
        id: user.id,
        email: user.email,
        displayName: user.display_name,
        balanceCents: user.balance_cents,
        coffeeCreditsCents: user.coffee_credits_cents,
        lastGameDate: user.last_game_date,
        suspendedAt: user.suspended_at,
        suspensionReason: user.suspension_reason,
        createdAt: user.created_at,
      },
      stats: {
        wins: parseInt(stats.wins) || 0,
        losses: parseInt(stats.losses) || 0,
        ties: parseInt(stats.ties) || 0,
        avgTimeMs: stats.avg_time_ms ? Math.round(parseFloat(stats.avg_time_ms)) : null,
      },
      recentMatches: matchesResult.rows,
      recentTransactions: transactionsResult.rows,
    });
  } catch (error) {
    console.error('Get user error:', error);
    res.status(500).json({ error: 'Failed to get user' });
  }
});

// Suspend user
router.post('/users/:id/suspend', adminAuthMiddleware, async (req: AdminRequest, res: Response) => {
  const { reason } = req.body;

  if (!reason) {
    return res.status(400).json({ error: 'Suspension reason is required' });
  }

  try {
    const result = await pool.query(
      `UPDATE users
       SET suspended_at = NOW(), suspension_reason = $1, suspended_by = $2
       WHERE id = $3 AND suspended_at IS NULL
       RETURNING id, email, display_name`,
      [reason, req.admin!.id, req.params.id]
    );

    if (result.rows.length === 0) {
      return res.status(400).json({ error: 'User not found or already suspended' });
    }

    await logAdminAction({
      adminId: req.admin!.id,
      action: 'user_suspended',
      targetType: 'user',
      targetId: req.params.id,
      details: { reason },
      ipAddress: req.ip,
    });

    res.json({ success: true, user: result.rows[0] });
  } catch (error) {
    console.error('Suspend user error:', error);
    res.status(500).json({ error: 'Failed to suspend user' });
  }
});

// Unsuspend user
router.post('/users/:id/unsuspend', adminAuthMiddleware, async (req: AdminRequest, res: Response) => {
  try {
    const result = await pool.query(
      `UPDATE users
       SET suspended_at = NULL, suspension_reason = NULL, suspended_by = NULL
       WHERE id = $1 AND suspended_at IS NOT NULL
       RETURNING id, email, display_name`,
      [req.params.id]
    );

    if (result.rows.length === 0) {
      return res.status(400).json({ error: 'User not found or not suspended' });
    }

    await logAdminAction({
      adminId: req.admin!.id,
      action: 'user_unsuspended',
      targetType: 'user',
      targetId: req.params.id,
      ipAddress: req.ip,
    });

    res.json({ success: true, user: result.rows[0] });
  } catch (error) {
    console.error('Unsuspend user error:', error);
    res.status(500).json({ error: 'Failed to unsuspend user' });
  }
});

// Manual balance adjustment
router.post('/users/:id/adjust-balance', adminAuthMiddleware, async (req: AdminRequest, res: Response) => {
  const { amountCents, type, reason } = req.body;

  if (!amountCents || !type || !reason) {
    return res.status(400).json({ error: 'amountCents, type, and reason are required' });
  }

  if (!['balance', 'credits'].includes(type)) {
    return res.status(400).json({ error: 'type must be "balance" or "credits"' });
  }

  const client = await pool.connect();

  try {
    await client.query('BEGIN');

    // SECURITY: Use explicit conditional queries instead of dynamic column names
    // This eliminates any SQL injection risk from the type parameter
    let result;
    let newBalance: number;

    if (type === 'balance') {
      result = await client.query(
        `UPDATE users SET balance_cents = balance_cents + $1
         WHERE id = $2
         RETURNING id, email, balance_cents`,
        [amountCents, req.params.id]
      );
      newBalance = result.rows[0]?.balance_cents;
    } else {
      // type === 'credits' (validated above)
      result = await client.query(
        `UPDATE users SET coffee_credits_cents = coffee_credits_cents + $1
         WHERE id = $2
         RETURNING id, email, coffee_credits_cents`,
        [amountCents, req.params.id]
      );
      newBalance = result.rows[0]?.coffee_credits_cents;
    }

    if (result.rows.length === 0) {
      await client.query('ROLLBACK');
      return res.status(404).json({ error: 'User not found' });
    }

    // Check for negative balance
    if (newBalance < 0) {
      await client.query('ROLLBACK');
      return res.status(400).json({ error: 'Adjustment would result in negative balance' });
    }

    // Record transaction
    await client.query(
      `INSERT INTO transactions (user_id, type, amount_cents, description)
       VALUES ($1, 'deposit', $2, $3)`,
      [req.params.id, amountCents, `Admin adjustment: ${reason}`]
    );

    await client.query('COMMIT');

    await logAdminAction({
      adminId: req.admin!.id,
      action: 'balance_adjusted',
      targetType: 'user',
      targetId: req.params.id,
      details: { amountCents, type, reason },
      ipAddress: req.ip,
    });

    res.json({
      success: true,
      newBalance,
    });
  } catch (error) {
    await client.query('ROLLBACK');
    console.error('Adjust balance error:', error);
    res.status(500).json({ error: 'Failed to adjust balance' });
  } finally {
    client.release();
  }
});

// ============ Analytics & Stats ============

// Dashboard stats
router.get('/stats', adminAuthMiddleware, async (req: AdminRequest, res: Response) => {
  try {
    // User stats
    const userStats = await pool.query(`
      SELECT
        COUNT(*) as total_users,
        COUNT(*) FILTER (WHERE created_at > NOW() - INTERVAL '24 hours') as new_users_24h,
        COUNT(*) FILTER (WHERE created_at > NOW() - INTERVAL '7 days') as new_users_7d,
        COUNT(*) FILTER (WHERE suspended_at IS NOT NULL) as suspended_users
      FROM users
    `);

    // Match stats
    const matchStats = await pool.query(`
      SELECT
        COUNT(*) as total_matches,
        COUNT(*) FILTER (WHERE created_at > NOW() - INTERVAL '24 hours') as matches_24h,
        COUNT(*) FILTER (WHERE created_at > NOW() - INTERVAL '7 days') as matches_7d,
        COUNT(*) FILTER (WHERE status = 'active') as active_matches
      FROM matches
    `);

    // Revenue stats (platform fees)
    const revenueStats = await pool.query(`
      SELECT
        COALESCE(SUM(ABS(amount_cents)), 0) as total_platform_fees,
        COALESCE(SUM(ABS(amount_cents)) FILTER (WHERE created_at > NOW() - INTERVAL '24 hours'), 0) as fees_24h,
        COALESCE(SUM(ABS(amount_cents)) FILTER (WHERE created_at > NOW() - INTERVAL '7 days'), 0) as fees_7d
      FROM transactions WHERE type = 'platform_fee'
    `);

    // Redemption stats
    const redemptionStats = await pool.query(`
      SELECT
        COUNT(*) FILTER (WHERE status = 'pending') as pending_redemptions,
        COUNT(*) FILTER (WHERE status = 'processing') as processing_redemptions,
        COUNT(*) FILTER (WHERE status = 'completed') as completed_redemptions,
        COALESCE(SUM(amount_cents) FILTER (WHERE status = 'completed'), 0) as total_redeemed_cents
      FROM redemptions
    `);

    // Deposit stats
    const depositStats = await pool.query(`
      SELECT
        COALESCE(SUM(amount_cents), 0) as total_deposits,
        COALESCE(SUM(amount_cents) FILTER (WHERE created_at > NOW() - INTERVAL '24 hours'), 0) as deposits_24h,
        COALESCE(SUM(amount_cents) FILTER (WHERE created_at > NOW() - INTERVAL '7 days'), 0) as deposits_7d
      FROM transactions WHERE type = 'deposit'
    `);

    res.json({
      users: {
        total: parseInt(userStats.rows[0].total_users),
        new24h: parseInt(userStats.rows[0].new_users_24h),
        new7d: parseInt(userStats.rows[0].new_users_7d),
        suspended: parseInt(userStats.rows[0].suspended_users),
      },
      matches: {
        total: parseInt(matchStats.rows[0].total_matches),
        last24h: parseInt(matchStats.rows[0].matches_24h),
        last7d: parseInt(matchStats.rows[0].matches_7d),
        active: parseInt(matchStats.rows[0].active_matches),
      },
      revenue: {
        totalPlatformFeesCents: parseInt(revenueStats.rows[0].total_platform_fees),
        fees24hCents: parseInt(revenueStats.rows[0].fees_24h),
        fees7dCents: parseInt(revenueStats.rows[0].fees_7d),
      },
      redemptions: {
        pending: parseInt(redemptionStats.rows[0].pending_redemptions),
        processing: parseInt(redemptionStats.rows[0].processing_redemptions),
        completed: parseInt(redemptionStats.rows[0].completed_redemptions),
        totalRedeemedCents: parseInt(redemptionStats.rows[0].total_redeemed_cents),
      },
      deposits: {
        totalCents: parseInt(depositStats.rows[0].total_deposits),
        last24hCents: parseInt(depositStats.rows[0].deposits_24h),
        last7dCents: parseInt(depositStats.rows[0].deposits_7d),
      },
    });
  } catch (error) {
    console.error('Get stats error:', error);
    res.status(500).json({ error: 'Failed to get stats' });
  }
});

// Recent matches
router.get('/matches', adminAuthMiddleware, async (req: AdminRequest, res: Response) => {
  const { limit = 50, offset = 0 } = req.query;

  try {
    const result = await pool.query(
      `SELECT m.*,
              u1.email as player1_email, u1.display_name as player1_name,
              u2.email as player2_email, u2.display_name as player2_name
       FROM matches m
       JOIN users u1 ON m.player1_id = u1.id
       JOIN users u2 ON m.player2_id = u2.id
       ORDER BY m.created_at DESC
       LIMIT $1 OFFSET $2`,
      [Number(limit), Number(offset)]
    );

    const countResult = await pool.query('SELECT COUNT(*) FROM matches');

    res.json({
      matches: result.rows.map(row => ({
        id: row.id,
        player1: { id: row.player1_id, email: row.player1_email, name: row.player1_name },
        player2: { id: row.player2_id, email: row.player2_email, name: row.player2_name },
        word: row.word,
        status: row.status,
        winnerId: row.winner_id,
        entryAmountCents: row.entry_amount_cents,
        createdAt: row.created_at,
        completedAt: row.completed_at,
      })),
      total: parseInt(countResult.rows[0].count),
      limit: Number(limit),
      offset: Number(offset),
    });
  } catch (error) {
    console.error('List matches error:', error);
    res.status(500).json({ error: 'Failed to list matches' });
  }
});

// Audit log
router.get('/audit-log', adminAuthMiddleware, async (req: AdminRequest, res: Response) => {
  const { adminId, action, limit = 50, offset = 0 } = req.query;

  try {
    let query = `
      SELECT al.*, au.email as admin_email, au.display_name as admin_name
      FROM admin_audit_log al
      JOIN admin_users au ON al.admin_id = au.id
      WHERE 1=1
    `;
    const params: (string | number)[] = [];
    let paramIndex = 1;

    if (adminId) {
      query += ` AND al.admin_id = $${paramIndex}`;
      params.push(adminId as string);
      paramIndex++;
    }

    if (action) {
      query += ` AND al.action = $${paramIndex}`;
      params.push(action as string);
      paramIndex++;
    }

    query += ` ORDER BY al.created_at DESC LIMIT $${paramIndex} OFFSET $${paramIndex + 1}`;
    params.push(Number(limit), Number(offset));

    const result = await pool.query(query, params);

    res.json({
      entries: result.rows.map(row => ({
        id: row.id,
        admin: { id: row.admin_id, email: row.admin_email, name: row.admin_name },
        action: row.action,
        targetType: row.target_type,
        targetId: row.target_id,
        details: row.details,
        ipAddress: row.ip_address,
        createdAt: row.created_at,
      })),
      limit: Number(limit),
      offset: Number(offset),
    });
  } catch (error) {
    console.error('Get audit log error:', error);
    res.status(500).json({ error: 'Failed to get audit log' });
  }
});

// ============ Admin User Management (Super Admin Only) ============

// Create new admin (super admin only)
router.post('/admins', adminAuthMiddleware, superAdminOnly, async (req: AdminRequest, res: Response) => {
  const { email, password, displayName, role = 'admin' } = req.body;

  if (!email || !password || !displayName) {
    return res.status(400).json({ error: 'email, password, and displayName are required' });
  }

  if (password.length < 12) {
    return res.status(400).json({ error: 'Admin password must be at least 12 characters' });
  }

  try {
    // Check if email exists
    const existing = await pool.query('SELECT id FROM admin_users WHERE email = $1', [email.toLowerCase()]);
    if (existing.rows.length > 0) {
      return res.status(400).json({ error: 'Email already registered' });
    }

    const passwordHash = await bcrypt.hash(password, 12); // Higher cost for admin passwords

    const result = await pool.query(
      `INSERT INTO admin_users (email, password_hash, display_name, role)
       VALUES ($1, $2, $3, $4)
       RETURNING id, email, display_name, role, created_at`,
      [email.toLowerCase(), passwordHash, displayName, role]
    );

    await logAdminAction({
      adminId: req.admin!.id,
      action: 'admin_created',
      targetType: 'admin',
      targetId: result.rows[0].id,
      details: { email: email.toLowerCase(), role },
      ipAddress: req.ip,
    });

    res.status(201).json({
      admin: {
        id: result.rows[0].id,
        email: result.rows[0].email,
        displayName: result.rows[0].display_name,
        role: result.rows[0].role,
        createdAt: result.rows[0].created_at,
      },
    });
  } catch (error) {
    console.error('Create admin error:', error);
    res.status(500).json({ error: 'Failed to create admin' });
  }
});

// ============ KYC Verification Management ============

// List pending KYC verifications
router.get('/kyc', adminAuthMiddleware, async (req: AdminRequest, res: Response) => {
  const { status, limit = 50, offset = 0 } = req.query;

  try {
    let query = `
      SELECT k.*, u.email as user_email, u.display_name as user_display_name,
             u.total_redeemed_cents
      FROM kyc_verifications k
      JOIN users u ON k.user_id = u.id
    `;
    const params: (string | number)[] = [];
    let paramIndex = 1;

    if (status) {
      query += ` WHERE k.status = $${paramIndex}`;
      params.push(status as string);
      paramIndex++;
    }

    query += ` ORDER BY k.created_at DESC LIMIT $${paramIndex} OFFSET $${paramIndex + 1}`;
    params.push(Number(limit), Number(offset));

    const result = await pool.query(query, params);

    res.json({
      verifications: result.rows.map(row => ({
        id: row.id,
        userId: row.user_id,
        userEmail: row.user_email,
        userDisplayName: row.user_display_name,
        userTotalRedeemed: row.total_redeemed_cents,
        status: row.status,
        verificationMethod: row.verification_method,
        fullLegalName: row.full_legal_name,
        createdAt: row.created_at,
        reviewedAt: row.reviewed_at,
        rejectionReason: row.rejection_reason,
      })),
      limit: Number(limit),
      offset: Number(offset),
    });
  } catch (error) {
    console.error('List KYC error:', error);
    res.status(500).json({ error: 'Failed to list verifications' });
  }
});

// Approve KYC verification
router.post('/kyc/:id/approve', adminAuthMiddleware, async (req: AdminRequest, res: Response) => {
  const { notes } = req.body;

  const client = await pool.connect();

  try {
    await client.query('BEGIN');

    // Get verification
    const verificationResult = await client.query(
      'SELECT * FROM kyc_verifications WHERE id = $1 AND status = $2',
      [req.params.id, 'pending']
    );

    if (verificationResult.rows.length === 0) {
      await client.query('ROLLBACK');
      return res.status(400).json({ error: 'Verification not found or not pending' });
    }

    const verification = verificationResult.rows[0];

    // Update verification
    await client.query(
      `UPDATE kyc_verifications
       SET status = 'approved', reviewed_by = $1, reviewed_at = NOW(), notes = $2
       WHERE id = $3`,
      [req.admin!.id, notes || null, req.params.id]
    );

    // Update user's KYC status
    await client.query(
      `UPDATE users
       SET kyc_verified = TRUE, kyc_verified_at = NOW(), kyc_verification_method = $1
       WHERE id = $2`,
      [verification.verification_method, verification.user_id]
    );

    await client.query('COMMIT');

    await logAdminAction({
      adminId: req.admin!.id,
      action: 'kyc_approved',
      targetType: 'kyc',
      targetId: req.params.id,
      details: { userId: verification.user_id },
      ipAddress: req.ip,
    });

    res.json({ success: true, message: 'KYC verification approved' });
  } catch (error) {
    await client.query('ROLLBACK');
    console.error('Approve KYC error:', error);
    res.status(500).json({ error: 'Failed to approve verification' });
  } finally {
    client.release();
  }
});

// Reject KYC verification
router.post('/kyc/:id/reject', adminAuthMiddleware, async (req: AdminRequest, res: Response) => {
  const { reason } = req.body;

  if (!reason) {
    return res.status(400).json({ error: 'Rejection reason is required' });
  }

  try {
    const result = await pool.query(
      `UPDATE kyc_verifications
       SET status = 'rejected', reviewed_by = $1, reviewed_at = NOW(), rejection_reason = $2
       WHERE id = $3 AND status = 'pending'
       RETURNING user_id`,
      [req.admin!.id, reason, req.params.id]
    );

    if (result.rows.length === 0) {
      return res.status(400).json({ error: 'Verification not found or not pending' });
    }

    await logAdminAction({
      adminId: req.admin!.id,
      action: 'kyc_rejected',
      targetType: 'kyc',
      targetId: req.params.id,
      details: { userId: result.rows[0].user_id, reason },
      ipAddress: req.ip,
    });

    res.json({ success: true, message: 'KYC verification rejected' });
  } catch (error) {
    console.error('Reject KYC error:', error);
    res.status(500).json({ error: 'Failed to reject verification' });
  }
});

// ============ Fraud Flag Management ============

// List flagged users
router.get('/flagged-users', adminAuthMiddleware, async (req: AdminRequest, res: Response) => {
  try {
    const result = await pool.query(
      `SELECT u.id, u.email, u.display_name, u.flag_reason, u.flagged_at,
              u.total_redeemed_cents, u.coffee_credits_cents,
              (SELECT COUNT(*) FROM matches WHERE (player1_id = u.id OR player2_id = u.id) AND status = 'completed') as total_matches,
              (SELECT COUNT(*) FROM matches WHERE winner_id = u.id) as total_wins
       FROM users u
       WHERE u.flagged_for_review = TRUE
       ORDER BY u.flagged_at DESC`
    );

    res.json({
      users: result.rows.map(row => ({
        id: row.id,
        email: row.email,
        displayName: row.display_name,
        flagReason: row.flag_reason,
        flaggedAt: row.flagged_at,
        totalRedeemedCents: row.total_redeemed_cents,
        coffeeCreditsCents: row.coffee_credits_cents,
        totalMatches: parseInt(row.total_matches),
        totalWins: parseInt(row.total_wins),
        winRate: row.total_matches > 0
          ? ((parseInt(row.total_wins) / parseInt(row.total_matches)) * 100).toFixed(1) + '%'
          : 'N/A',
      })),
    });
  } catch (error) {
    console.error('List flagged users error:', error);
    res.status(500).json({ error: 'Failed to list flagged users' });
  }
});

// Clear user flag
router.post('/users/:id/clear-flag', adminAuthMiddleware, async (req: AdminRequest, res: Response) => {
  const { notes } = req.body;

  try {
    const result = await pool.query(
      `UPDATE users
       SET flagged_for_review = FALSE, flag_reason = NULL, flagged_at = NULL
       WHERE id = $1 AND flagged_for_review = TRUE
       RETURNING id, email`,
      [req.params.id]
    );

    if (result.rows.length === 0) {
      return res.status(400).json({ error: 'User not found or not flagged' });
    }

    await logAdminAction({
      adminId: req.admin!.id,
      action: 'flag_cleared',
      targetType: 'user',
      targetId: req.params.id,
      details: { notes },
      ipAddress: req.ip,
    });

    res.json({ success: true, message: 'User flag cleared' });
  } catch (error) {
    console.error('Clear flag error:', error);
    res.status(500).json({ error: 'Failed to clear flag' });
  }
});

// Manually flag a user
router.post('/users/:id/flag', adminAuthMiddleware, async (req: AdminRequest, res: Response) => {
  const { reason } = req.body;

  if (!reason) {
    return res.status(400).json({ error: 'Flag reason is required' });
  }

  try {
    const result = await pool.query(
      `UPDATE users
       SET flagged_for_review = TRUE, flag_reason = $1, flagged_at = NOW(), flagged_by = $2
       WHERE id = $3
       RETURNING id, email`,
      [reason, req.admin!.id, req.params.id]
    );

    if (result.rows.length === 0) {
      return res.status(404).json({ error: 'User not found' });
    }

    await logAdminAction({
      adminId: req.admin!.id,
      action: 'user_flagged',
      targetType: 'user',
      targetId: req.params.id,
      details: { reason },
      ipAddress: req.ip,
    });

    res.json({ success: true, message: 'User flagged for review' });
  } catch (error) {
    console.error('Flag user error:', error);
    res.status(500).json({ error: 'Failed to flag user' });
  }
});

export default router;
