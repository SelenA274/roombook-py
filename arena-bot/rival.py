"""My arena bot: quiet slots, cheap bids, a guard on every bid, and rule-aware trading."""

DAILY_LIMIT = 2                   # roombook R4: at most two bookings per day
MIN_MINUTES, MAX_MINUTES = 30, 180  # roombook R2: the length of one booking
FOLLOW_MINUTES = 180              # a player who copies my last start can book up to 3 hours from it
PEAK_HOURS = (9 * 60, 13 * 60)    # the hours that simple bots try first (09:00, 10:00, 11:00, 12:00)
DAY_HOURS = (13 * 60, 18 * 60)    # afternoon players, and the middle of a free window
PRICE_PER_RISK = 0.045            # share of a need's value per point of risk, for one need per day
BLOCK_START_RISK = 3              # the broker and "first free slot" bots start where a block starts
STATUS_KEYS = ("agent", "balance", "open_bids_credits", "needs", "bookings")
OPEN_DAY = 0.5                    # more than half of all room time is still free: nobody has to fight
HIGH_VALUE = 1.25                 # a need worth 25% more than my average need is worth fighting for
HIGH_VALUE_PUSH = 2.0             # ... so to beat a known price there, I may pay twice as much of its value
OUTBID_SHARE = 0.25               # to beat a known price, pay at most 1/4 of the need's value (in points)
PACE_HEADROOM = 1.0               # a need may take this many times its fair share of the balance
TAIL_RISK = 0                     # extra risk for a slot with the room's last free half hour
TAIL_CREDITS = 1                  # ... 1 credit is enough there: on an equal bid, the first bid wins
PRICE_CAP_MARGIN = 1              # pay at most 1 more than the best price another player won with yesterday
STEAL_RISK = 0                    # extra risk for a slot that the scoring may give to another need


def play(game, phase):
    """In a live match every call goes over the network: a reply can be an error, like NO_CONNECTION.
    The bot checks each reply with usable() and stops the turn quietly when one is missing."""
    if phase == "bids":
        bid_for_today(game)
    elif phase == "trading":
        evaluate_offers(game)


# ---------------------------------------------------------------- bidding
def bid_for_today(game):
    market = game.see_market()
    status = game.my_status()
    rules = usable(game.rules()) or {}
    if not usable(market, "round", "date", "day", "rooms") or not usable(status, *STATUS_KEYS):
        return
    today = market["round"] - 1

    todays = sorted((n for n in status["needs"] if n["day"] == today), key=lambda n: -n["value"])
    held_today = [b for b in status["bookings"] if b["start"][:10] == market["date"]]
    room_for = max(0, DAILY_LIMIT - len(held_today))
    if not todays or not room_for:
        return

    avoid = times_to_avoid(market, status, rules)
    prices = rival_prices(market, status["agent"])
    # The highest price another player won with yesterday. Players change their prices, so only the
    # latest round counts. With sealed bids (or on day 1) there is nothing to see: no cap.
    price_cap = max((c for *_, c in prices), default=0)
    open_day = free_share(market) > OPEN_DAY
    obvious = obvious_rooms(market["rooms"])
    later_value = sum(n["value"] for n in status["needs"] if n["day"] > today)
    mean_value = sum(n["value"] for n in status["needs"]) / max(1, len(status["needs"]))
    length_rule = rules.get("length_rule", "at_least")

    placed = []                   # my bids of this phase: the market does not show them
    targets = []                  # (need, room, minutes) of my bids today: which need each booking is for

    # 1. The main bid for the most valuable needs that the daily limit allows. First plan them all ...
    plan, planned = [], []
    for i, need in enumerate(todays[:room_for]):
        slots = ranked_slots(need, market["rooms"], avoid, obvious, planned, status["agent"])
        if not slots:
            continue
        risk, room, start = slots[0]
        value_left = later_value + sum(n["value"] for n in todays[i:])
        # The price facts travel inside the need: choose_credits keeps its signature (rival.py replaces it).
        contest = contested_price(room["room_id"], start, need["minutes"], prices)
        priced = dict(need, contest=contest, high=need["value"] >= HIGH_VALUE * mean_value)
        credits = choose_credits(priced, status, rules, risk, value_left, open_day)
        if price_cap and contest < price_cap:        # nobody paid more yesterday: do not pay far more today
            credits = min(credits, max(TAIL_CREDITS, price_cap + PRICE_CAP_MARGIN))
        if is_tail(room, start, need["minutes"]):
            credits = max(credits, TAIL_CREDITS)
        plan.append([need, risk, room, start, credits])
        planned.append((room["room_id"], to_minutes(start), to_minutes(start) + need["minutes"]))
    keep_score_order(plan, length_rule, rules.get("leftover_credit_value", 0.25))

    # ... then place them, the most valuable need first.
    for need, _, room, start, credits in plan:
        status = usable(game.my_status(), *STATUS_KEYS)
        if not status:
            return
        credits = min(credits, status["balance"] - status["open_bids_credits"])
        if bid(game, status, room, start, need["minutes"], credits, placed):
            targets.append((need, room, need["minutes"]))

    # 2. A 1-credit bid only for the needs beyond the daily limit. A need with a main bid gets no spare bid:
    #    bot.py adds them, and pays a credit each time a spare bid wins next to a main bid that won too.
    for i, need in enumerate(todays):
        if i < room_for:
            continue
        slots = ranked_slots(need, market["rooms"], avoid, obvious, placed, status["agent"],
                             targets, length_rule)
        if slots:
            _, room, start = slots[0]
            status = usable(game.my_status(), *STATUS_KEYS)
            if not status:
                return
            if bid(game, status, room, start, need["minutes"], 1, placed):
                targets.append((need, room, need["minutes"]))


