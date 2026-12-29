"""Polymarket API helpers (read-only). Stdlib only.

PROTECTED CORE — the trading agent must not edit files under core/.
"""
import json
import time
import urllib.parse
import urllib.request

GAMMA = "https://gamma-api.polymarket.com"
CLOB = "https://clob.polymarket.com"
UA = {"User-Agent": "pearl-explorations-paper-trader/0.1"}


def get_json(url, params=None, retries=3, body=None):
    """GET url as JSON, or POST body as JSON when one is given. A list value in
    params repeats the parameter."""
    if params:
        url = url + "?" + urllib.parse.urlencode(params, doseq=True)
    data = None if body is None else json.dumps(body).encode()
    headers = UA if body is None else {**UA, "Content-Type": "application/json"}
    last_err = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, data=data, headers=headers)
            with urllib.request.urlopen(req, timeout=30) as resp:
                return json.load(resp)
        except Exception as e:  # noqa: BLE001 — retry then surface
            last_err = e
            time.sleep(1.5 * (attempt + 1))
    raise RuntimeError(f"GET {url} failed after {retries} tries: {last_err}")


# docs.polymarket.com/market-data/discover-markets: "Repeat the parameter as
# `version=v1&version=v2` to include both. [...] Omission uses the current
# server default of CTF events (v1)." So a listing that omits it never sees V2.
LISTED_VERSIONS = ["v1", "v2"]


def gamma_markets(**params):
    """List Gamma markets on every version, unless the caller names its own."""
    params.setdefault("version", LISTED_VERSIONS)
    return get_json(f"{GAMMA}/markets", params)


def gamma_market(market_id):
    return get_json(f"{GAMMA}/markets/{market_id}")


# docs.polymarket.com/api-reference/markets/list-market-clarifications: "the
# notes that resolve ambiguity in how a market settles". The market record's
# description does not reliably include them.
UNPUBLISHED_NOTE_STATES = {"failed", "cancelled"}


def clarification_time(note):
    """When a note was published: on chain, or when created if not there yet."""
    return note.get("txTimestamp") or note.get("createdAt") or ""


def clarifications(market_id):
    """A market's rule clarifications, oldest first. Order is by publish time,
    because a lower id can be published later (market 3071800: 21906 went out
    71 minutes after 21908)."""
    notes = get_json(f"{GAMMA}/market-clarifications",
                     {"market_id": market_id, "limit": 100})
    return sorted((n for n in notes if n.get("state") not in UNPUBLISHED_NOTE_STATES),
                  key=lambda n: (clarification_time(n), n["id"]))


def clob_book(token_id):
    return get_json(f"{CLOB}/book", {"token_id": token_id})


def clob_books(token_ids):
    """Books of up to 500 CLOB tokens in one request (docs.polymarket.com/
    market-data/prices-order-books). A token with no book may be left out."""
    return get_json(f"{CLOB}/books", body=[{"token_id": t} for t in token_ids])


