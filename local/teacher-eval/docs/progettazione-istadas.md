# Progettazione vendita biglietti — ISTA-DASLab (nostro)

_24866 token, 17.1 min, finish: stop_

---

## 1. Stima numerica del carico

Assunzioni esplicite:

- 500.000 utenti arrivano nei primi 60 s: **8.333 utenti/s in media**.
- Non sono 500.000 richieste/s: ogni utente può fare più richieste HTTP. Assumo un flusso tipico: ingresso in waiting room, browsing mappa, selezione posti, hold, polling pagamento. Circa **2–3 richieste HTTP/utente nei primi 60 s** → **16.000–25.000 req/s** al bordo. I bot possono alzare molto questo numero; il WAF deve assorbirlo.
- Solo 50.000 posti. Il sistema non deve processare tutti i 500.000 in checkout: usa una **waiting room** con admission control.
- Cap di checkout: **10.000 sessioni attive** e circa **700 hold/s** create. Tale numero va adattato alla capacità del provider: con 10.000 chiamate concorrenti e latenza media 15 s, il provider completa circa **667 pagamenti/s**.
- Max 4 posti per utente/hold.

### Carico e scritture DB

| Momento | Richieste/s | Scritture DB/s stimate |
|---|---:|---:|
| Arrivo grezzo primi 60 s | 8.333 utenti/s; ~25.000 req HTTP/s se 3 req/utente | Se non controllato: 8.333 hold/s, fino a 33.332 seat update/s. Non sostenibile. |
| Checkout ammesso | ~700 hold/s | 700 insert `holds` + 700 `orders`/payment attempts + 1.400 seat update/s con media 2 posti/hold; fino a 2.800/s con 4 posti. Totale ~3.500–5.600 righe/s. |
| Pagamenti | ~10.000 chiamate concorrenti; ~667 conferme/s | 667 update `holds` + 1.334 update `seats` + 667 ticket/s ≈ 2.668 righe/s. |
| Sweeper scadenze | fino a ~700 hold rilasciate/s | ~700 update `holds` + ~1.400 update `seats` ogni ciclo. |
| Polling stato pagamento | ~5.000 poll/s se 10.000 sessioni pollano ogni 2 s | Solo letture, gestite da API/cache/websocket. |

Se il provider è più lento, l’admission rate va abbassato o il TTL va aumentato. La regola è: **non creare più hold di quanti pagamenti il provider può completare entro il TTL**.

### Dimensione dati

- `seats`: 50.000 righe. Stima 80–100 B/riga → **4–5 MB**; con indici ~10 MB.
- `tickets`: 50.000 biglietti. 100–150 B/riga → **5–8 MB**.
- `holds` attive: al massimo 50.000 posti bloccati; se 1 posto/hold, 50.000 hold; se 4 posti/hold, 12.500 hold. Stima 10–20 MB.
- Audit/ordini/payment attempts: se conservi tutti i 500.000 tentativi, 200–300 B/riga → **100–150 MB**.
- Waiting room/sessioni Redis: 500.000 token di coda, 80–150 B/token → **40–75 MB**; sessioni attive 10.000 → pochi MB.
- Totale DB autoritativo compatto: **20–40 MB**; audit/operativo: **100–200 MB**. Non è un problema di volume, ma di concorrenza e correttezza.

---

## 2. Architettura

### Componenti

1. **CDN + WAF + anti-bot**  
   Assorbe 8.333 utenti/s e il burst HTTP. Protegge da bot con rate limit per IP/account/ASN, CAPTCHA/Turnstile, proof-of-work, fingerprint, richiesta di account verificato. È il primo filtro, non il luogo della verità.

2. **Waiting room / admission control**  
   Redis sorted set o servizio di queue. Memorizza i 500.000 token e ammette solo N utenti/s ai checkout. Serve a evitare thundering herd sul DB e a rendere la vendita fair. Non è fonte di verità dei posti.

3. **API gateway / BFF**  
   Autenticazione, idempotency key, rate limit, validazione “max 4 posti”, mapping utente→hold. Restituisce 429/503 con backpressure.

4. **Allocation service**  
   Servizio stateless che esegue una transazione PostgreSQL: posti `AVAILABLE` → `HELD`. È qui che si garantisce l’atomicità. Non usa Redis come inventario.

