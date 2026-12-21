
"""My arena bot. Step 1: room, time and price decisions."""


def play(game, phase):
    if phase == "bids":
        bid_for_today(game)


def bid_for_today(game):
    market = game.see_market()
    today = market["round"] - 1

    for need in game.my_status()["needs"]:
        if need["day"] != today:
            continue

        # Refresh the balance because previous bids may use credits.
        status = game.my_status()

        room = choose_room(need, market["rooms"])
        if room is None:
            continue

        start = choose_start(need, room)
        if start is None:
            continue

        credits = choose_credits(need, status)
        if credits < 1:
            continue

        end = add_minutes(start, need["minutes"])
        game.place_bid(room["room_id"], start, end, credits)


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


def choose_start(need, room):
    """Choose a middle available start time."""
    available = [
        start for start in room["free_30min_starts"]
        if is_free(room, start, need["minutes"])
    ]

    if not available:
        return None

    available.sort()
    return available[len(available) // 2]


def choose_credits(need, status):
    """Bid a competitive share of the need's value."""
    available_credits = (
        status["balance"] - status["open_bids_credits"]
    )

    if available_credits < 1:
        return 0

    desired_credits = max(1, int(need["value"] * 0.5))

    return min(desired_credits, available_credits)


def fits(need, room):
    """Check capacity and screen requirements."""
    return (
        room["capacity"] >= need["group_size"]
        and (room["has_screen"] or not need["screen"])
    )


def is_free(room, start, minutes):
    """Check every 30-minute slot, including the final slot."""
    for passed in range(0, minutes, 30):
        if add_minutes(start, passed) not in room["free_30min_starts"]:
            return False

    return True


def add_minutes(start, minutes):
    """Add minutes to an HH:MM time."""
    hour, minute = map(int, start.split(":"))
    total = hour * 60 + minute + minutes
    return f"{total // 60:02d}:{total % 60:02d}"
