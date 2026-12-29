"""Conversation memory: what a follow-up question is allowed to remember.

The memory holds the earlier questions and the sentences that answered them,
not the tool results behind them. So "and Brent?" can be understood, but any
number the next answer quotes still has to come from a tool call in that run:
the validator only knows the current run's ledger. Memory that carried tool
output forward would let a stale number through with a clean trace.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field

MAX_TURNS = 3          # turns of context given to the model
MAX_CHARS = 600        # of each remembered answer
SESSION_TTL = 30 * 60  # seconds without a question before a conversation is forgotten
MAX_SESSIONS = 500


@dataclass
class Turn:
    question: str
    answer: str


def with_context(question: str, turns: list[Turn]) -> str:
    """The prompt for a follow-up: recent turns as context, then the new question."""
    if not turns:
        return question
    # Until 30 Dec 2026 "(context only; fetch any number again before quoting it)". Asked "And Brent?" after a WTI
    # answer of the same day, the live model set the earlier figure beside the new one in 8 of 8 answers ("the same
    # day WTI spot was 86.64"), and each was sent back: the check knows this run's tool results only.
    lines = ["Earlier in this conversation (context only: none of these figures or dates is in this run's data, so repeat "
             "none of them; to set a new figure beside an earlier one, fetch both again with a tool in this run):"]
    for t in turns[-MAX_TURNS:]:
        lines += [f"Q: {t.question}", f"A: {t.answer[:MAX_CHARS]}"]
    return "\n".join(lines) + f"\n\n{NEW_QUESTION}{question}"


NEW_QUESTION = "New question: "


def new_question(prompt: str) -> str:
    """The question itself out of a prompt `with_context` built: what follows its last marker, or the whole
    prompt when it has no earlier turns. A rule that reads the question (which second look a signals reading
    owes) must not read the earlier turns: after a diesel question, "Is it a mild winter for gas demand?" is still
    a gas question (the tester, 22 Dec 2026)."""
    return prompt.rsplit(f"\n\n{NEW_QUESTION}", 1)[-1]


@dataclass
class Sessions:
    """Short-lived conversations, kept in memory only."""

    _turns: dict[str, list[Turn]] = field(default_factory=dict)
    _seen: dict[str, float] = field(default_factory=dict)
    _asked: dict[str, int] = field(default_factory=dict)   # questions asked in a conversation so far, answered or not

    def next_turn(self, session: str | None) -> int | None:
        """The number of the question now being asked in this conversation (1 for its first), or None without a
        conversation. Counted when the question is asked, so one that ends in an error has its number too; the
        remembered turns hold only the last few answered ones. Forgotten with the conversation."""
        if not session:
            return None
        self._expire()
        if session not in self._asked and len(self._asked) >= MAX_SESSIONS * 4:
            oldest = min(self._asked, key=lambda s: self._seen.get(s, 0.0))
            for d in (self._asked, self._turns, self._seen):
                d.pop(oldest, None)
        self._asked[session] = self._asked.get(session, 0) + 1
        self._seen[session] = time.time()
        return self._asked[session]

    def get(self, session: str | None) -> list[Turn]:
        self._expire()
        return list(self._turns.get(session, [])) if session else []

    def add(self, session: str | None, question: str, answer: str) -> None:
        if not session:
            return
        self._expire()
        if session not in self._turns and len(self._turns) >= MAX_SESSIONS:
            oldest = min(self._seen, key=self._seen.get)
            self._turns.pop(oldest, None)
            self._seen.pop(oldest, None)
            self._asked.pop(oldest, None)
        self._turns.setdefault(session, []).append(Turn(question, answer))
        self._turns[session] = self._turns[session][-MAX_TURNS:]
        self._seen[session] = time.time()

    def _expire(self) -> None:
        cutoff = time.time() - SESSION_TTL
        for s in [s for s, t in self._seen.items() if t < cutoff]:
            self._turns.pop(s, None)
            self._seen.pop(s, None)
            self._asked.pop(s, None)
