from collections import OrderedDict


class LRUCache:
    def __init__(self, capacity):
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

    def put(self, key, value):
        if self.capacity == 0:
            return

        if key in self.data:
            self.data[key] = value
            self.data.move_to_end(key)
            return

        if len(self.data) >= self.capacity:
            self.data.popitem(last=False)

        self.data[key] = value
        self.data.move_to_end(key)


def merge_intervals(intervals: list[tuple[int, int]]) -> list[tuple[int, int]]:
    for start, end in intervals:
        if start > end:
            raise ValueError("Invalid interval: start must be <= end")

    if not intervals:
        return []

    sorted_intervals = sorted(intervals, key=lambda interval: (interval[0], interval[1]))

    merged: list[tuple[int, int]] = []

    for start, end in sorted_intervals:
        if not merged or start > merged[-1][1] + 1:
            merged.append((start, end))
        else:
            prev_start, prev_end = merged[-1]
            merged[-1] = (prev_start, max(prev_end, end))

    return merged
