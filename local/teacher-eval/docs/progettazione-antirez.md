# Progettazione vendita biglietti — antirez Q2

_32768 token, 27.7 min, finish: length_

> **Nota:** risposta troncata al limite di 32.768 token (finish_reason = length): mancano le sezioni successive.

---

## 1. Stima numerica del carico

Assunzioni di dimensionamento: 50.000 posti, 500.000 utenti nei primi 60 s, ordine medio 2 posti, TTL blocco 15 min, cap iniziale verso il provider di pagamento 300 TPS, picco di traffico 3× la media.

| Grandezza | Conto | Risultato |
|---|---:|---:|
| Arrivi utenti | 500.000 / 60 s | **8.333 utenti/s medi**; picco realistico **20.000–25.000 utenti/s** |
| Join alla waiting room | 1 POST per utente | **500.000 scritture totali**, 8.333/s medi, 25.000/s di picco |
| Polling stato coda | 500.000 utenti / 20 s, con jitter/backoff | **16.700–25.000 req/s**; da dimensionare l’edge per **30.000–50.000 req/s** complessivi |
| Traffico edge/CDN | landing + asset + polling + WAF | **25.000–50.000 req/s** al T0; il 90–95% servito da CDN |
| Admission al core | scelta: 1.000 utenti/s ammessi, token 120 s, stop se posti disponibili ≤ bloccati + buffer | **core API 3.000–7.000 req/s**; mai 500.000 utenti contro PostgreSQL |
| Tentativi di blocco | max 1.500/s globali, 1 per utente ogni 2 s | 1.500 tentativi/s di picco, ma solo fino a esaurimento posti |
| Posti bloccati/s | 1.500 tentativi × 2 posti/ordine | **~3.000 righe seats aggiornate/s** |
| Ordini creati/s | ~1.500/s nei primi secondi finché ci sono posti | **25.000 ordini totali** con media 2 posti/ordine |
| Scritture DB al picco | ordine 1 + 2 seats + 2 order_seats + 1 outbox + 1 idempotenza per blocco | **~6–9.000 righe/s**, **~1.000–1.500 tx/s** |
| Chiamate al provider | cap 300 TPS | 25.000 pagamenti / 300 = **~83 s** per smaltire; con TTL 15 min è sicuro |
| Pagamenti in-flight | 300 × latenza 10 s / 30 s | **3.000–9.000 richieste concorrenti**; il cap va negoziato col provider o abbassato adattivamente |
| Callback/webhook provider | ordine di grandezza | **fino a 300/s**, poi reconciliazione |
| Biglietti emessi | 50.000 totali | fino a **300–500/s** di generazione QR/PDF, poi burst |

Senza waiting room, 8.333 utenti/s × 1 tentativo di blocco × 2 posti = **~16.700 aggiornamenti seat/s** più ordini e idempotenza: >50.000 righe/s, con lock contention e connessioni DB fuori controllo. Per questo il core non vede mai tutti i 500.000.

Dimensione dati:

| Dato | Conto | Dimensione |
|---|---:|---:|
| Coda Redis | 500.000 token × ~150 B incluso overhead | **~75–200 MB** Redis |
| Seat cache | 50.000 posti, 1–2 bit/posto + metadati | **~7 KB bitmap**, JSON completo ~2–3 MB |
| `seats` | 50.000 × ~250 B | **10–15 MB** + indici ~20 MB |
| `orders` | 25.000 × ~1 KB | **25 MB** |
| `order_seats` | 50.000 × ~48 B | **2,5 MB** |
| `payment_events` | 25.000 ordini × 2 eventi × ~1 KB | **~50 MB** |
| `tickets` | 50.000 × ~1 KB | **~50 MB** |
| Outbox/audit vendita | ~100.000 eventi × ~1 KB | **~100 MB** |
| PDF/QR in object storage | 50.000 × 100 KB PDF | **~5 GB** PDF + ~250 MB QR |
| Kafka/log audit | eventi sintetici | **~100 MB–1 GB/giorno**, retention separata |

Totale DB relazionale per la vendita: **<500 MB**; non serve shardare i 50.000 posti.

