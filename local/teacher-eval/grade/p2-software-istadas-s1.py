from collections import OrderedDict


class LRUCache:
    def __init__(self, capacity: int) -> None:
        if capacity < 0:
            raise ValueError("capacity must be non-negative")
        self.capacity = capacity
        self.data = OrderedDict()

    def get(self, key):
        if key not in self.data:
            return None
        value = self.data[key]
        self.data.move_to_end(key)
        return value

    def put(self, key, value) -> None:
        if self.capacity == 0:
            return

        if key in self.data:
            self.data[key] = value
            self.data.move_to_end(key)
            return

        if len(self.data) >= self.capacity:
            self.data.popitem(last=False)

        self.data[key] = value


def merge_intervals(intervals: list[tuple[int, int]]) -> list[tuple[int, int]]:
    normalized = []

    for a, b in intervals:
        if a > b:
            raise ValueError(f"Invalid interval: ({a}, {b})")
        normalized.append((a, b))

    if not normalized:
        return []

    normalized.sort(key=lambda x: x[0])

    merged = []
    start, end = normalized[0]

    for a, b in normalized[1:]:
        # Intervalli chiusi su interi: si uniscono anche se sono adiacenti,
        # cioè se a <= end + 1.
        if a <= end + 1:
            if b > end:
                end = b
        else:
            merged.append((start, end))
            start, end = a, b

    merged.append((start, end))
    return merged
