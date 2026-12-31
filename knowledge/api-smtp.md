# Send through the API or SMTP

## API or SMTP relay

Use the email API when your code builds the message, because it returns an ID and clear errors. Use the SMTP relay when an existing system, such as WordPress, can only send by SMTP.

## Avoid sending twice

Give each request an idempotency key. If a request times out, retry with the same key so the customer does not get two copies.

## Handle webhooks safely

Check the signature, answer quickly, and do the work in a queue. The same event can arrive more than once, so store its ID and ignore repeats.

## Keep receipts apart from marketing

Send transactional and marketing email from different subdomains, so a complaint about a promotion does not delay a password reset.