---

## 2. Architettura

### Componenti

1. **Edge CDN/WAF/bot management — Cloudflare/Akamai/Fastly**
   - Serve landing e asset statici.
   - Rate limit per IP/ASN/account, challenge CAPTCHA/proof-of-work su traffico sospetto, TLS fingerprinting, Bot Management.
   - Perché: 25.000–50.000 req/s al T0 non devono arrivare al core.

2. **Virtual Waiting Room — API dedicata + Redis 7 Cluster**
   - 3 shard Redis + replica, AOF ogni secondo; sorted set per coorti di arrivo e set di deduplica per `account_id`.
   - Ogni join restituisce un token firmato HMAC con `queue_id`, `account_id`, `issued_at`, nonce casuale.
   - Perché: assorbe 500.000 utenti e 8.333 join/s medi, 25.000/s di picco, fuori dal DB dei posti. La coda non è autoritativa per l’inventario.

3. **Admission Controller**
   - Worker Go che estrae dalla coda e firma un **admission token** HMAC/JWT, bound a `account_id` e `device_id`, TTL 120 s, `jti` monouso memorizzato in Redis.
   - Rilascia token solo se: PostgreSQL p99 < 200 ms, connessioni < 70%, pagamenti pending sotto soglia, posti disponibili > bloccati + buffer.
   - Perché: trasforma 500.000 utenti in un flusso controllato di 1.000 utenti/s verso il core. Senza, PostgreSQL collassa.

4. **API Gateway — Envoy/Nginx**
   - Verifica token di admission, rate limit per account/token, routing.
   - Rifiuta richieste senza token valido verso endpoint di blocco/pagamento.
   - Perché: enforcement centralizzato e misurabile.

5. **Core Inventory/Order Service — Go, stateless, Kubernetes/ECS**
   - Unico writer di `seats`. Gestisce disponibilità, blocco, ordine, scadenza, pagamento.
   - Perché: seats e orders devono stare nella stessa transazione PostgreSQL; separarli con microservizi e code introduce rischio di overselling.

6. **PostgreSQL 16 primary + standby sincrono, PgBouncer**
   - `seats`, `orders`, `order_seats`, `payment_events`, `tickets`, `outbox`.
   - Solo il primary accetta scritture; read replica solo per report, mai per lock o decisioni di vendita.
   - Perché: unico punto di verità e serializzazione atomica. 50.000 posti sono pochi; meglio un DB forte che sharding distribuito con transazioni distribuite.

7. **Redis cache inventario**
   - Cache seat map/availability, TTL 1 s, invalidazione pub/sub dopo blocco/rilascio.
   - Solo cache: se stale, il blocco esatto viene rifiutato dal DB.
   - Perché: riduce letture DB; non autorizza mai una vendita.

8. **Payment Service + worker outbound**
   - Crea payment intent con idempotency key = `order_id`; timeout 35 s, retry con backoff, circuit breaker.
   - Webhook endpoint con verifica firma, deduplica su `provider_event_id`.
   - Perché: latenza 2–30 s e risposte mancanti non devono bloccare transazioni DB o tenere lock aperti.

9. **Transaction Outbox + Kafka/SQS**
   - Eventi `payment_requested`, `seats_released`, `ticket_ready`, `refund_requested` scritti nella stessa transazione DB.
   - Worker consumano e fanno side-effect esterni.
   - Perché: evitare dual-write DB/provider/email.

10. **Ticketing/Issuance + S3/KMS + SES**
    - Inserisce la riga `tickets` nella transazione di pagamento; genera QR/PDF asincrono in S3, firma con KMS, invia email.
    - Perché: il biglietto è valido solo se la riga ticket è unica e legata a un posto `SOLD`.

11. **Observability**
    - OpenTelemetry → Prometheus/Grafana, Jaeger, Loki; metriche business e invariant check.

### Flusso dall’ingresso al biglietto emesso

