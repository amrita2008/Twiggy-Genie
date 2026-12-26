# n8n Automations

The ordering system never depends on n8n. These workflows are optional and fire-and-forget.

## Configuration

Set `N8N_WEBHOOK_URL` and `N8N_WEBHOOK_SECRET` in your environment to enable webhook delivery. If these are not set, webhooks are skipped silently.

## Webhook Events

| Event | Trigger | Payload |
|---|---|---|
| `order.placed` | After order placement | `{order_id, user_id, restaurant_id, total_inr, eta_min}` |
| `order.cancelled` | After order cancellation | `{order_id, user_id, status}` |
| `order.status_changed` | When order status changes (simulator) | `{order_id, status, eta_min}` |
| `guardrail.block_spike` | When blocked outcomes exceed threshold | `{code, count, window}` |

## HMAC-SHA256 Verification

All webhooks include an `X-Webhook-Signature` header: `sha256=<hex>`.

To verify in n8n:
1. Use a Function node to compute HMAC-SHA256 of the request body using `N8N_WEBHOOK_SECRET`.
2. Compare with the `X-Webhook-Signature` header (strip `sha256=` prefix).
3. Reject if mismatch.

## Workflow Exports

1. **Order status change → Telegram notification** (`order-status-telegram.json`)
   - Trigger: webhook event `order.status_changed`
   - Action: Send Telegram message with order ID, status and ETA.

2. **Nightly spending and top-dishes digest → email** (`nightly-digest-email.json`)
   - Trigger: Schedule (nightly)
   - Action: Query preferences API, send email digest.

3. **Nightly evaluation results → notification channel** (`nightly-eval-notification.json`)
   - Trigger: Schedule (nightly)
   - Action: Run evals, send results to Slack/Telegram.

4. **Repeated `blocked:*` outcomes → alert** (`blocked-spike-alert.json`)
   - Trigger: webhook event `guardrail.block_spike`
   - Action: Send alert to monitoring channel.

## Security

- n8n must not be exposed publicly without authentication.
- Webhook secrets must not be logged.
- Delivery is fire-and-forget with 2-second timeout.
- Ordering never blocks on n8n availability.

## Running n8n Locally (Optional)

```bash
docker run -it --rm --name n8n -p 5678:5678 -v n8n_data:/home/node/.n8n n8nio/n8n
```

Import the workflow JSON files from this directory. Set the webhook URL to `http://localhost:5678/webhook/<path>`.