5. **PostgreSQL**  
   Fonte autoritativa: `seats`, `holds`, `orders`, `payment_attempts`, `tickets`. Primary per scritture; replica/read-only per browsing mappa se serve. PgBouncer per connection pooling. Indici su `holds(status, expires_at)`, `seats(hold_id)`, `tickets(seat_id)`.

6. **Payment orchestration + worker asincroni**  
   Chiama il provider esterno con timeout, retry limitati, idempotency key, circuit breaker. Non tiene aperta una transazione DB durante i 2–30 s del provider. Gli eventi di pagamento vengono registrati in una tabella outbox / coda durable.

7. **Sweeper e reconciliation worker**  
   Ogni pochi secondi scade gli hold non pagati, libera i posti e riconcilia pagamenti tardivi con il provider.

8. **Ticket issuer**  
   Dopo la conferma transazionale `HELD → PAID` e `HELD → SOLD`, crea il biglietto firmato/QR. `tickets(seat_id)` unico come difesa finale.

9. **Redis**  
   Solo per waiting room, sessioni, rate limit, cache, idempotency temporanea. Se Redis cade, il sistema può fallire chiuso o degradare la coda, ma il DB resta la verità. Non usa Redis per contare posti.

### Flusso di una richiesta

1. Utente → CDN/WAF → challenge anti-bot → sessione.
2. Entra nella waiting room; riceve token di ammissione quando c’è capacità.
3. Consulta la mappa posti; sceglie ≤4 posti.
4. `POST /holds` con idempotency key. Allocation service:
   - transazione PostgreSQL;
   - `UPDATE seats ... WHERE status='AVAILABLE'`;
   - insert `hold` con `expires_at`;
   - se un posto è già HELD/SOLD, rollback e 409.
5. Payment service crea un payment intent con idempotency key = `hold_id/order_id`; worker chiama il provider con timeout e retry limitati.
6. Provider conferma:
   - transazione: `holds HELD→PAID` solo se `expires_at > now()`;
   - `seats HELD→SOLD` con `hold_id` corrispondente;
   - insert ticket;
   - commit.
7. Provider declina / timeout / no response:
   - declino immediato → hold `CANCELLED`, posti liberati;
   - no response → hold resta HELD fino al TTL; poi sweeper lo scade.
8. Provider conferma dopo scadenza → rifiuto, refund, nessun biglietto. Il posto non viene venduto due volte.
9. Ticket issuer invia biglietto/QR.

Perché ogni componente: WAF e waiting room riducono il burst e i bot; DB garantisce atomicità; payment worker decouple la latenza esterna; sweeper evita posti bloccati per sempre; outbox evita perdita di eventi; Redis è solo cache/controllo.

---

## 3. Meccanismo esatto per zero overselling

### Schema essenziale

```sql
CREATE TABLE seats (
  seat_id      int PRIMARY KEY,
  status       text NOT NULL CHECK (status IN ('AVAILABLE','HELD','SOLD')),
  hold_id      uuid NULL,
  version      int NOT NULL DEFAULT 0,
  price_cents  int NOT NULL,
  CHECK (
    (status='AVAILABLE' AND hold_id IS NULL) OR
    (status='HELD'      AND hold_id IS NOT NULL) OR
    (status='SOLD'      AND hold_id IS NULL)
  )
);

CREATE TABLE holds (
  hold_id         uuid PRIMARY KEY,
  user_id         uuid NOT NULL,
  status          text NOT NULL CHECK (status IN ('HELD','PAID','EXPIRED','CANCELLED')),
  expires_at      timestamptz NOT NULL,
  seat_count      int NOT NULL CHECK (seat_count BETWEEN 1 AND 4),
  idempotency_key text NOT NULL UNIQUE,
  payment_id      text,
  created_at      timestamptz NOT NULL DEFAULT now()
);

CREATE UNIQUE INDEX one_active_hold_per_user
  ON holds(user_id) WHERE status='HELD';

CREATE INDEX holds_expiry ON holds(status, expires_at);
CREATE INDEX seats_hold ON seats(hold_id) WHERE status='HELD';

CREATE TABLE orders (
  order_id        uuid PRIMARY KEY,
  hold_id         uuid NOT NULL REFERENCES holds(hold_id),
  user_id         uuid NOT NULL,
  status          text NOT NULL,
  idempotency_key text NOT NULL UNIQUE
);

CREATE TABLE payment_attempts (
  attempt_id      uuid PRIMARY KEY,
  order_id        uuid NOT NULL REFERENCES orders(order_id),
  provider_id     text,
  status          text NOT NULL,
  created_at      timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE tickets (
  ticket_id  uuid PRIMARY KEY,
  order_id   uuid NOT NULL,
  seat_id    int NOT NULL REFERENCES seats(seat_id),
  issued_at  timestamptz NOT NULL DEFAULT now(),
  UNIQUE (seat_id)
);
```