1. L’utente apre la landing: CDN + WAF + bot scoring.
2. Autenticazione; `POST /queue/join`. WAF rate-limit, deduplica per account; Redis inserisce token con priorità casuale per coorte (es. finestre da 10 s, per ridurre il vantaggio dei bot velocissimi).
3. Il client polla `/queue/status` ogni 20–30 s con jitter. L’edge risponde da cache/Redis.
4. L’Admission Controller ammette N utenti/s e restituisce admission token firmato, legato all’account.
5. L’utente ammesso chiama `GET /seats`: seat map da Redis cache; disponibilità approssimativa.
6. L’utente seleziona 1–4 posti e chiama `POST /orders/holds` con `Idempotency-Key`. Il core esegue la transazione di blocco su PostgreSQL.
7. Se il blocco riesce: ordine `PENDING_PAYMENT`, `expires_at = now()+15 min`; outbox `payment_requested`. Risposta immediata con `order_id` e stato “processing”.
8. Payment worker crea/aggiorna payment intent sul provider con idempotency key `order_id`; timeout e retry. Il client vede pagina “pagamento in corso” e polla `GET /orders/{id}`.
9. Provider callback/webhook arriva al Payment Service; transazione: se ordine ancora `PENDING_PAYMENT` ed entro scadenza, passa a `PAID`, seats da `HELD` a `SOLD`, inserisce `tickets`, inserisce outbox `ticket_ready`.
10. Ticket issuer genera QR/PDF, carica su S3, invia email. Il biglietto valido è la riga `tickets.status='VALID'` con unique per seat.

**Perché questa separazione:** waiting room e admission isolano la domanda dal DB; PostgreSQL è l’unico lock authority; Redis è solo cache/admission; payment worker e outbox assorbono latenza/fallimenti esterni; ticketing asincrono evita di tenere transazioni aperte mentre si genera un PDF.

Compromessi espliciti:
- La waiting room aggiunge attesa ma protegge PostgreSQL.
- Un solo primary PostgreSQL è un bottleneck verticale; a 1–1,5k tx/s e <500 MB è accettabile. Sharding dei posti porterebbe piu problemi che benefici.
- Un solo ordine attivo per utente riduce frodi e race, ma rende più rigida l’esperienza.
- Il blocco è tutto-o-niente: meno successi parziali, più retry.

---

## 3. Meccanismo esatto che garantisce zero overselling

### Stato e schema dati

Un posto è venduto solo tramite transizione atomica della riga `seats`; Redis non decide mai l’inventario.

```sql
-- seats: unica fonte di verità per ogni posto
CREATE TABLE seats (
  seat_id        bigint PRIMARY KEY,
  section        text   NOT NULL,
  row_no         int    NOT NULL,
  seat_no        int    NOT NULL,
  status         text   NOT NULL CHECK (status IN ('AVAILABLE','HELD','SOLD','BLOCKED')),
  order_id       uuid   NULL,
  hold_expires_at timestamptz NULL,
  version        bigint NOT NULL DEFAULT 0,
  CHECK (status <> 'HELD' OR (order_id IS NOT NULL AND hold_expires_at IS NOT NULL)),
  CHECK (status <> 'SOLD' OR (order_id IS NOT NULL AND hold_expires_at IS NULL)),
  UNIQUE (section, row_no, seat_no)
);

CREATE INDEX seats_expiry_idx ON seats(hold_expires_at)
  WHERE status = 'HELD';

-- orders
CREATE TABLE orders (
  order_id          uuid PRIMARY KEY,
  user_id           bigint NOT NULL,
  status            text NOT NULL CHECK (status IN (
                        'PENDING_PAYMENT','PAID','FULFILLED',
                        'EXPIRED','FAILED',
                        'PAYMENT_CONFIRMED_LATE','REFUND_PENDING','REFUNDED')),
  seat_count        int NOT NULL CHECK (seat_count BETWEEN 1 AND 4),
  idempotency_key   text NOT NULL,
  payment_intent_id text NULL UNIQUE,
  amount_cents      bigint NOT NULL,
  created_at        timestamptz NOT NULL,
  expires_at        timestamptz NOT NULL,
  paid_at           timestamptz NULL,
  provider_event_ts timestamptz NULL,
  UNIQUE (user_id, idempotency_key)
);

--
