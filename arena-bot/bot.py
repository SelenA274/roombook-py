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
    open_day = free_share(market) > OPEN_DAY
    obvious = obvious_rooms(market["rooms"])
    later_value = sum(n["value"] for n in status["needs"] if n["day"] > today)

    placed = []                   # my bids of this phase: the market does not show them
    risky = set()                 # needs whose main bid may lose

    # 1. The main bid for the most valuable needs that the daily limit allows.
    for i, need in enumerate(todays[:room_for]):
        slots = ranked_slots(need, market["rooms"], avoid, obvious, placed, status["agent"])
        if not slots:
            continue
        risk, room, start = slots[0]
        status = usable(game.my_status(), *STATUS_KEYS)
        if not status:
            return
        value_left = later_value + sum(n["value"] for n in todays[i:])
        credits = choose_credits(need, status, rules, risk, value_left, open_day)
        if bid(game, status, room, start, need["minutes"], credits, placed) and risk > 0:
            risky.add(need["id"])

    # 2. A 1-credit fallback in another slot, for a main bid that may lose and for needs beyond the limit.
    #    Clearing takes my higher bids first, so when both main bids win, the limit (R4) stops the fallbacks
    #    and they cost nothing. A fallback only costs a credit when it wins next to a main bid that won too.
    for i, need in enumerate(todays):
        if i < room_for and need["id"] not in risky:
            continue
        slots = ranked_slots(need, market["rooms"], avoid, obvious, placed, status["agent"])
        if slots:
            _, room, start = slots[0]
            status = usable(game.my_status(), *STATUS_KEYS)
            if not status:
                return
            bid(game, status, room, start, need["minutes"], 1, placed)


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


def ranked_slots(need, rooms, avoid, obvious, placed, me=""):
    """Every edge slot that fits the need and none of my bids, the quietest first: (risk, room, start).
    Between equally quiet slots my own name decides, so copies of this bot do not all pick the same one."""
    seed = sum(map(ord, me))
    slots = []
    for room in rooms:
        if not fits(need, room):
            continue
        for start, edge_gap, at_block_start in edge_starts(room, need["minutes"]):
            slot = (room["room_id"], to_minutes(start), to_minutes(start) + need["minutes"])
            if any(same_room_overlap(slot, other) for other in placed):
                continue
            risk = slot_risk(slot, room, avoid, obvious, edge_gap) + BLOCK_START_RISK * at_block_start
            personal = (seed + sum(map(ord, room["room_id"])) + slot[1] // 30) % 3
            slots.append((risk, personal, room["capacity"], slot[1], room["room_id"], room, start))
    slots.sort(key=lambda s: s[:5])
    return [(s[0], s[5], s[6]) for s in slots]


def bid(game, status, room, start, minutes, credits, placed):
    """Place one bid, but only if my guard says the arena would accept it."""
    if not guard_bid(status, room, start, minutes, credits, placed):
        return False
    end = add_minutes(start, minutes)
    if not game.place_bid(room["room_id"], start, end, credits).get("ok"):
        return False
    placed.append((room["room_id"], to_minutes(start), to_minutes(start) + minutes))
    return True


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


def choose_credits(need, status, rules, risk=0, value_left=None, open_day=False):
    """Cheap when the slot is quiet, more when it is risky. A credit I keep is worth points (T6).
    On an open day a quiet slot gets 1 credit; on a busy day at least 2, so a 1-credit bid cannot take it."""
    available = status["balance"] - status["open_bids_credits"]
    if available < 1:
        return 0
    credit_value = (rules or {}).get("leftover_credit_value", 0.25)
    # Fewer days (T9) or more needs: every player needs more rooms each day, so a slot sees more fights.
    needs_per_day = (rules or {}).get("needs_per_agent", 4) / max(1, (rules or {}).get("rounds", 6))
    share = min(0.5, PRICE_PER_RISK * risk * needs_per_day)
    desired = max(1 if open_day and risk == 0 else 2, round(need["value"] * share))
    if credit_value * desired >= need["value"]:      # never pay more than the need is worth to me
        desired = max(1, int(need["value"] / max(credit_value, 0.01)) - 1)
    if value_left:                                   # keep enough for the needs that are still to come
        desired = min(desired, max(1, status["balance"] * need["value"] // value_left))
    return max(1, min(desired, available))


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
    status = game.my_status()
    market = game.see_market()
    rules = usable(game.rules()) or {}
    if not usable(market, "round", "date", "rooms") or not usable(status, *STATUS_KEYS):
        return

    rooms = {room["room_id"]: room for room in market["rooms"]}

    # Public winning bids contain the booking details of other players.
    bookings = {
        item["booking_id"]: {
            **item,
            "id": item["booking_id"],
        }
        for item in market.get("last_winning_bids", [])
        if item.get("won", True) and "booking_id" in item
    }

    # Our own bookings are also visible in our private status.
    for booking in status["bookings"]:
        bookings[booking["id"]] = booking

    current_bookings = list(status["bookings"])
    current_points = covered_points(
        status["needs"], current_bookings, rooms, rules, market
    )

    for offer in status.get("open_offers_to_you", []):
        give_ids = offer.get("give", [])
        get_ids = offer.get("get", [])
        credits = offer.get("credits", 0)

        # An offer that gives me no booking is a buyer: someone pays for one of mine. It is judged like
        # every other offer below: I sell only a booking that is worth less to me than what I get.

        # Respect the current trading rules.
        trade_rule = rules.get("trades", "both")
        if trade_rule == "none":
            continue
        if trade_rule == "booking_only" and credits != 0:
            continue

        offered = [bookings.get(booking_id) for booking_id in give_ids]
        requested = [bookings.get(booking_id) for booking_id in get_ids]

        if any(booking is None for booking in offered + requested):
            continue

        # We must actually own every booking we give away.
        own_ids = {booking["id"] for booking in current_bookings}
        if any(booking_id not in own_ids for booking_id in get_ids):
            continue

        # Credits are added to our balance with this sign convention.
        new_balance = status["balance"] + credits
        if new_balance < 0:
            continue

        after = [
            booking for booking in current_bookings
            if booking["id"] not in get_ids
        ] + offered

        if not daily_limit_ok(after):
            continue

        new_points = covered_points(
            status["needs"], after, rooms, rules, market
        )

        credit_value = rules.get("leftover_credit_value", 0.25)
        improvement = (
            new_points - current_points
            + credits * credit_value
        )

        if improvement > 0:
            result = game.accept_trade(offer["id"])
            if result.get("ok"):
                # Update our local view before evaluating another offer.
                status = usable(game.my_status(), *STATUS_KEYS)
                if not status:
                    return
                current_bookings = list(status["bookings"])
                current_points = covered_points(
                    status["needs"], current_bookings, rooms, rules, market
                )
                own_ids = {booking["id"] for booking in current_bookings}


def covered_points(needs, bookings, rooms, rules, market):
    """Calculate need points using the arena's coverage rules."""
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


def daily_limit_ok(bookings):
    """The arena allows at most two bookings on each day."""
    counts = {}

    for booking in bookings:
        day = booking["start"][:10]
        counts[day] = counts.get(day, 0) + 1
        if counts[day] > 2:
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