### Blocco atomico di 1–4 posti

```sql
BEGIN;

-- Idempotenza: se la stessa richiesta arriva due volte, non creare un secondo hold.
INSERT INTO holds (
  hold_id, user_id, status, expires_at, seat_count, idempotency_key
)
VALUES (
  :hold_id, :user_id, 'HELD', now() + interval '60 seconds', :n, :idem
)
ON CONFLICT (idempotency_key) DO NOTHING;

-- In applicazione: se conflict, recupera l'hold esistente e restituiscilo.
-- Non riallocare posti.

UPDATE seats
SET status = 'HELD',
    hold_id = :hold_id,
    version = version + 1
WHERE seat_id = ANY(:seat_ids)
  AND status = 'AVAILABLE'
RETURNING seat_id;

-- In applicazione: se RETURNING restituisce meno di :n posti, ROLLBACK.
-- Se restituisce :n, COMMIT.
COMMIT;
```

Due richieste concorrenti sugli stessi posti: PostgreSQL blocca le righe e la condizione `status='AVAILABLE'` viene rivalutata. Solo una transazione aggiorna il posto; l’altra non aggiorna quel posto e, poiché il numero restituito è inferiore a `n`, fa rollback. Quindi un hold multi-posto è **all-or-nothing**: non può bloccare 2 posti su 4.

Max 4 posti: `seat_count BETWEEN 1 AND 4`; se l’utente prova a creare un secondo hold attivo, il partial unique index su `user_id` impedisce il doppio hold. Se vuoi limitare anche il totale acquistato per utente a 4, aggiungi una tabella `user_purchase_totals` o un vincolo applicativo in transazione.

### Conferma pagamento

```sql
BEGIN;

UPDATE holds
SET status = 'PAID'
WHERE hold_id = :hold_id
  AND status = 'HELD'
  AND expires_at > now()
RETURNING seat_count;

-- Se nessuna riga: hold scaduta/cancellata/pagamento tardivo.
-- ROLLBACK, refund/void, nessun ticket.

UPDATE seats
SET status = 'SOLD',
    hold_id = NULL,
    version = version + 1
WHERE hold_id = :hold_id
  AND status = 'HELD';

-- In applicazione: verificare che affected rows = seat_count.
-- Se mismatch, ROLLBACK e refund.

INSERT INTO tickets (ticket_id, order_id, seat_id)
SELECT :ticket_id, :order_id, seat_id
FROM seats
WHERE hold_id IS NULL
  AND status='SOLD'  -- implementazione più precisa: leggere i seat_id dell'hold prima
ON CONFLICT (seat_id) DO NOTHING;

COMMIT;
```

Meglio: prima di azzerare `hold_id`, leggere i `seat_id` dell’hold o usare `RETURNING` in `UPDATE seats`. Il punto è che il ticket è creato nella stessa transazione che porta `HELD→SOLD`.

### Scadenza / declino / no response

Declino o cancellazione:

```sql
BEGIN;
UPDATE holds
SET status='CANCELLED'
WHERE hold_id=:hold_id AND status='HELD';

UPDATE seats
SET status='AVAILABLE', hold_id=NULL, version=version+1
WHERE hold_id=:hold_id AND status='HELD';
COMMIT;
```

Sweeper delle scadenze:

```sql
BEGIN;
WITH expired AS (
  UPDATE holds
  SET status='EXPIRED'
  WHERE status='HELD'
    AND expires_at <= now()
  RETURNING hold_id
)
UPDATE seats s
SET status='AVAILABLE', hold_id=NULL, version=version+1
FROM expired e
WHERE s.hold_id=e.hold_id
  AND s.status='HELD';
COMMIT;
```

Cosa succede:

