
"""My arena bot. Step 2: bidding and rule-aware trading."""


def play(game, phase):
    if phase == "bids":
        bid_for_today(game)
    elif phase == "trading":
        evaluate_offers(game)


def bid_for_today(game):
    market = game.see_market()
    status = game.my_status()
    today = market["round"] - 1
    rules = game.rules()

    for need in status["needs"]:
        if need["day"] != today:
            continue

        status = game.my_status()
        room = choose_room(need, market["rooms"])
        if room is None:
            continue

        previous_starts = set()

        if status["bookings"]:
          previous_starts.add(status["bookings"][-1]["start"][11:16])

        start = choose_start(need, room, previous_starts)
        if start is None:
            continue

        credits = choose_credits(need, status, rules)
        if credits < 1:
            continue

        end = add_minutes(start, need["minutes"])
        game.place_bid(room["room_id"], start, end, credits)


def evaluate_offers(game):
    status = game.my_status()
    market = game.see_market()
    rules = game.rules()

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

        # Never accept an offer that gives us no booking.
        if not give_ids:
            continue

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
                status = game.my_status()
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


def choose_room(need, rooms):
    """Choose the smallest suitable room with an available time."""
    suitable = [
        room for room in rooms
        if fits(need, room)
        and any(
            is_free(room, start, need["minutes"])
            for start in room["free_30min_starts"]
        )
    ]

    if not suitable:
        return None

    return min(
        suitable,
        key=lambda room: (room["capacity"], room["room_id"])
    )


def choose_start(need, room, previous_starts=None):
    """Avoid time slots occupied by followers."""
    if previous_starts is None:
        previous_starts = set()

    available = []

    for start in room["free_30min_starts"]:
        if not is_free(room, start, need["minutes"]):
            continue

        start_minutes = int(start[:2]) * 60 + int(start[3:5])
        end_minutes = start_minutes + need["minutes"]

        overlaps = False

        for previous in previous_starts:
            previous_minutes = int(previous[:2]) * 60 + int(previous[3:5])
            follower_end = previous_minutes + 180

            if start_minutes < follower_end and end_minutes > previous_minutes:
                overlaps = True
                break

        if not overlaps:
            available.append(start)

    if not available:
        return None

    available.sort()
    return available[0]

def choose_credits(need, status, rules=None):
    """Adjust bids according to the value of leftover credits."""
    available = status["balance"] - status["open_bids_credits"]

    if available < 1:
        return 0

    credit_value = (rules or {}).get("leftover_credit_value", 0.25)

    if credit_value >= 1:
        desired = 1
    elif credit_value >= 0.5:
        desired = max(1, int(need["value"] * 0.25))
    else:
        desired = max(1, int(need["value"] * 0.5))

    return min(desired, available)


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
