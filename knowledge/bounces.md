# Read a bounce
Source: https://www.rfc-editor.org/rfc/rfc3463

## Permanent and temporary failures

Codes starting with 5 are permanent, so do not retry the same message. Codes starting with 4 are temporary, so retry with growing gaps. 5.1.1 means the mailbox does not exist, and 4.2.2 or 5.2.2 means it is full.

## When to stop sending to an address

Suppress an address after one permanent failure for a mailbox that does not exist. For a full mailbox, stop after several failed campaigns in a row.

## Blocked because of reputation

A 5.7.1 reply, or one that mentions a blocklist or poor reputation, is about you and not the recipient. Pause the campaign, find the list or link that caused it, and send first to people who opened recently.