- **Pagamento fallisce prima della scadenza**: hold `CANCELLED`, posti subito `AVAILABLE`.
- **Provider non risponde mai**: hold resta `HELD` fino a `expires_at`; il sweeper lo scade e libera i posti.
- **Provider risponde dopo la scadenza**: la condizione `status='HELD' AND expires_at > now()` fallisce. Il pagamento viene registrato come tardivo, si fa refund/void, non si emette biglietto. Anche se il sweeper non ha ancora liberato i posti, il sistema non li vende per quel pagamento tardivo. Se i posti sono già stati riallocati o venduti a un altro, non c’è overselling.
- **Provider conferma due volte**: idempotency key e `status='PAID'` evitano doppio ticket; `tickets(seat_id) UNIQUE` è la difesa finale.
- **Provider conferma prima della scadenza**: transazione `HELD→PAID` e `HELD→SOLD`, ticket emesso.

Regola: il TTL deve essere maggiore della latenza massima normale del provider, ad esempio **60 s** con max 30 s, o **90 s** se hai retry. TTL più lungo protegge i pagamenti lenti ma blocca inventario; TTL più corto aumenta i refund tardivi.

---

## 4. Difetti della proposta “contatore Redis con DECR + scrittura asincrona su PostgreSQL”

La proposta non è sicura per zero overselling. Difetti concreti:

1. **Due fonti di verità non transazionali**  
   Redis decrementa e PostgreSQL viene scritto dopo, asincronamente. Non esiste una transazione atomica tra “posto riservato in Redis” e “posto HELD/SOLD in PostgreSQL”. Se il processo muore dopo `DECR` e prima dell’enqueue, il posto è perso: contatore decrementato, DB invariato.

2. **`DECR` non identifica il posto**  
   Un contatore totale non garantisce che due utenti non riservino lo stesso `seat_id`. Se Redis permette due prenotazioni per lo stesso posto e PG scrive dopo, senza un vincolo atomico per posto si può vendere due volte. Con vincolo PG, la seconda scrittura fallisce, ma l’utente può aver già pagato → posto perso/refund.

3. **Redis volatile / eviction / failover**  
   Se Redis si riavvia, viene evicted o perde persistenza, il contatore può tornare a 50.000 o essere inconsistente. Se Redis è usato per decidere disponibilità, si può accettare più di 50.000 posti. Se viene ricostruito da PG, le `DECR` pendenti in coda possono essere perse o duplicate.

4. **Backlog della coda**  
   Redis decrementa subito, PG aggiorna dopo. Durante il backlog, il sistema dice “posto riservato” ma PG non lo sa. Se la coda è in ritardo, un posto già venduto in PG può essere offerto perché Redis non ha aggiornato lo stato per-seat. Se la coda è persa, molti `DECR` non arrivano mai a PG → posti persi.

5. **Crash tra DECR e enqueue**  
   `DECR` può riuscire e l’enqueue fallire. Il contatore diminuisce, ma nessuna riga PG viene creata. Inventario “perso” fino a una riconciliazione, che però non può ricostruire quale posto fosse stato riservato.

6. **Dup delivery / retry senza idempotenza**  
   La coda può duplicare messaggi. Se il consumer non è idempotente, scrive due volte. Se PostgreSQL non ha vincoli per posto, overselling. Se ha vincoli, una scrittura viene scartata e l’utente può aver pagato senza posto.

7. **Rilascio asincrono con INCR**  
   Se un hold scade, il rilascio deve fare `INCR` e aggiornare PG. Se `INCR` riesce ma PG non viene aggiornato, Redis dice “disponibile” mentre PG ha ancora HELD/SOLD. Un nuovo `DECR` può riallocare lo stesso posto: PG lo rifiuta o, senza vincolo, overselling. Se `INCR` fallisce, il posto resta bloccato per sempre → posto perso.

8. **Pagamento tardivo dopo scadenza**  
   Un contatore Redis non rappresenta lo stato per-seat né l’expiry. Se un pagamento conferma dopo la scadenza e la coda scrive “SOLD” senza controllo `expires_at`, si vende un hold scaduto. Serve la transazione PG con `expires_at > now()`.

9. **Multi-posto non atomico**  
   `DECR n` non garantisce che tutti gli n posti siano disponibili. La scrittura PG asincrona può riuscire su 2 posti su 4. Il contatore Redis non sa quali posti sono stati bloccati.

