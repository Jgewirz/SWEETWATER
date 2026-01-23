import { Router, Request, Response } from 'express';
import Stripe from 'stripe';
import { pool } from '../index.js';
import { authMiddleware, AuthRequest } from './auth.js';
import {
  sendRedemptionSubmittedEmail,
  sendAdminRedemptionNotification,
} from '../services/email.js';

const router = Router();

// SECURITY: Stripe secret key must be set - fail fast if missing
const STRIPE_SECRET_KEY = process.env.STRIPE_SECRET_KEY;
if (!STRIPE_SECRET_KEY) {
  throw new Error('STRIPE_SECRET_KEY environment variable is required');
}

const stripe = new Stripe(STRIPE_SECRET_KEY, {
  apiVersion: '2023-10-16',
});

// Get wallet balance
router.get('/balance', authMiddleware, async (req: AuthRequest, res: Response) => {
  try {
    const result = await pool.query(
      'SELECT balance_cents, coffee_credits_cents FROM users WHERE id = $1',
      [req.user!.id]
    );

    if (result.rows.length === 0) {
      return res.status(404).json({ error: 'User not found' });
    }

    res.json({
      balanceCents: result.rows[0].balance_cents,
      coffeeCreditsCents: result.rows[0].coffee_credits_cents,
    });
  } catch (error) {
    console.error('Get balance error:', error);
    res.status(500).json({ error: 'Failed to get balance' });
  }
});

// Create payment intent for deposit
router.post('/create-payment-intent', authMiddleware, async (req: AuthRequest, res: Response) => {
  const { amountCents } = req.body;

  // Validate amount (min $5, max $100)
  if (!amountCents || amountCents < 500 || amountCents > 10000) {
    return res.status(400).json({ error: 'Amount must be between $5 and $100' });
  }

  try {
    const paymentIntent = await stripe.paymentIntents.create({
      amount: amountCents,
      currency: 'usd',
      metadata: {
        userId: req.user!.id,
        type: 'deposit',
      },
    });

    res.json({
      clientSecret: paymentIntent.client_secret,
      paymentIntentId: paymentIntent.id,
    });
  } catch (error) {
    console.error('Create payment intent error:', error);
    res.status(500).json({ error: 'Failed to create payment' });
  }
});

// Stripe webhook handler
router.post('/webhook', async (req: Request, res: Response) => {
  const sig = req.headers['stripe-signature'];
  const webhookSecret = process.env.STRIPE_WEBHOOK_SECRET;

  if (!sig || !webhookSecret) {
    return res.status(400).json({ error: 'Missing signature' });
  }

  let event: Stripe.Event;

  try {
    event = stripe.webhooks.constructEvent(req.body, sig, webhookSecret);
  } catch (err) {
    console.error('Webhook signature verification failed:', err);
    return res.status(400).json({ error: 'Invalid signature' });
  }

  // Handle the event
  if (event.type === 'payment_intent.succeeded') {
    const paymentIntent = event.data.object as Stripe.PaymentIntent;
    const userId = paymentIntent.metadata.userId;
    const amountCents = paymentIntent.amount;

    try {
      // Start transaction
      const client = await pool.connect();

      try {
        await client.query('BEGIN');

        // IDEMPOTENCY CHECK: Verify this payment hasn't already been processed
        // This prevents duplicate credits if Stripe retries the webhook
        const existingTransaction = await client.query(
          'SELECT id FROM transactions WHERE stripe_payment_id = $1',
          [paymentIntent.id]
        );

        if (existingTransaction.rows.length > 0) {
          // Already processed - this is a duplicate webhook, skip but return success
          await client.query('ROLLBACK');
          console.log(`Duplicate webhook for payment ${paymentIntent.id}, skipping`);
          return res.json({ received: true, duplicate: true });
        }

        // Credit user balance
        await client.query(
          'UPDATE users SET balance_cents = balance_cents + $1 WHERE id = $2',
          [amountCents, userId]
        );

        // Record transaction (stripe_payment_id should have unique constraint)
        await client.query(
          `INSERT INTO transactions (user_id, type, amount_cents, stripe_payment_id, description)
           VALUES ($1, 'deposit', $2, $3, $4)`,
          [userId, amountCents, paymentIntent.id, `Deposit of $${(amountCents / 100).toFixed(2)}`]
        );

        await client.query('COMMIT');
        console.log(`Credited ${amountCents} cents to user ${userId} (payment: ${paymentIntent.id})`);
      } catch (error) {
        await client.query('ROLLBACK');
        throw error;
      } finally {
        client.release();
      }
    } catch (error) {
      console.error('Failed to process payment webhook:', error);
      return res.status(500).json({ error: 'Failed to process payment' });
    }
  }

  res.json({ received: true });
});

