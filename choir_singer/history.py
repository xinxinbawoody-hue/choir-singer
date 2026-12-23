"""撤回和重做：每改一次就记下所有设置的样子。"""


class History:
    def __init__(self, state, limit=200):
        self.states, self.at, self.limit = [state], 0, limit

    @property
    def can_undo(self):
        return self.at > 0

    @property
    def can_redo(self):
        return self.at + 1 < len(self.states)

    def add(self, state):
        """改完一步后调用；没有变化就不记。撤回之后又改了别的，原来的重做就没有了。"""
        if state != self.states[self.at]:
            self.states = (self.states[:self.at + 1] + [state])[-self.limit:]
            self.at = len(self.states) - 1

    def move(self, step):
        """step 是 -1（撤回）或 1（重做），返回要恢复成的样子；到头了就返回 None。"""
        if not 0 <= self.at + step < len(self.states):
            return None
        self.at += step
        return self.states[self.at]