Conclusioni: Redis può essere usato per waiting room, rate limit, cache e contatori operativi, **non come inventario autoritativo**. La proposta porta a:
- overselling se Redis è fonte di verità e PG non ha vincoli atomici per posto;
- posti persi se `DECR` avviene ma la scrittura PG fallisce/arriva in ritardo;
- refund e ticket mancanti quando PG rifiuta un posto già riservato in Redis;
- inconsistenza dopo failover/eviction/duplicazione della coda.

Per zero overselling serve una fonte autoritativa per-seat e transazionale: PostgreSQL con `UPDATE` condizionale e `UNIQUE(seat_id)`. Redis può sincronizzare/accelerare solo come cache, con riconciliazione idempotente.

---

## 5. I tre guasti più probabili il giorno delle vendite

1. **Provider di pagamento lento, instabile o senza risposta**  
   È il rischio principale: latenza 2–30 s e possibili timeout. Il sistema: chiamate asincrone, timeout espliciti, retry con backoff, idempotency key, circuit breaker, TTL, sweeper, refund per conferme tardive. Non tiene transazioni DB aperte durante la chiamata al provider. Se il provider è down, gli hold scadono e i posti vengono liberati; nessun biglietto senza conferma.

2. **Burst di apertura e contenção sui posti caldi**  
   500.000 utenti in 60 s generano 8.333 utenti/s. Senza controllo, il DB riceverebbe migliaia di hold/s e decine di migliaia di seat update/s. Il sistema: waiting room, admission a ~700 hold/s / 10.000 sessioni, backpressure, PgBouncer, `UPDATE` condizionale, 409 sui conflitti, replica per browsing. Se il DB è saturo, il sistema fallisce chiuso: non crea hold e non vende.

3. **Bot / scalping / credential stuffing**  
   I bot possono amplificare le richieste e competere per i posti. Il sistema: WAF, CAPTCHA/Turnstile, proof-of-work, rate limit per IP/account/ASN, account verificato, fingerprint, idempotenza, max 4 posti, un solo hold attivo per utente. I bot vengono filtrati prima del DB; il DB vede solo checkout ammessi.

---

## 6. Cosa misuro e quali allarmi metto

### Metriche

- Ingress: RPS totali, utenti/s, richieste per IP, blocchi WAF, CAPTCHA pass/fail, queue length, admission rate.
- Checkout: hold creati/s, hold riusciti/s, 409/conflitti, violazioni “max 4 posti”, richieste duplicate/idempotenza.
- DB: p50/p95/p99 di transazione, connection pool saturation, lock waits, deadlocks, rollback rate, row updates/s.
- Inventario: `AVAILABLE + HELD + SOLD = 50.000`, posti con più di un hold attivo, posti SOLD senza ticket, ticket duplicati, differenza tra `seats SOLD` e `tickets`.
- Hold: HELD attivi, EXPIRED, CANCELLED, PAID; hold oltre TTL; rilascio posti/s; lag del sweeper.
- Pagamento: p95/p99 provider latency, timeout rate, no-response rate, declined rate, retry count, conferme tardive dopo expiry, refund rate, circuit breaker state.
- Coda/outbox: backlog, consumer lag, eventi duplicati.
- Redis: latency, memoria, eviction, failover.

### Allarmi concreti

- **Invariante violata**: qualsiasi posto con due ticket, `SOLD` senza ticket, `AVAILABLE+HELD+SOLD != 50.000`, hold attivo con posti non coerenti → page immediata.
- DB p99 > 1 s o pool > 80% saturo per 2 minuti → allarme.
- Payment timeout/no-response > 10% o p95 > 30 s per 1 minuto → allarme e circuit breaker.
- Late confirmations dopo expiry > 0,1% → pager; significa TTL insufficiente.
- Hold HELD con `expires_at < now() - 5s` → sweeper non sta funzionando.
- Queue length > 100.000 e admission < 500/s → allarme.
- Redis eviction > 0 o failover → allarme, ma non deve impattare l’inventario perché Redis non è autoritativo.
- Conflict rate > 50% su una sezione → hot-seat contention; allarme operativo.
- Ticket issuance failures > 0,5% → allarme.
- Sold-out reachable: quando `SOLD=50.000`, il sistema deve smettere di creare hold e rispondere “sold out” idempotentemente.
