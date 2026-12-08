"""The sentence under construction: a list of vocabulary IDs with undo.

Every change (add, add-phrase, delete, clear) pushes the previous state on the
undo stack, so each one can be undone in a single step.
"""

from __future__ import annotations

UNDO_LIMIT = 100


class Sentence:
    def __init__(self) -> None:
        self.tokens: list[str] = []
        self._undo: list[list[str]] = []

    def _push(self) -> None:
        self._undo.append(list(self.tokens))
        if len(self._undo) > UNDO_LIMIT:
            del self._undo[0]

    @property
    def can_undo(self) -> bool:
        return bool(self._undo)

    @property
    def empty(self) -> bool:
        return not self.tokens

    def add(self, token_id: str) -> None:
        self._push()
        self.tokens.append(token_id)

    def add_many(self, token_ids: list[str]) -> bool:
        """Add several tokens (a phrase) as ONE undoable step."""
        if not token_ids:
            return False
        self._push()
        self.tokens.extend(token_ids)
        return True

    def delete_last(self) -> bool:
        if not self.tokens:
            return False
        self._push()
        self.tokens.pop()
        return True

    def clear(self) -> bool:
        if not self.tokens:
            return False
        self._push()
        self.tokens = []
        return True

    def undo(self) -> bool:
        if not self._undo:
            return False
        self.tokens = self._undo.pop()
        return True

    def reset(self) -> None:
        """Forget everything (profile switch). Not undoable."""
        self.tokens = []
        self._undo = []