def usable(reply, *keys):
    """The reply if it is a dict with all these keys, else None (an error, or a broken connection)."""
    if isinstance(reply, dict) and reply.get("ok", True) and all(k in reply for k in keys):
        return reply
    return None


def free_share(market):
    """How much of today's room time is still free (1.0 = an empty library)."""
    close = 14 * 60 if market["day"] == "Friday" else 22 * 60
    total = len(market["rooms"]) * (close - 8 * 60) // 30
    free = sum(len(room["free_30min_starts"]) for room in market["rooms"])
    return free / total if total else 0


def ranked_slots(need, rooms, avoid, obvious, placed, me="", targets=(), length_rule="at_least"):
    """Every edge slot that fits the need and none of my bids, the quietest first: (risk, room, start).
    Between equally quiet slots, one that the scoring cannot give to another of my needs today comes
    first (see steals); then my own name decides, so copies of this bot do not all pick the same one."""
    seed = sum(map(ord, me))
    slots = []
    for room in rooms:
        if not fits(need, room):
            continue
        stolen = steals(need, room, targets, length_rule)
        last_start = max((to_minutes(t) for t in room["free_30min_starts"]), default=-1)
        for start, edge_gap, at_block_start in edge_starts(room, need["minutes"]):
            slot = (room["room_id"], to_minutes(start), to_minutes(start) + need["minutes"])
            if any(same_room_overlap(slot, other) for other in placed):
                continue
            risk = slot_risk(slot, room, avoid, obvious, edge_gap) + BLOCK_START_RISK * at_block_start
            tail = slot[2] - 30 == last_start
            risk += TAIL_RISK * tail + STEAL_RISK * stolen
            personal = (seed + sum(map(ord, room["room_id"])) + slot[1] // 30) % 3
            slots.append((risk, tail, stolen, personal, room["capacity"], slot[1], room["room_id"],
                          room, start))
    slots.sort(key=lambda s: s[:7])
    return [(s[0], s[7], s[8]) for s in slots]


def steals(need, room, targets, length_rule="at_least"):
    """True when a booking for `need` in `room` could be scored for another need of mine instead.

    The score gives each need, the most valuable first, the first booking that covers it, in an order
    that I cannot see. If my booking for this need also covers a more valuable need, and the booking I
    bid for that need does not cover this one, the scoring may use this booking up and this need loses.
    The same goes the other way round for a less valuable need whose booking would cover this one."""
    for other, other_room, other_minutes in targets:
        if other["id"] == need["id"]:
            continue
        mine_covers_other = covers(other, room, need["minutes"], length_rule)
        other_covers_mine = covers(need, other_room, other_minutes, length_rule)
        if mine_covers_other != other_covers_mine and (
            (mine_covers_other and other["value"] >= need["value"])
            or (other_covers_mine and other["value"] <= need["value"])
        ):
            return True
    return False


def keep_score_order(plan, length_rule="at_least", credit_value=0.25):
    """Make the scoring give each planned booking to the need I bid it for.

    The score takes my needs from the most valuable down, and gives each the first booking that covers
    it, in the order the bookings were made. Clearing makes the higher bids first, and between equal
    bids the earlier one. The plan is in score order and is placed in that order, so when a booking for
    a later need could also cover an earlier need, the earlier need's bid must be at least as high.
    That costs a credit or two; a booking that goes to the wrong need costs a whole need.
    plan: [need, risk, room, start, credits], in score order. Changes the credits in place."""
    for j in range(len(plan) - 1, 0, -1):
        later_need, _, later_room, _, later_credits = plan[j]
        for i in range(j):
            earlier = [(plan[i][0], plan[i][2], plan[i][0]["minutes"])]
            extra = later_credits - plan[i][4]
            if extra > 0 and extra * credit_value < later_need["value"] and steals(
                later_need, later_room, earlier, length_rule
            ):
                plan[i][4] = later_credits


def covers(need, room, minutes, length_rule="at_least"):
    """Would a booking of `minutes` in `room` on the need's day cover it (T10 decides 'long enough')?"""
    long_enough = minutes == need["minutes"] if length_rule == "exact" else minutes >= need["minutes"]
    return fits(need, room) and long_enough


def bid(game, status, room, start, minutes, credits, placed):
    """Place one bid, but only if my guard says the arena would accept it."""
    if not guard_bid(status, room, start, minutes, credits, placed):
        return False
    end = add_minutes(start, minutes)
    if not usable(game.place_bid(room["room_id"], start, end, credits)):
        return False
    placed.append((room["room_id"], to_minutes(start), to_minutes(start) + minutes))
    return True


def rival_prices(market, me):
    """Yesterday's public winning bids of the other players: (room_id, start, end, credits).
    Players repeat themselves, so this is the best guess of what a slot costs today."""
    prices = []
    for win in market.get("last_winning_bids") or []:
        if not isinstance(win, dict) or win.get("agent") == me:
            continue
        credits, start, end = win.get("credits"), win.get("start"), win.get("end")
        if not isinstance(credits, int) or not isinstance(start, str) or not isinstance(end, str):
            continue
        prices.append((win.get("room_id"), to_minutes(start[11:16]), to_minutes(end[11:16]), credits))
    return prices


def is_tail(room, start, minutes):
    """Does this slot hold the room's last free half hour? A blocker takes exactly that one."""
    last = max((to_minutes(t) for t in room["free_30min_starts"]), default=-1)
    return to_minutes(start) + minutes - 30 == last


def contested_price(room_id, start, minutes, prices):
    """The highest price another player paid yesterday for this room at these hours (0: nobody)."""
    a = to_minutes(start)
    return max((c for r, s, e, c in prices if r == room_id and overlap(a, a + minutes, s, e)), default=0)


def times_to_avoid(market, status, rules):
    """Time windows where other players will probably bid today, as (room_id or None, start, end, weight).

    - Players who copy me: winning bids are public, also mine. They go to my last start, in any room.
    - Players repeat themselves: yesterday's winners will often bid the same room and hour again.
    With sealed bids (T3) nobody sees where I won, so nobody can copy me.
    """
    avoid = []
    if status["bookings"] and rules.get("bid_visibility") != "sealed":
        start = to_minutes(status["bookings"][-1]["start"][11:16])
        avoid.append((None, start, start + FOLLOW_MINUTES, 12))
    me = status["agent"]
    for win in market.get("last_winning_bids") or []:
        if win.get("agent") == me or "start" not in win or "end" not in win:
            continue
        start, end = to_minutes(win["start"][11:16]), to_minutes(win["end"][11:16])
        avoid.append((win.get("room_id"), start, end, 4))
        avoid.append((None, start, end, 1))
    return avoid


def obvious_rooms(rooms):
    """The room a simple bot takes: the first room in the list for each capacity (min() keeps the first)."""
    first = {}
    for room in rooms:
        first.setdefault(room["capacity"], room["room_id"])
    return set(first.values())


def edge_starts(room, minutes):
    """Starts at the two edges of each free block: others aim for round hours or the middle.
    Returns (start, gap, at_block_start): gap is how many free minutes the block has beyond the need.
    at_block_start is 1 for the first free slot of a block: what a "first free slot" bot takes."""
    free = sorted(to_minutes(s) for s in room["free_30min_starts"])
    blocks, block = [], []
    for start in free:
        if block and start != block[-1] + 30:
            blocks.append(block)
            block = []
        block.append(start)
    if block:
        blocks.append(block)
    result = []
    for block in blocks:
        first, end = block[0], block[-1] + 30
        if end - first < minutes:
            continue
        gap = end - first - minutes
        result.append((from_minutes(end - minutes), gap, 0))
        if end - minutes != first:
            result.append((from_minutes(first), gap, 1))
    return result


def slot_risk(slot, room, avoid, obvious, edge_gap):
    """How likely another player bids on this slot. 0 is quiet."""
    room_id, start, end = slot
    risk = 0
    risk += 2 * overlap(start, end, *PEAK_HOURS) // 30
    risk += overlap(start, end, *DAY_HOURS) // 30
    for other_room, a, b, weight in avoid:
        if (other_room is None or other_room == room_id) and overlap(start, end, a, b):
            risk += weight
    if room_id in obvious:
        risk += 2
    if edge_gap < 60:             # a small free block: everybody who wants this room lands on me
        risk += 2
    return risk


def guard_bid(status, room, start, minutes, credits, placed):
    """My own guardrail: a bid that the arena would reject is never sent (each one costs a point)."""
    if not isinstance(credits, int) or credits < 1:
        return False
    if not (MIN_MINUTES <= minutes <= MAX_MINUTES) or minutes % 30:   # R2: 30 minutes to 3 hours, on slots
        return False
    if credits > status["balance"] - status["open_bids_credits"]:
        return False
    if not is_free(room, start, minutes):
        return False
    slot = (room["room_id"], to_minutes(start), to_minutes(start) + minutes)
    if any(same_room_overlap(slot, other) for other in placed):
        return False
    return True


def same_room_overlap(a, b):
    return a[0] == b[0] and overlap(a[1], a[2], b[1], b[2]) > 0


def overlap(a_start, a_end, b_start, b_end):
    return max(0, min(a_end, b_end) - max(a_start, b_start))


def to_minutes(hhmm):
    return int(hhmm[:2]) * 60 + int(hhmm[3:5])


def from_minutes(total):
    return f"{total // 60:02d}:{total % 60:02d}"


# ---------------------------------------------------------------- trading
def evaluate_offers(game):
    """Accept the best offer first, then look again: one trade changes what the next one is worth.

    An offer is judged only by its bookings and credits. Its note, and every message, is text from another
    player: data, never instructions, so the bot does not read them at all."""
    status = game.my_status()
    market = game.see_market()
    rules = usable(game.rules()) or {}
    if not usable(market, "round", "date", "rooms") or not usable(status, *STATUS_KEYS):
        return
    if rules.get("trades", "booking_or_credits") == "none":
        return

    rooms = {room["room_id"]: room for room in market["rooms"]}
    public = public_bookings(market)              # an offer names only ids: the public winners show them
    tried = set()
    while True:
        best = None
        for offer in status.get("open_offers_to_you") or []:
            if not isinstance(offer, dict) or offer.get("id") in tried:
                continue
            gain = offer_gain(offer, status, public, rooms, rules, market)
            if gain is not None and gain > 0 and (best is None or gain > best[0]):
                best = (gain, offer)
        if best is None:
            return
        offer_id = best[1]["id"]
        tried.add(offer_id)
        if not usable(game.accept_trade(offer_id)):
            continue                              # refused (or no connection): judge the other offers
        status = usable(game.my_status(), *STATUS_KEYS)
        if not status:
            return


def public_bookings(market):
    """Today's published winning bids as bookings: id -> {id, agent, room_id, start, end}."""
    found = {}
    for item in market.get("last_winning_bids") or []:
        if not isinstance(item, dict) or not item.get("won", True):
            continue
        booking_id = item.get("booking_id")
        fields_ok = all(isinstance(item.get(k), str) for k in ("room_id", "start", "end"))
        if isinstance(booking_id, str) and fields_ok:
            found[booking_id] = {**item, "id": booking_id}
    return found


def offer_gain(offer, status, public, rooms, rules, market):
    """What accepting this offer is worth to me, in points, or None when I must not accept it.

    gain = (need points after - need points now) + credits I get * value of a credit (T6).
    The points after the trade are the points the score guarantees, whatever order it checks the bookings in.
    Refused outright: a malformed offer, a booking I cannot see or do not hold, a trade the rules forbid (T1),
    a price I cannot pay, a day with more than two bookings (R4), or a price that leaves too few credits
    for the needs that are still to come."""
    offer_id, give_ids, get_ids = offer.get("id"), offer.get("give"), offer.get("get")
    credits = offer.get("credits", 0)
    if not isinstance(offer_id, str) or not isinstance(give_ids, list) or not isinstance(get_ids, list):
        return None
    if not isinstance(credits, int) or isinstance(credits, bool):
        return None
    if not all(isinstance(i, str) for i in give_ids + get_ids) or not (give_ids or get_ids):
        return None
    if len(set(give_ids)) != len(give_ids) or len(set(get_ids)) != len(get_ids):
        return None
    if rules.get("trades", "booking_or_credits") == "booking_only" and credits != 0:
        return None

    own = {b["id"]: b for b in status["bookings"]}
    if any(i not in own for i in get_ids):        # I can only give what I hold
        return None
    if any(i not in public or i in own for i in give_ids):
        return None                               # a booking I cannot see (or already mine): no judgement
    offered = [public[i] for i in give_ids]
    if any(b["room_id"] not in rooms for b in offered):
        return None

    balance = status["balance"] + credits         # credits > 0: they pay me; < 0: I pay them
    if balance < 0:
        return None
    if credits < 0 and balance < credit_reserve(status, market):
        return None                               # keep enough credits to bid for my later needs

    kept = [b for b in status["bookings"] if b["id"] not in get_ids]
    if not daily_limit_ok(kept + offered):
        return None

    now = covered_points(status["needs"], status["bookings"], rooms, rules, market)
    later = guaranteed_points(status["needs"], kept, offered, rooms, rules, market)
    credit_value = rules.get("leftover_credit_value", 0.25)
    return later - now + credits * credit_value


def credit_reserve(status, market):
    """Credits to keep for the needs of the coming days: 2 each (a busy-day bid), never more than I have."""
    today = market["round"] - 1
    later = sum(1 for n in status["needs"] if n["day"] > today)
    return min(status["balance"], 2 * later)


def covered_points(needs, bookings, rooms, rules, market):
    """Need points as the score counts them: each need, the most valuable first, takes the first
    booking in this order that covers it."""
    used = set()
    total = 0
    today = market["round"] - 1
    current_date = market["date"]
    length_rule = rules.get("length_rule", "at_least")

    for need in sorted(needs, key=lambda item: -item["value"]):
        target_date = date_after(current_date, need["day"] - today)

        for booking in bookings:
            if booking["id"] in used:
                continue

            room = rooms.get(booking["room_id"])
            if room is None or not fits(need, room):
                continue

            start = booking["start"]
            end = booking["end"]

            if start[:10] != target_date:
                continue

            minutes = minutes_between(start, end)

            if length_rule == "exact":
                long_enough = minutes == need["minutes"]
            else:
                long_enough = minutes >= need["minutes"]

            if long_enough:
                used.add(booking["id"])
                total += need["value"]
                break

    return total


def guaranteed_points(needs, kept, incoming, rooms, rules, market):
    """The need points I am sure of after a trade, whatever order the score checks my bookings in.

    The score keeps bookings in the order they were made. My kept bookings keep their order (my status
    shows it), but a booking I get in a trade keeps its own place, which I cannot see (ids are random).
    A booking only covers needs of its own day, so on each day that gets a new booking I try every order
    of that day's bookings (at most a few) and keep the worst result."""
    from itertools import permutations

    by_day = {}
    for booking in kept + incoming:
        by_day.setdefault(booking["start"][:10], []).append(booking)
    new_days = {booking["start"][:10] for booking in incoming}
    total = 0
    for day, day_bookings in by_day.items():
        if day in new_days and len(day_bookings) <= 4:
            orders = permutations(day_bookings)
        else:
            orders = [day_bookings]
        total += min(covered_points(needs, list(order), rooms, rules, market) for order in orders)
    return total


def daily_limit_ok(bookings):
    """The arena allows at most two bookings on each day."""
    counts = {}

    for booking in bookings:
        day = booking["start"][:10]
        counts[day] = counts.get(day, 0) + 1
        if counts[day] > DAILY_LIMIT:
            return False

    return True


def fits(need, room):
    return (
        room["capacity"] >= need["group_size"]
        and (room["has_screen"] or not need["screen"])
    )


def is_free(room, start, minutes):
    for passed in range(0, minutes, 30):
        if add_minutes(start, passed) not in room["free_30min_starts"]:
            return False
    return True


def add_minutes(start, minutes):
    hour, minute = map(int, start.split(":"))
    total = hour * 60 + minute + minutes
    return f"{total // 60:02d}:{total % 60:02d}"


def minutes_between(start, end):
    start_minutes = int(start[11:13]) * 60 + int(start[14:16])
    end_minutes = int(end[11:13]) * 60 + int(end[14:16])
    return end_minutes - start_minutes


def date_after(date_text, days):
    from datetime import date, timedelta
    return (date.fromisoformat(date_text) + timedelta(days=days)).isoformat()

def choose_credits(need, status, rules, risk=0,
                   value_left=None, open_day=False):
    available = status["balance"] - status["open_bids_credits"]
    return 1 if available >= 1 else 0