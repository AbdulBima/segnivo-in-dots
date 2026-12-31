"""Sorts raw SMTP failure replies into a cause and a next step.

Status codes with one clear meaning decide first. A text classifier handles the rest, because many
servers send a vague code or none.
"""
import re

import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import StratifiedKFold, cross_val_predict

from .embedder import MiniLM

ADVICE = {
    "No such address": "Stop sending to this address.",
    "Mailbox full": "Try again in a few days.",
    "Blocked": "Pause the campaign and check your sending reputation.",
    "Failed sign-in check": "Fix SPF, DKIM or DMARC for the sending domain.",
    "Content refused": "Check the links and wording, then send a test.",
    "Temporary problem": "Retry with growing gaps.",
}
# Written for this project in the style of real server replies. Not customer data.
SAMPLES = {
    "No such address": [
        "550 5.1.1 The email account that you tried to reach does not exist", "550 5.1.1 User unknown",
        "550 No such user here", "554 delivery error: this user doesn't have an account", "550 5.1.10 Recipient address rejected: recipient not found",
        "550 Requested action not taken: mailbox unavailable", "550 5.4.1 Recipient address rejected: access denied, no such recipient",
        "511 5.1.1 Unknown address, please check the recipient", "550 Invalid recipient", "553 5.1.2 We were unable to find the recipient domain",
        "550 5.1.1 Unrouteable address", "550 account has been disabled or discontinued", "550 5.2.1 The email account that you tried to reach is inactive"],
    "Mailbox full": [
        "452 4.2.2 The email account that you tried to reach is over quota", "552 5.2.2 Mailbox size limit exceeded",
        "552 Mailbox full", "422 the recipient's mailbox is over its storage limit", "452 4.2.2 Quota exceeded, mailbox for user is full",
        "554 5.2.2 mailbox full; storage quota used", "552 5.2.2 This message is larger than the space left in the mailbox",
        "452 Insufficient storage for recipient", "550 5.2.2 user has exhausted allowed storage space", "552 account over quota"],
    "Blocked": [
        "554 5.7.1 Service unavailable; client host blocked using a blocklist", "550 5.7.1 Our system has detected an unusual rate of unsolicited mail from your IP address",
        "550 IP address has a poor reputation", "554 Your access to this mail system has been rejected due to the sending server's poor reputation",
        "550 5.7.606 Access denied, banned sending IP", "553 5.3.0 rejected, sender listed for sending spam", "550 Blocked: see our postmaster page to request removal",
        "571 Message refused, sending host is on our deny list", "550 5.7.1 mail from this server has been blocked, contact your provider",
        "554 5.7.1 rejected because of sender domain reputation", "421 4.7.0 IP listed on a blocklist, messages refused"],
    "Failed sign-in check": [
        "550 5.7.26 Unauthenticated email from this domain is not accepted due to the domain's DMARC policy", "550 5.7.1 SPF check failed",
        "550 5.7.26 This mail has been blocked because the sender is unauthenticated, DKIM did not pass", "550 5.7.509 Access denied, sending domain does not pass DMARC verification",
        "554 5.7.5 Permanent error evaluating DMARC policy", "550 5.7.23 The message was rejected because of Sender Policy Framework violation",
        "421 4.7.31 Sending domain has no DMARC record", "550 5.7.20 No valid DKIM signature found", "553 sender not authorised by the domain's SPF record",
        "550 DKIM signature verification failed", "550 5.7.27 SPF did not pass for this sender"],
    "Content refused": [
        "550 5.7.1 Message contains a link that is listed as unsafe", "554 5.7.1 Message rejected as spam by content filtering", "552 5.7.0 This message was blocked because its content presents a potential security issue",
        "554 rejected due to virus found in attachment", "550 message content rejected, spam score too high", "552 attachment type not allowed",
        "550 5.6.0 the message body contains prohibited words", "554 5.7.1 This message has been identified as spam because of its text",
        "550 URL in message body found on a phishing list", "554 Transaction failed: message looks like phishing"],
    "Temporary problem": [
        "421 4.3.0 Temporary system problem, try again later", "451 4.7.1 Greylisted, please try again in five minutes", "421 4.4.2 Connection timed out",
        "450 4.2.1 The user is receiving mail at a rate that prevents additional messages", "451 Requested action aborted: local error in processing",
        "421 Too many connections, slow down", "451 4.3.2 System not accepting messages right now, please retry", "421 4.7.28 rate limited, try again later",
        "450 4.7.1 server busy, come back later", "451 4.4.1 no answer from host, delivery delayed", "432 4.3.2 concurrent connections limit exceeded"],
}


CODES = {
    r"[45]\.1\.(1|2|10)": "No such address", r"5\.2\.1": "No such address", r"[45]\.2\.2": "Mailbox full",
    r"5\.7\.(20|23|26|27|509)|4\.7\.31": "Failed sign-in check", r"5\.7\.606": "Blocked", r"4\.2\.1|4\.(3|4)\.\d": "Temporary problem",
}


def by_code(reply: str) -> str | None:
    code = re.search(r"\b[45]\.\d{1,3}\.\d{1,3}\b", reply)
    return next((cause for pattern, cause in CODES.items() if code and re.fullmatch(pattern, code[0])), None)


class FailureSorter:
    def __init__(self, embedder: MiniLM):
        self.embedder = embedder
        self.texts = [t for texts in SAMPLES.values() for t in texts]
        self.causes = [cause for cause, texts in SAMPLES.items() for _ in texts]
        self.vectors = embedder.embed(self.texts)
        self.model = self._new().fit(self.vectors, self.causes)

    @staticmethod
    def _new() -> LogisticRegression:
        return LogisticRegression(alpha=0.1, max_iter=2000, class_weight="balanced")

    def classify(self, reply: str) -> dict:
        if cause := by_code(reply):
            return {"reply": reply, "cause": cause, "found_by": "status code", "confidence": None, "advice": ADVICE[cause]}
        chances = self.model.predict_proba(self.embedder.embed([reply]))[0]
        i = int(np.argmax(chances))
        cause = str(self.model.classes_[i])
        return {"reply": reply, "cause": cause, "found_by": "text model", "confidence": round(float(chances[i]), 2), "advice": ADVICE[cause]}

    def recent(self) -> list[dict]:
        return [{"message": m, "route": r} | self.classify(t) for m, r, t in RECENT]

    def cross_validate(self) -> dict:
        """Each reply is scored by a model that never saw it."""
        guesses = cross_val_predict(self._new(), np.array(self.vectors), self.causes, cv=StratifiedKFold(5, shuffle=True, random_state=0))
        got = [by_code(t) or str(g) for t, g in zip(self.texts, guesses)]
        wrong = [{"reply": t, "expected": a, "got": b} for t, a, b in zip(self.texts, self.causes, got) if a != b]
        return {"right": len(got) - len(wrong), "total": len(got), "wrong": wrong}


# Recent failures shown on the dashboard. None of these appear in SAMPLES.
RECENT = [
    ("Order receipt", "API", "550 5.1.1 Address not found, the recipient does not exist"),
    ("Password reset", "SMTP", "421 4.7.0 Try again later, closing connection"),
    ("Gift guide, last call", "Campaign", "452 4.2.2 Mailbox is full, storage limit reached"),
    ("Delivery update", "API", "550 5.7.26 DMARC check did not pass for this domain"),
    ("Gift guide, last call", "Campaign", "554 Blocked, this IP address has a low reputation"),
    ("Gift guide, last call", "Campaign", "550 message refused, link in the body is on a phishing list"),
]

