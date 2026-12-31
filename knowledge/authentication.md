# Prove your mail is yours
Source: https://support.google.com/a/answer/14229414

## SPF, DKIM and DMARC

SPF lists the servers allowed to send for your domain. DKIM signs each message so changes can be spotted. DMARC tells inbox providers what to do when neither check passes for the domain in your From address.

## Choosing a DMARC policy

Start with p=none, which only sends you reports. When the reports show all your real mail passing, move to p=quarantine and then p=reject. Gmail asks bulk senders for at least p=none, but p=none does not stop anyone from faking your address.

## What counts as a bulk sender

Gmail treats a domain as a bulk sender once it sends close to 5,000 messages to personal Gmail accounts in 24 hours. Subdomains count together, and the status does not expire.

## When someone fakes your address

Fake emails sent in your name are called spoofing. Publish a DMARC record, read the reports until all your real mail passes SPF or DKIM, then move the policy to p=quarantine and p=reject so inbox providers stop the fakes. Tell customers which address you write from.