def _float(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def book_quote(token_id):
    """Best bid and ask of a CLOB token (None if a side is empty), its ask levels
    as (price, size in shares) cheapest first, and the book's min_order_size in
    shares (None when absent)."""
    book = clob_book(token_id)
    bids = [float(b["price"]) for b in book.get("bids", [])]
    asks = sorted((float(a["price"]), float(a["size"])) for a in book.get("asks", []))
    return {"bid": max(bids) if bids else None, "ask": asks[0][0] if asks else None,
            "asks": asks, "min_order_size": _float(book.get("min_order_size"))}


def bid_depth_usd(book):
    """Dollars resting on the bid side of one CLOB book."""
    return sum(float(b["price"]) * float(b["size"]) for b in book.get("bids", []))


def last_trade_price(token_id):
    """Last traded price of a CLOB token, None if it never traded. The book's
    own last_trade_price is market-wide (both outcome books of a market
    carry the same value), so read this per-token endpoint instead; it
    answers a never-traded token with a "0.5" placeholder and an empty side."""
    r = get_json(f"{CLOB}/last-trade-price", {"token_id": token_id})
    return _float(r.get("price")) if r.get("side") else None


def best_prices(token_id):
    """Return (best_bid, best_ask) for a CLOB token, None if side empty."""
    q = book_quote(token_id)
    return q["bid"], q["ask"]


# docs.polymarket.com/concepts/prices-orderbook: "The displayed price is the
# midpoint of the bid-ask spread. If the spread is wider than $0.10, the last
# traded price is shown instead." A one-sided book has no spread, so it shows
# the last trade too; with no last trade, fall back to whatever the book has.
DISPLAY_MAX_SPREAD = 0.10


def displayed_price(token_id, bid, ask):
    """(price, source) Polymarket displays for a token's book: source is
    "mid", "last_trade", or "book" for the no-trade fallback; price is None
    for an empty, never-traded book. Fetches the last trade only when used."""
    two_sided = bid is not None and ask is not None
    if two_sided and round(ask - bid, 4) <= DISPLAY_MAX_SPREAD:
        return (bid + ask) / 2, "mid"
    last = last_trade_price(token_id)
    if last is not None:
        return last, "last_trade"
    return ((bid + ask) / 2 if two_sided else bid if bid is not None else ask), "book"


def taker_fee_per_share(market, price):
    """Taker fee in USDC per share bought at price, from the Gamma market record.

    docs.polymarket.com/trading/fees: "fee = C x feeRate x p x (1 - p)" on
    markets with feesEnabled; market-details documents feeSchedule.rate and an
    exponent "applied to the price component". Raises ValueError when fees are
    enabled but the record carries no usable rate, so a fill never assumes zero.
    """
    if not market.get("feesEnabled"):
        return 0.0
    sched = market.get("feeSchedule") or {}
    rate, exponent = _float(sched.get("rate")), _float(sched.get("exponent", 1))
    if rate is None or exponent is None:
        raise ValueError(f"feesEnabled but feeSchedule is {sched!r}")
    return rate * (price * (1 - price)) ** exponent


# Gamma tags each market with the CLOB protocol it trades on, and the version
# alone selects the outcome ids: clobTokenIds for "v1", positionIds for "v2".
# Both fields can be populated, so their presence does not select the
# protocol (docs.polymarket.com/market-data/market-details). The V2 migration
# guide says to "Reject missing or unsupported versions", so an untagged market
# is rejected too (market_version returns None).
SUPPORTED_VERSIONS = {"v1", "v2"}
# docs.polymarket.com/trading/positions/how-positions-work: a V2 Position ID's
# first byte is its module: 1 BinaryModule, 2 NegRiskModule, 3 CombinatorialModule.
V2_BINARY_MODULE = 1


def market_version(market):
    return market.get("version")


def position_module(position_id):
    """Module of a decimal V2 position id, None for any other id."""
    text = str(position_id)
    return int(text) >> 248 if text.isascii() and text.isdigit() else None


def tradable(market):
    """True when Phil can bet this market: V1, or binary V2. Neg-risk and
    combinatorial V2 markets settle on contracts Pearl Connect does not sign for,
    so they stay read-only, with any unsupported or untagged version."""
    version = market_version(market)
    if version == "v1":
        return True
    ids = token_ids(market) if version == "v2" else None
    return bool(ids) and not market.get("negRisk") \
        and all(position_module(i) == V2_BINARY_MODULE for i in ids)


def token_ids(market):
    """CLOB token ids of a gamma market record in outcome order, or None when
    the market is on an unsupported protocol version or its ids or outcome
    names are unusable. Outcome names must be strings: market_tokens keys on
    them (core/fuzz_pmapi.py found a record with dict names crashing it)."""
    version = market_version(market)
    if version not in SUPPORTED_VERSIONS:
        return None
    # V1 ids are a JSON-encoded array, V2 ids a plain array.
    raw = market.get("positionIds" if version == "v2" else "clobTokenIds")
    try:
        ids = json.loads(raw) if isinstance(raw, str) else raw
        outcomes = json.loads(market.get("outcomes") or "null")
    except (ValueError, TypeError):
        return None
    if not (isinstance(ids, list) and isinstance(outcomes, list)
            and ids and len(ids) == len(outcomes)
            and all(isinstance(o, str) for o in outcomes)):
        return None
    return ids


def market_tokens(market):
    """Map outcome name -> clob token id for a gamma market record, or None
    when token_ids() cannot read the market."""
    ids = token_ids(market)
    if ids is None:
        return None
    return dict(zip(json.loads(market["outcomes"]), ids))
