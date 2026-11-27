"""元に戻す・やり直す（プロジェクト全体のスナップショット方式）。"""

from __future__ import annotations

import copy
from typing import Any


class History:
    def __init__(self, limit: int = 200) -> None:
        self.limit = limit
        self._states: list[dict[str, Any]] = []
        self._index = -1

    def reset(self, state: dict[str, Any]) -> None:
        self._states = [copy.deepcopy(state)]
        self._index = 0

    def push(self, state: dict[str, Any]) -> bool:
        """新しい状態を記録する。直前と同じなら記録せず False。"""
        if self._index >= 0 and self._states[self._index] == state:
            return False
        del self._states[self._index + 1:]
        self._states.append(copy.deepcopy(state))
        if len(self._states) > self.limit:
            self._states.pop(0)
        self._index = len(self._states) - 1
        return True

    def replace_value(self, key: str, old_values: tuple, value: Any) -> None:
        """key が old_values のどれかである記録だけを value に書き換える。履歴は増やさず、やり直しも消さない。

        保存時に決まったプロジェクト名を、元に戻したときに既定名へ巻き戻さないために使う。
        利用者が自分で付けた名前の記録には触れない。
        """
        for s in self._states:
            if s.get(key) in old_values:
                s[key] = copy.deepcopy(value)

    def can_undo(self) -> bool:
        return self._index > 0

    def can_redo(self) -> bool:
        return 0 <= self._index < len(self._states) - 1

    def undo(self) -> dict[str, Any] | None:
        if not self.can_undo():
            return None
        self._index -= 1
        return copy.deepcopy(self._states[self._index])

    def redo(self) -> dict[str, Any] | None:
        if not self.can_redo():
            return None
        self._index += 1
        return copy.deepcopy(self._states[self._index])

    def current(self) -> dict[str, Any] | None:
        return copy.deepcopy(self._states[self._index]) if self._index >= 0 else None
