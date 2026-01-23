-- Migration: 003_idempotency_constraints
-- Description: Add unique constraints to prevent duplicate processing
-- Created: 2026-01-23

-- Add unique constraint on stripe_payment_id to prevent duplicate deposits
-- This is a CRITICAL security measure to ensure idempotent webhook processing
-- If a webhook is retried, the INSERT will fail with a unique constraint violation

-- First, check if there are any existing duplicates (shouldn't be, but be safe)
-- If duplicates exist, this migration will fail - manual cleanup required

-- Add unique constraint (partial index - only for non-null values)
CREATE UNIQUE INDEX IF NOT EXISTS idx_transactions_stripe_payment_id_unique
ON transactions (stripe_payment_id)
WHERE stripe_payment_id IS NOT NULL;

-- Add index for faster idempotency lookups
CREATE INDEX IF NOT EXISTS idx_transactions_stripe_payment_id
ON transactions (stripe_payment_id)
WHERE stripe_payment_id IS NOT NULL;

-- Add comment explaining the constraint
COMMENT ON INDEX idx_transactions_stripe_payment_id_unique IS
'Ensures each Stripe payment is only processed once (webhook idempotency)';
