from functools import lru_cache

def count_digit_sum_mod(n: int, k: int) -> int:
    s = str(n)

    @lru_cache(None)
    def dp(pos: int, rem: int, tight: bool) -> int:
        if pos == len(s):
            return 1 if rem == 0 else 0

        limit = int(s[pos]) if tight else 9
        ans = 0
        for d in range(limit + 1):
            ans += dp(pos + 1, (rem + d) % k, tight and d == limit)
        return ans

    return dp(0, 0, True) - 1
