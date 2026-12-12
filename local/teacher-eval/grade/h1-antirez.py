def count_digit_sum_mod(n: int, k: int) -> int:
    if n < 0:
        return 0

    digits = list(map(int, str(n)))

    # dp[tight][r]: numero di prefissi con resto r della somma cifre
    dp = [[0] * k for _ in range(2)]
    dp[1][0] = 1  # prefisso iniziale "tight" con somma 0

    for d in digits:
        ndp = [[0] * k for _ in range(2)]
        for tight in (0, 1):
            limit = d if tight else 9
            row = dp[tight]
            for r, cnt in enumerate(row):
                if cnt == 0:
                    continue
                for x in range(limit + 1):
                    nt = 1 if tight and x == d else 0
                    nr = (r + x) % k
                    ndp[nt][nr] += cnt
        dp = ndp

    # Conta i numeri da 0 a n inclusi con somma cifre divisibile per k.
    # Si sottrae 1 perché la funzione richiede m >= 1.
    return dp[0][0] + dp[1][0] - 1
