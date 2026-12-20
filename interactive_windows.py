import weakref


class InteractiveWindowRegistry:
    def __init__(self):
        self._windows = weakref.WeakSet()

    def register(self, window):
        if window is not None:
            self._windows.add(window)

    def unregister(self, window):
        if window is not None:
            self._windows.discard(window)

    def open_windows(self):
        result = []
        for window in list(self._windows):
            try:
                if window.isVisible():
                    result.append(window)
            except (AttributeError, RuntimeError):
                continue
        return result

    def contains(self, point):
        for window in self.open_windows():
            try:
                if window.geometry().contains(point):
                    return True
            except (AttributeError, RuntimeError):
                continue
        return False

    def count(self):
        return len(self.open_windows())


INTERACTIVE_WINDOWS = InteractiveWindowRegistry()
