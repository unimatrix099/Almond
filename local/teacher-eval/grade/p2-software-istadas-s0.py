from collections import OrderedDict
from typing import Any, Optional

class LRUCache:
    def __init__(self, capacity: int) -> None:
        if capacity < 0:
            raise ValueError("capacity must be >= 0")
        self.capacity = capacity
        self.data = OrderedDict()  # LRU: least recently used at beginning

    def get(self, key: Any) -> Optional[Any]:
        if key not in self.data:
            return None
        self.data.move_to_end(key)
        return self.data[key]

    def put(self, key: Any, value: Any) -> None:
        if self.capacity == 0:
            return

        if key in self.data:
            self.data[key] = value
            self.data.move_to_end(key)
            return

        if len(self.data) >= self.capacity:
            self.data.popitem(last=False)  # rimuove il meno recente

        self.data[key] = value


from typing import List, Tuple

def merge_intervals(intervals: List[Tuple[int, int]]) -> List[Tuple[int, int]]:
    if not intervals:
        return []

    for a, b in intervals:
        if a > b:
            raise ValueError("Intervallo non valido: a > b")

    sorted_intervals = sorted(intervals, key=lambda x: (x[0], x[1]))

    merged: List[Tuple[int, int]] = []
    cur_start, cur_end = sorted_intervals[0]

    for a, b in sorted_intervals[1:]:
        if a <= cur_end + 1:
            if b > cur_end:
                cur_end = b
        else:
            merged.append((cur_start, cur_end))
            cur_start, cur_end = a, b

    merged.append((cur_start, cur_end))
    return merged