// Get transaction history
router.get('/transactions', authMiddleware, async (req: AuthRequest, res: Response) => {
  try {
    const result = await pool.query(
      `SELECT id, type, amount_cents, match_id, description, created_at
       FROM transactions
       WHERE user_id = $1
       ORDER BY created_at DESC
       LIMIT 50`,
      [req.user!.id]
    );

    res.json({
      transactions: result.rows.map(row => ({
        id: row.id,
        type: row.type,
        amountCents: row.amount_cents,
        matchId: row.match_id,
        description: row.description,
        createdAt: row.created_at,
      })),
    });
  } catch (error) {
    console.error('Get transactions error:', error);
    res.status(500).json({ error: 'Failed to get transactions' });
  }
});

// Request coffee credit redemption
router.post('/redeem', authMiddleware, async (req: AuthRequest, res: Response) => {
  const { amountCents, provider } = req.body;

  // Validate
  if (!amountCents || amountCents < 500) {
    return res.status(400).json({ error: 'Minimum redemption is $5' });
  }

  if (!['starbucks', 'dunkin'].includes(provider)) {
    return res.status(400).json({ error: 'Invalid provider. Choose starbucks or dunkin' });
  }

  const client = await pool.connect();

  try {
    await client.query('BEGIN');

    // Check user has enough credits
    const userResult = await client.query(
      'SELECT coffee_credits_cents, email FROM users WHERE id = $1 FOR UPDATE',
      [req.user!.id]
    );

    if (userResult.rows.length === 0) {
      await client.query('ROLLBACK');
      return res.status(404).json({ error: 'User not found' });
    }

    const { coffee_credits_cents, email } = userResult.rows[0];

    if (coffee_credits_cents < amountCents) {
      await client.query('ROLLBACK');
      return res.status(400).json({ error: 'Insufficient coffee credits' });
    }

    // Deduct credits
    await client.query(
      'UPDATE users SET coffee_credits_cents = coffee_credits_cents - $1 WHERE id = $2',
      [amountCents, req.user!.id]
    );

    // Create redemption request
    const redemptionResult = await client.query(
      `INSERT INTO redemptions (user_id, amount_cents, provider, user_email)
       VALUES ($1, $2, $3, $4)
       RETURNING id`,
      [req.user!.id, amountCents, provider, email]
    );

    // Record transaction
    await client.query(
      `INSERT INTO transactions (user_id, type, amount_cents, description)
       VALUES ($1, 'redemption', $2, $3)`,
      [req.user!.id, -amountCents, `Redemption request for ${provider} $${(amountCents / 100).toFixed(2)}`]
    );

    await client.query('COMMIT');

    const redemptionId = redemptionResult.rows[0].id;

    // Get user display name for emails
    const userProfileResult = await pool.query(
      'SELECT display_name FROM users WHERE id = $1',
      [req.user!.id]
    );
    const displayName = userProfileResult.rows[0]?.display_name || 'Customer';

    // Send confirmation email to user (async, don't block response)
    sendRedemptionSubmittedEmail(email, displayName, amountCents, provider).catch(err => {
      console.error('Failed to send redemption submitted email:', err);
    });

    // Send notification email to admin (async, don't block response)
    sendAdminRedemptionNotification(redemptionId, email, amountCents, provider).catch(err => {
      console.error('Failed to send admin notification email:', err);
    });

    res.json({
      success: true,
      redemptionId,
      message: `Redemption request submitted! You will receive your ${provider} gift card code via email within 24 hours.`,
    });
  } catch (error) {
    await client.query('ROLLBACK');
    console.error('Redemption error:', error);
    res.status(500).json({ error: 'Redemption failed' });
  } finally {
    client.release();
  }
});

// Get redemption history
router.get('/redemptions', authMiddleware, async (req: AuthRequest, res: Response) => {
  try {
    const result = await pool.query(
      `SELECT id, amount_cents, provider, status, created_at, processed_at
       FROM redemptions
       WHERE user_id = $1
       ORDER BY created_at DESC`,
      [req.user!.id]
    );

    res.json({
      redemptions: result.rows.map(row => ({
        id: row.id,
        amountCents: row.amount_cents,
        provider: row.provider,
        status: row.status,
        createdAt: row.created_at,
        processedAt: row.processed_at,
      })),
    });
  } catch (error) {
    console.error('Get redemptions error:', error);
    res.status(500).json({ error: 'Failed to get redemptions' });
  }
});

export default router;
