"""My arena bot: quiet slots, cheap bids, a guard on every bid, careful trades, aggressive live play."""

import math
import threading
import time

DAILY_LIMIT = 2                   # roombook R4: at most two bookings per day
MIN_MINUTES, MAX_MINUTES = 30, 180  # roombook R2: the length of one booking
FOLLOW_MINUTES = 180              # a player who copies my last start can book up to 3 hours from it
PEAK_HOURS = (9 * 60, 13 * 60)    # the hours that simple bots try first (09:00, 10:00, 11:00, 12:00)
DAY_HOURS = (13 * 60, 18 * 60)    # afternoon players, and the middle of a free window
PRICE_PER_RISK = 0.04             # share of a need's value per point of risk, for one need per day
FALLBACKS = 3                     # spare 1-credit bids when the main bid may lose: a losing bid is free
RESALE_RISK = 10                  # a trader buys the longest windows of the big rooms to sell them: stay away
BLOCK_START_RISK = 3              # the broker and "first free slot" bots start where a block starts
STATUS_KEYS = ("agent", "balance", "open_bids_credits", "needs", "bookings")
OPEN_DAY = 0.5                    # more than half of all room time is still free: nobody has to fight
HIGH_VALUE = 1.25                 # a need worth 25% more than my average need is worth fighting for
HIGH_VALUE_PUSH = 2.0             # ... so to beat a known price there, I may pay twice as much of its value
OUTBID_SHARE = 0.25               # to beat a known price, pay at most 1/4 of the need's value (in points)
PACE_HEADROOM = 1.0               # a need may take this many times its fair share of the balance
TAIL_RISK = 0                     # extra risk for a slot with the room's last free half hour
TAIL_CREDITS = 2                  # ... where blockers bid 1 credit (rival.py): so I pay at least 2 there
PRICE_CAP_MARGIN = 1              # pay at most 1 more than the best price another player won with yesterday
STEAL_RISK = 0                    # extra risk for a slot that the scoring may give to another need

SEEN_BOOKINGS = {}                # booking id -> booking: what the market showed on the days of this match

# Live matches only
ARENA_BOTS = ("naive", "greedy", "injector")   # the arena's own bots: they never call guard()
RETRY_WAITS = (0.2, 0.3, 0.5, 1.0, 1.0)        # seconds to wait before each new try, for one whole turn
CALL_SECONDS = 3                  # one call that takes longer counts as lost (the client itself waits 20)
RETRY_SECONDS = 6                 # after this time in a turn, a lost call is not tried again
TURN_SECONDS = 11                 # after this time I start no new call: a phase for bots can be 15 seconds
ALLY_CHOICE = "betray"            # +12 when my ally stays. "stay" gives +8, or -6 when my ally betrays me
OFFER_CLUE = 3                    # a vote counts each different room that a player offered me as 3 trades
BIG_CLASS = 12                    # from this many players on (with the arena's bots), rooms are scarce
BIG_CLASS_SPREAD = 5              # there my name adds 0-4 risk to a slot: similar bots choose other slots
BIG_CLASS_FALLBACKS = 5           # there I add more spare 1-credit bids: a losing bid is free
COLLECTOR = 2                     # who wins 2 rooms more than a player needs, collects them to give them away
MIN_GAIN = 3                      # a trade must give me 3 points: a small "gift" can be a trap
EARLY_THEFT = (4, 20)             # from day 4 I steal a room that gives more than 20 points
QUIET_VOTES = {False: 0.25, True: 0.4}         # as saboteur I trade only when so many "skip" (big class?)
DAYS_CLUE = 1                     # a vote counts each day on which a player won a room as 1 trade
SELL_PRICE = 30                   # first price of a spare room: 30 credits are 7.5 points for me
SELL_DROP = 0.6                   # ... a room that nobody bought costs 40% less on the next day
SELL_LEAST = 5                    # ... but never less than this
SPARE_BIDS = 2                    # on a day without needs: 1-credit bids for rooms that I sell later
COLLECT_FROM = 3                  # as saboteur I collect rooms from this day on: collectors look suspicious
ALLY_ASKS = 1                     # ask one classmate for an alliance: one who has an ally costs a point
KNOWN_POINTS = (                  # the points that the written rules explain
    "dilemma", "detective", "class", "alliance", "betrayal", "betrayed", "theft", "cheat", "copy", "badge",
    "trade", "misdirect", "hidden", "caught")
BUSY_RIVALS = 4                   # on a busy day I add 1 credit to a risky bid for each other winner above 4
BUSY_MOST = 3                     # ... but never more than this many credits more
SPARE_MOST = 3                    # on such a day a spare bid for a valuable need may cost this many credits
MATCH = {}                        # what I learned in this match: theft, worth, discount, offers, tricky ...


def play(game, phase):
    game = Patient(game, phase)
    if phase == "bids":
        note_the_day(game)
        learn_from_status(game)
        bid_for_today(game)
        bid_for_spare_rooms(game)

    elif phase == "trading":
        safe = keep_guard(game)       # first: now nobody can steal from me or spy on me
        note_the_day(game)
        learn_from_status(game)
        answer_daily_dilemma(game, usable(game.my_status()) or {})
        evaluate_offers(game)
        sell_spare_rooms(game)        # early, so that the others can still see it in their turn
        buy_useful_booking(game)
        live_moves(game)
        if not safe:                  # the connection may be better now
            keep_guard(game)


# ---------------------------------------------------------------- the connection
class Patient:
    """The same game, with a time limit, and with new tries when the connection fails.

    Only a call that is safe to repeat is tried again. A bid, a trade or a theft is not: maybe the first call
    arrived, and only the answer got lost.
    My turn also ends when the arena is already in another phase: every further call would be illegal."""

    REPEAT = ("see_market", "my_status", "rules", "guard", "answer_dilemma")
    TOO_LATE = ("NOT_BIDDING_PHASE", "NOT_TRADING_PHASE", "NOT_MEETING_PHASE", "MATCH_OVER")

    def __init__(self, game, phase):
        self.game, self.phase = game, phase
        self.start = time.monotonic()
        self.waits = list(RETRY_WAITS)            # shared by the whole turn
        self.over = False

    def __getattr__(self, name):
        call = getattr(self.game, name)

        def patient(*args, **kwargs):
            if self.over or self.seconds() > TURN_SECONDS:
                return {"ok": False, "error": "TURN_OVER"}
            reply = in_time(call, args, kwargs)
            while name in self.REPEAT and lost(reply) and self.waits and self.seconds() < RETRY_SECONDS:
                time.sleep(self.waits.pop(0))
                reply = in_time(call, args, kwargs)
            if lost(reply):
                self.over = self.seconds() >= RETRY_SECONDS        # the server does not answer: stop here
            elif reply.get("error") in self.TOO_LATE or reply.get("phase", self.phase) != self.phase:
                self.over = True
            return reply
        return patient

    def seconds(self):
        return time.monotonic() - self.start


def in_time(call, args, kwargs):
    """The reply of one call, or NO_CONNECTION when it takes more than CALL_SECONDS.

    The call runs in a second thread, so I can stop waiting for it."""
    box = []

    def run():
        try:
            box.append(call(*args, **kwargs))
        except Exception as error:                # give the error to my turn, not to the second thread
            box.append(error)
    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    thread.join(CALL_SECONDS)
    if not box:
        return {"ok": False, "error": "NO_CONNECTION", "detail": "too slow"}
    if isinstance(box[0], Exception):
        raise box[0]
    return box[0]


def lost(reply):
    """No real answer came back: no connection, or a server that is busy (429) or down (5xx)."""
    if not isinstance(reply, dict):
        return True
    http = reply.get("http") or 0
    return reply.get("error") == "NO_CONNECTION" or http >= 500 or http == 429


def keep_guard(game):
    """Call guard() until the arena confirms it. True when I am safe, or when this match has no theft.

    In a match without theft guard() is an illegal action, so first I make sure: from my status, from the
    rules, or from what I saw earlier in the match."""
    if usable(game.my_status(), "guarded") or (usable(game.rules()) or {}).get("theft"):
        MATCH["theft"] = True
    if not MATCH.get("theft"):
        return True
    return any(usable(game.guard(), "guarded") for _ in range(3))


def note_the_day(game):
    """Remember what today's event changes: needs that are worth double, or bids that cost half."""
    market = usable(game.see_market(), "round", "phase") or {}
    if market.get("round") == 1 and market["phase"] == "bids":
        MATCH.clear()                             # a new match
    effects = (market.get("event_of_the_day") or {}).get("effects") or {}
    if effects.get("need_multiplier"):
        MATCH.setdefault("worth", {})[market["round"] - 1] = effects["need_multiplier"]
    MATCH["discount"] = effects.get("discount", 0)
    MATCH["day"] = market.get("round", 1)
    if market.get("phase") == "trading":          # the public list of today's winning bids
        for win in market.get("last_winning_bids") or []:
            MATCH.setdefault("wins", {}).setdefault(win.get("agent"), []).append(market["round"])
    MATCH["big"] = len(market.get("reputation") or ()) >= BIG_CLASS


def worth(need):
    """The points a need gives: its value, or more on a day with an exam surge."""
    return need["value"] * MATCH.get("worth", {}).get(need["day"], 1)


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

    avoid = times_to_avoid(market, status, rules) + resale_windows(market["rooms"])
    prices = rival_prices(market, status["agent"])
    # The highest price another player won with yesterday. Players change their prices, so only the
    # latest round counts. With sealed bids (or on day 1) there is nothing to see: no cap.
    price_cap = max((c for *_, c in prices), default=0)
    # In a big class many bots bid 1 credit on an open day, so there 1 credit is not enough.
    open_day = free_share(market) > OPEN_DAY and not MATCH.get("big")
    obvious = obvious_rooms(market["rooms"])
    later_value = sum(n["value"] for n in status["needs"] if n["day"] > today)
    mean_value = sum(n["value"] for n in status["needs"]) / max(1, len(status["needs"]))
    length_rule = rules.get("length_rule", "at_least")

    placed = []                   # my bids of this phase: the market does not show them
    targets = []                  # (need, room, minutes) of my bids today: which need each booking is for
    risky = set()                 # needs whose main bid may lose
    extra = busy_extra(market, status["agent"])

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
        priced = dict(need, contest=contest, high=worth(need) >= HIGH_VALUE * mean_value, value=worth(need))
        credits = choose_credits(priced, status, rules, risk, value_left, open_day)
        if open_day and not contest:
            credits = min(credits, 1)
        if price_cap and contest < price_cap:
            credits = min(credits, max(TAIL_CREDITS, price_cap + PRICE_CAP_MARGIN))
        if is_tail(room, start, need["minutes"]):
            credits = max(credits, TAIL_CREDITS)
        if risk > 0:
            credits += extra
        credits = within_limits(credits, priced, status, rules)      # last: the lines above can add credits
        if credits > 1 and MATCH.get("discount"):          # a flash sale: I pay only a part of my bid
            credits = round(credits / (1 - MATCH["discount"]))
        plan.append([need, risk, room, start, credits])
        planned.append((room["room_id"], to_minutes(start), to_minutes(start) + need["minutes"]))
    keep_score_order(plan, length_rule, rules.get("leftover_credit_value", 0.25))

    # ... then place them, the most valuable need first.
    for need, risk, room, start, credits in plan:
        status = usable(game.my_status(), *STATUS_KEYS)
        if not status:
            return
        credits = min(credits, status["balance"] - status["open_bids_credits"])
        if bid(game, status, room, start, need["minutes"], credits, placed):
            targets.append((need, room, need["minutes"]))
            if risk > 0:
                risky.add(need["id"])

    # 2. Cheap fallbacks (see spare_credits) in other slots, for a main bid that may lose and for needs
    #    beyond the limit.
    #    Clearing takes my higher bids first, so when both main bids win, the limit (R4) stops the fallbacks
    #    and they cost nothing. A fallback only costs a credit when it wins next to a main bid that won too.
    #    Every need gets its first fallback before any need gets its second one.
    big = MATCH.get("big")
    for i, need in list(enumerate(todays)) * (BIG_CLASS_FALLBACKS if big else FALLBACKS):
        if i < room_for and need["id"] not in risky:
            continue
        slots = []
        if big and len(todays) > 1 and length_rule == "at_least":
            shared = fits_all(need, todays)       # one room that can cover whichever need lost its bid
            slots = ranked_slots(shared, market["rooms"], avoid, obvious, placed, status["agent"],
                                 targets, length_rule)
            need = shared if slots else need
        slots = slots or ranked_slots(need, market["rooms"], avoid, obvious, placed, status["agent"],
                                      targets, length_rule)
        if slots:
            _, room, start = slots[0]
            status = usable(game.my_status(), *STATUS_KEYS)
            if not status:
                return
            pay = spare_credits(need, status, extra, mean_value)
            if bid(game, status, room, start, need["minutes"], pay, placed):
                targets.append((need, room, need["minutes"]))


def within_limits(credits, need, status, rules):
    """The two hard limits for the final price: it costs less than the need is worth to me, and it leaves
    at least 1 credit for each later need. A bid of 1 credit is always allowed."""
    credit_value = max(rules.get("leftover_credit_value", 0.25), 0.01)
    most = math.ceil(need["value"] / credit_value) - 1        # the most whole credits below the value
    later = sum(1 for n in status["needs"] if n["day"] > need["day"])
    available = status["balance"] - status["open_bids_credits"]
    return min(credits, max(1, min(most, available - later)))


def busy_extra(market, me):
    """Credits to add to a bid that may lose, when rooms are scarce and many others win them.

    It uses only what every match shows: today's free rooms, and who won rooms on the days before.
    With sealed bids nobody is seen, so the answer is 0."""
    if free_share(market) > OPEN_DAY:
        return 0
    rivals = set(MATCH.get("wins") or {}) - {me}
    return min(BUSY_MOST, max(0, len(rivals) - BUSY_RIVALS))


def spare_credits(need, status, extra, mean_value):
    """A spare bid costs 1 credit. When many others fight for few rooms, it costs a little more, but only for
    a need that is worth at least my average need, and only when 2 credits stay for each later need."""
    if need["value"] < mean_value:
        return 1
    later = sum(1 for n in status["needs"] if n["day"] > need["day"])
    left = status["balance"] - status["open_bids_credits"] - 2 * later
    return max(1, min(1 + extra, SPARE_MOST, left))


def fits_all(need, needs):
    """The same need, but long and large enough for every need in the list."""
    return dict(need, minutes=max(n["minutes"] for n in needs), screen=any(n["screen"] for n in needs),
                group_size=max(n["group_size"] for n in needs))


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
            if MATCH.get("big"):
                mix = seed * 31 + sum(map(ord, room["room_id"])) * 17 + slot[1] // 30 * 7 + MATCH["day"] * 13
                risk += mix % BIG_CLASS_SPREAD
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


def resale_windows(rooms):
    """The two windows that a trader wants most, in the same form as times_to_avoid.

    Somebody who buys to sell takes the longest free window (3 hours at most, R2) in the biggest rooms with
    a screen, because most groups can use those. It works on day 1 and with sealed bids: only the free
    slots matter, not who won yesterday."""
    windows = []
    for room in rooms:
        free = sorted(to_minutes(t) for t in room["free_30min_starts"])
        lengths = {start: 0 for start in free}
        for start in free:
            while lengths[start] < MAX_MINUTES and start + lengths[start] in lengths:
                lengths[start] += 30
        longest = max(lengths.values(), default=0)
        if room["has_screen"] and longest >= 60:
            start = next(s for s in free if lengths[s] == longest)
            windows.append((longest * room["capacity"], room["room_id"], start, start + longest))
    windows.sort(reverse=True)
    return [(room_id, start, end, RESALE_RISK) for _, room_id, start, end in windows[:2]]


def obvious_rooms(rooms):
    """The room a simple bot takes: the first room in the list for each capacity (min() keeps the first)."""
    first = {}
    for room in rooms:
        first.setdefault(room["capacity"], room["room_id"])
    return set(first.values())


def edge_starts(room, minutes):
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

        if gap >= max(120, minutes):
            for start in range(first + 30, end - minutes, 30):
                result.append((from_minutes(start), gap, 0))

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
    On an open day a quiet slot gets 1 credit; on a busy day at least 2, so a 1-credit bid cannot take it.

    The need may carry two price facts from bid_for_today:
    - "contest": what another player paid yesterday for this room at these hours. In a risky slot I bid
      one more, as long as that costs at most half the need's value in credit points.
    - "high": the need is worth clearly more than my average need. In a risky slot I risk more for it.
    A quiet slot ignores both: nobody is expected there, so I do not overpay."""
    rules = rules or {}
    available = status["balance"] - status["open_bids_credits"]
    if available < 1:
        return 0
    credit_value = max(rules.get("leftover_credit_value", 0.25), 0.01)
    # Fewer days (T9) or more needs: every player needs more rooms each day, so a slot sees more fights.
    needs_per_day = rules.get("needs_per_agent", 4) / max(1, rules.get("rounds", 6))
    share = min(0.5, PRICE_PER_RISK * risk * needs_per_day)
    desired = max(1 if open_day and risk == 0 else 2, round(need["value"] * share))
    contest = need.get("contest") or 0
    if risk > 0 and isinstance(contest, int) and contest > 0:
        outbid = contest + 1                         # an equal bid may lose the tie (T4)
        limit = OUTBID_SHARE * need["value"] * (HIGH_VALUE_PUSH if need.get("high") else 1)
        if outbid * credit_value <= limit:
            desired = max(desired, outbid)
    if credit_value * desired >= need["value"]:      # never pay more than the need is worth to me
        desired = max(1, int(need["value"] / credit_value) - 1)
    if value_left:                                   # spread the balance over the needs still to come
        fair = status["balance"] * need["value"] / value_left
        later = sum(1 for n in status["needs"] if n["day"] > need["day"])
        reserve = min(later, available - 1)          # at least 1 credit for each later need
        desired = min(desired, max(1, int(fair * PACE_HEADROOM)), max(1, available - reserve))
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
    public = remember_bookings(market)            # an offer names only ids: the public winners show them
    learn_owners(status.get("open_offers_to_you") or [], public)
    tried = set()
    live = "reputation" in status
    tricky = MATCH.setdefault("tricky", set())    # players whose offer was not real: I ignore them
    while True:
        best = None
        for offer in status.get("open_offers_to_you") or []:
            if not isinstance(offer, dict) or offer.get("id") in tried:
                continue
            if live and (offer.get("from") in tricky or given_up(offer, public, market)):
                continue
            gain = offer_gain(offer, status, public, rooms, rules, market)
            if live and gain is not None and gain < MIN_GAIN:
                continue
            if gain is not None and gain > 0 and (best is None or gain > best[0]):
                best = (gain, offer)
        if best is None:
            return
        offer_id = best[1]["id"]
        tried.add(offer_id)
        reply = game.accept_trade(offer_id)
        if not usable(reply):                     # refused (or no connection): judge the other offers
            if isinstance(reply, dict) and reply.get("error") in ("OFFER_STALE", "NOT_ENOUGH_CREDITS"):
                tricky.add(best[1].get("from"))
            continue
        record_trade(best[1], status, public)     # before the new status: it still shows what I gave
        status = usable(game.my_status(), *STATUS_KEYS)
        if not status:
            return


def given_up(offer, public, market):
    """True when an offered room of today is free again: its owner cancelled it after making the offer.

    Accepting such an offer is an illegal action, so a player can use it as a trap."""
    free = {room["room_id"]: room["free_30min_starts"] for room in market["rooms"]}
    for booking_id in offer.get("give") or []:
        booking = public.get(booking_id) if isinstance(booking_id, str) else None
        if booking and booking["start"][:10] == market["date"]:
            if booking["start"][11:16] in free.get(booking["room_id"], ()):
                return True
    return False


def remember_bookings(market):
    """Today's published bookings, together with those of the earlier days of this match.

    The market shows only the last winners, but the score counts at the end of the week, so a booking of an
    earlier day can still cover a need. A new match starts again on Sunday: then no older day is left."""
    for booking_id, booking in list(SEEN_BOOKINGS.items()):
        if booking["start"][:10] >= market["date"]:
            del SEEN_BOOKINGS[booking_id]
    SEEN_BOOKINGS.update(public_bookings(market))
    return SEEN_BOOKINGS


def learn_owners(offers, public):
    """Correct the owners in `public` from the offers I got.

    The arena lets a player offer only a booking that they hold. So when someone offers me a booking that
    another player won, it was traded, and the winner has room for one more that day (R4). The offers are
    in the order they were made, so the newest one decides."""
    for offer in offers:
        if not isinstance(offer, dict) or not isinstance(offer.get("give"), list):
            continue
        for booking_id in offer["give"]:
            if isinstance(booking_id, str) and booking_id in public:
                public[booking_id] = {**public[booking_id], "agent": offer.get("from")}


def record_trade(offer, status, public):
    """Write the new owners into `public` after a trade that I accepted.

    The market shows who won each booking, not who holds it now. Without this, the next offer would be
    judged with the old owners, and a player who is already full would look free (R4)."""
    own = {b["id"]: b for b in status["bookings"]}
    for booking_id in offer["give"]:
        public[booking_id] = {**public[booking_id], "agent": status["agent"]}
    for booking_id in offer["get"]:
        public[booking_id] = {**own[booking_id], "agent": offer.get("from")}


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
        return None     
    
    other = offer.get("from")
    if any(public[i].get("agent") != other for i in give_ids):
        return None                               # an old offer: somebody else holds that booking now

    their_remaining = [
        b for booking_id, b in public.items()
        if b.get("agent") == other
        and booking_id not in give_ids
        and booking_id not in own
    ]

    their_after = their_remaining + [own[i] for i in get_ids]

    if not daily_limit_ok(their_after):
        return None# a booking I cannot see (or already mine): no judgement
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
                total += worth(need)
                break

    return total


def guaranteed_points(needs, kept, incoming, rooms, rules, market):
    """The need points I am sure of after a trade.

    The score checks my bookings in the order they were made. For today's bookings I can see that order:
    last_winning_bids lists them in the order the arena booked them, and a trade does not change it.
    When a booking is not in that list (sealed bids, or an older day), I do not know its place. Then I
    try every order of that day's bookings (at most a few) and keep the worst result."""
    from itertools import permutations

    place = {}                                    # booking id -> its place in the public list
    for i, win in enumerate(market.get("last_winning_bids") or []):
        if isinstance(win, dict) and isinstance(win.get("booking_id"), str):
            place[win["booking_id"]] = i

    by_day = {}
    for booking in kept + incoming:
        by_day.setdefault(booking["start"][:10], []).append(booking)
    new_days = {booking["start"][:10] for booking in incoming}
    total = 0
    for day, day_bookings in by_day.items():
        if day in new_days and all(b["id"] in place for b in day_bookings):
            orders = [sorted(day_bookings, key=lambda b: place[b["id"]])]
        elif day in new_days and len(day_bookings) <= 4:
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

# ---------------------------------------------------------------- meetings
def classmates(status):
    """The other students' players. The saboteur is always one of them, or me."""
    return sorted(p for p in status.get("reputation") or {} if p not in ARENA_BOTS and p != status["agent"])


def note_offers(status):
    """Note who offers me which rooms: the saboteur earns points when others accept its offers.

    I count different rooms, so ten offers of the same room are one clue."""
    for message in status.get("messages") or []:
        offer = message.get("offer") if isinstance(message, dict) else None
        if isinstance(offer, dict) and offer.get("give"):
            rooms = MATCH.setdefault("offers", {}).setdefault(offer.get("from"), set())
            rooms.update(map(str, offer["give"]))


def suspects(status):
    """The players that can be the saboteur, the most suspicious first.

    A player that a right vote of mine named comes first. A player that a wrong vote cleared is out (see
    learn_from_vote). Else the best clue: exactly one player collects rooms. It won a room on every day, and
    more than it can need. Else I look at the offers to me, the days with a won room, and the trades.

    Without clues the names decide, so copies of this bot do not all choose the same player."""
    cleared = {m.get("voted_out") for m in status.get("meetings_so_far") or []} | MATCH.get("cleared", set())
    offers, mine = MATCH.get("offers", {}), sum(map(ord, status["agent"]))

    def order(player):
        clue = OFFER_CLUE * len(offers.get(player, ())) + status["reputation"][player].get("trades", 0)
        clue += DAYS_CLUE * len(set(MATCH.get("wins", {}).get(player, ())))
        return -clue, (mine + sum(map(ord, player)) * 7) % 11, player
    names = sorted((p for p in classmates(status) if p not in cleared), key=order)

    wins, enough = MATCH.get("wins", {}), len(status.get("needs") or range(6)) + COLLECTOR
    collectors = [p for p in names if len(wins.get(p, ())) >= enough and len(set(wins[p])) >= MATCH["day"]]
    if len(collectors) == 1:
        names.sort(key=lambda p: p != collectors[0])
    names.sort(key=lambda p: p != MATCH.get("found"))
    return names


def vote(game):
    """Always vote: a right vote gives +10 points, and a wrong one costs me nothing.

    When I am the saboteur I pay for a double vote and vote "skip": a player is voted out only with more votes
    than "skip", and staying hidden is worth much more than the +5 for an innocent player voted out."""
    game = Patient(game, "meeting")
    status = usable(game.my_status(), "agent") or {}
    meeting = status.get("meeting")
    learn_from_vote({**status, "meeting": None})  # the result of the meeting before this one
    if not meeting or meeting.get("you_voted"):
        return
    note_offers(status)
    names = suspects(status)
    choice = names[0] if names else "skip"
    if status.get("role") == "saboteur":
        choice = "skip"
        game.buy_powerup("double_vote")
    before = detective_points(status)
    reply = game.vote(choice)
    if lost(reply):                               # did it arrive? Voting twice is an offence, so I look first
        status = usable(game.my_status()) or {}
        voted = (status.get("meeting") or {}).get("you_voted")
        if voted is False:
            reply = game.vote(choice)
        elif voted:
            reply = {"ok": True}
    if usable(reply) and choice != "skip" and before is not None:
        MATCH["voted"] = (choice, before)         # the next turn looks at what this vote gave me


def detective_points(status):
    """My points for right votes so far, or None when the arena does not show my points."""
    points = status.get("points_outside_needs")
    return points.get("detective", 0) if isinstance(points, dict) else None


def learn_from_status(game):
    """What my status tells me at the start of a turn: was my last vote right, did a hidden rule work?"""
    status = usable(game.my_status()) or {}
    learn_from_vote(status)
    note_house_rules(status)


def note_house_rules(status):
    """Print points that the written rules do not explain, so that I can look for the house rule behind them.

    It changes nothing in the game: a rule that I only suspect is not a reason to play differently."""
    points = status.get("points_outside_needs")
    if "reputation" not in status or not isinstance(points, dict):
        return                                    # not a live match
    seen = MATCH.setdefault("strange", {})
    for kind, value in points.items():
        if kind not in KNOWN_POINTS and seen.get(kind) != value:
            print(f"   HOUSE RULE? day {MATCH.get('day')}: {ascii(kind)[:40]} gave me {value} points")
            seen[kind] = value


def learn_from_vote(status):
    """Was my last vote right? My own status shows +10 at once, long before the saboteur is revealed.

    A right vote names the saboteur: from then on I vote for it in every meeting. A wrong vote clears that
    player for the rest of the match. Every new vote is checked again, so one bad reading is corrected."""
    if not MATCH.get("voted") or status.get("meeting"):
        return
    now = detective_points(status)
    if now is None:                               # no answer this time: look again in the next turn
        return
    player, before = MATCH.pop("voted")
    if now > before:
        MATCH["found"] = player
        MATCH.setdefault("cleared", set()).discard(player)
    else:
        MATCH.setdefault("cleared", set()).add(player)
        if MATCH.get("found") == player:
            del MATCH["found"]


def answer_daily_dilemma(game, status):
    dilemma = status.get("dilemma")

    if not isinstance(dilemma, dict):
        return

    if dilemma.get("my_answer") is not None:
        return

    options = dilemma.get("options", [])
    key = dilemma.get("id")
    signature = sum(ord(c) for c in status.get("agent", ""))

    choices = {
        "quiet_wing": "left" if signature % 2 == 0 else "right",
        "snack_fund": "share",
        "lights_out": "go",           # +4 when anybody else stays, and somebody usually does
        "big_table": "alone",
        "lucky_draw": "safe"
    }

    if key == "two_thirds" and "0-100" in options:
        choice = 12 + signature % 9
    else:
        choice = choices.get(key)

        if choice not in options:
            return

    game.answer_dilemma(choice)


def buy_useful_booking(game):
    status = usable(game.my_status(), *STATUS_KEYS)
    market = usable(game.see_market(), "round", "date", "rooms")
    rules = usable(game.rules()) or {}

    if not status or not market or "listings" not in market:
        return

    if status.get("my_buy_bids"):
        return

    rooms = {r["room_id"]: r for r in market["rooms"]}
    held = status["bookings"]
    before = covered_points(status["needs"], held, rooms, rules, market)

    credit_value = max(0.01, rules.get("leftover_credit_value", 0.25))
    budget = (
        status["balance"]
        - status["open_bids_credits"]
        - credit_reserve(status, market)
    )

    best = None

    for listing in market["listings"]:
        if listing["seller"] == status["agent"]:
            continue

        booking = {
            "id": listing["booking_id"],
            "room_id": listing["room"],
            "start": listing["start"],
            "end": listing["end"]
        }

        if not daily_limit_ok(held + [booking]):
            continue

        gain = guaranteed_points(
            status["needs"], held, [booking], rooms, rules, market
        ) - before

        if gain <= 0:
            continue

        cap = min(budget, int(0.5 * gain / credit_value))
        price = min(cap, listing["min_price"] + 2)

        if price < listing["min_price"]:
            continue

        net = gain - price * credit_value

        if best is None or net > best[0]:
            best = (net, listing["id"], price)

    if best:
        game.buy(best[1], best[2])


def sell_spare_rooms(game):
    """List every booking that covers nothing on the open market. My need points stay the same.

    The first price is high: a player who missed a need of 20 points should pay 30 credits (7.5 points). When
    nobody buys, the price falls every day. A saboteur keeps its spare rooms until the last day: an accepted
    offer gives it 10 points, much more than a sale."""
    status = usable(game.my_status(), *STATUS_KEYS)
    market = usable(game.see_market(), "round", "date", "rooms", "listings")
    if not status or not market:                  # no "listings": this match has no open market
        return
    last_day = market["round"] >= market.get("rounds", 6)
    if status.get("role") == "saboteur" and not status.get("caught") and not last_day:
        return
    rooms = {room["room_id"]: room for room in market["rooms"]}
    prices = MATCH.setdefault("prices", {})
    for booking in spare_bookings(status, rooms, usable(game.rules()) or {}, market):
        price = prices.get(booking["id"], SELL_PRICE)
        if usable(game.sell(booking["id"], price)):
            prices[booking["id"]] = max(SELL_LEAST, int(price * SELL_DROP))


# ---------------------------------------------------------------- aggressive live play
def live_moves(game):
    """The moves that exist only in a live match: alliance, saboteur deals, theft and a report."""
    status = usable(game.my_status(), *STATUS_KEYS, "reputation")
    market = usable(game.see_market(), "round", "date", "rooms")
    rules = usable(game.rules()) or {}
    if not status or not market:
        return
    remember_bookings(market)
    note_offers(status)
    rooms = {room["room_id"]: room for room in market["rooms"]}
    last_day = market["round"] >= market.get("rounds", 6)

    if "alliance" in status and "alliance_proposals_from_me" in status:
        make_alliance(game, status, last_day)
    if status.get("role") == "saboteur":
        if not status.get("caught"):
            saboteur_deals(game, status, market, rules, rooms)
    else:
        planned = market["round"] in (rules.get("meetings") or [])
        if last_day or (MATCH.get("found") and not planned):
            report_suspect(game, status)
    first_day, enough = EARLY_THEFT
    if status.get("steal_used") is False and (last_day or market["round"] >= first_day):
        steal_a_room(game, status, market, rules, rooms, 0 if last_day else enough)


def make_alliance(game, status, last_day):
    """Find an ally as early as possible, and betray it on the last day.

    Betraying is better in both cases: +12, not +8, when my ally stays, and 0, not -6, when it betrays."""
    allied = bool(status["alliance"])
    if not allied:
        allied = any(usable(game.accept_alliance(p)) for p in status.get("alliance_proposals_to_me") or [])
    if not allied and MATCH.get("day") == 1 and not status.get("alliance_proposals_from_me"):
        me, names = status["agent"], classmates(status)
        # Start after my own name in the alphabet: else everybody asks the same player.
        names = [p for p in names if p > me] + [p for p in names if p < me]
        for player in names[:ALLY_ASKS]:
            reply = game.propose_alliance(player)
            if isinstance(reply, dict) and reply.get("error") == "ALREADY_ALLIED":
                break                             # this costs a point, and soon everybody has an ally
    if allied and last_day:
        game.alliance_choice(ALLY_CHOICE)


def report_suspect(game, status):
    """Call one more meeting: at once when I know the saboteur (+10 for sure), else on the last day, with a
    week of clues.

    Only when I know that this match has a saboteur (there was a meeting) and that nobody caught it."""
    meetings = status.get("meetings_so_far") or []
    names = suspects(status)
    if MATCH.get("reported"):
        return
    if names and meetings and not any(m.get("was_saboteur") for m in meetings):
        MATCH["reported"] = True                  # once a match: a second report is an offence
        game.report(names[0], "many trade offers this week")


def steal_a_room(game, status, market, rules, rooms, least=0):
    """One theft in a match: a very useful room early, before other thieves, else the best on the last day.

    I steal only from the arena's own bots: they never guard, so I cannot be caught (-15). When I already hold
    two bookings on that day (R4), I first give up one that covers nothing."""
    mine = {b["id"] for b in status["bookings"]}
    before = covered_points(status["needs"], status["bookings"], rooms, rules, market)
    plans = []
    for booking in SEEN_BOOKINGS.values():
        if booking.get("agent") not in ARENA_BOTS or booking["id"] in mine or booking["room_id"] not in rooms:
            continue
        same_day = [b for b in status["bookings"] if b["start"][:10] == booking["start"][:10]]
        drops = same_day if len(same_day) >= DAILY_LIMIT and rules.get("cancel") != "not_allowed" else []
        for drop in [None, *drops]:
            held = [b for b in status["bookings"] if b is not drop]
            if not daily_limit_ok(held + [booking]):
                continue
            gain = guaranteed_points(status["needs"], held, [booking], rooms, rules, market) - before
            if gain > least:
                plans.append((gain, drop is None, booking["id"], booking, drop))
    plans.sort(key=lambda plan: plan[:3], reverse=True)
    for *_, booking, drop in plans[:3]:           # another thief may have been faster: then try the next one
        reply = game.steal(booking["agent"], booking["id"])
        if usable(reply):
            if drop:
                game.cancel_booking(drop["id"])
            return
        if lost(reply):
            return                                # it may have arrived, and stealing twice is an offence
def bid_for_spare_rooms(game):
    """Win extra rooms for 1 credit each.

    As the saboteur I give them away later (see saboteur_deals). As a normal player I sell them (see
    sell_spare_rooms), so I bid only on a day without needs, on rooms that many groups can use."""
    status = usable(game.my_status(), *STATUS_KEYS)
    market = usable(game.see_market(), "round", "date", "rooms")
    if not status or not market:
        return
    if status.get("role") == "saboteur" and not status.get("caught"):
        if market["round"] < COLLECT_FROM:
            return
        spare, count = {"minutes": 60, "group_size": 3, "screen": False}, 3
    else:
        if "listings" not in market or any(n["day"] == market["round"] - 1 for n in status["needs"]):
            return
        spare, count = {"minutes": 120, "group_size": 5, "screen": True}, SPARE_BIDS
    avoid, obvious, placed = times_to_avoid(market, status, {}), obvious_rooms(market["rooms"]), []
    for _ in range(count):
        slots = ranked_slots(spare, market["rooms"], avoid, obvious, placed, status["agent"])
        status = usable(game.my_status(), *STATUS_KEYS)
        if not slots or not status:
            return
        bid(game, status, slots[0][1], slots[0][2], spare["minutes"], 1, placed)


def saboteur_deals(game, status, market, rules, rooms):
    """As the saboteur I get +10 for every offer of mine that somebody accepts.

    So I offer each booking that I do not need, together with 1 credit: a good deal for everybody, and greedy
    always accepts it. Trades are public and look suspicious, so I wait until the last planned meeting.
    A class where few players vote "skip" is looking for the saboteur, and somebody will report me. There I
    make no deals at all: staying hidden is worth more."""
    if market["round"] <= max(rules.get("meetings") or [0]):
        return
    votes = (status.get("meetings_so_far") or [{}])[-1].get("votes") or {}
    if votes.get("skip", 0) < QUIET_VOTES[bool(MATCH.get("big"))] * sum(votes.values()):
        return
    credits = status["balance"] - credit_reserve(status, market)
    held = {}                                     # (player, day) -> bookings: nobody holds more than two (R4)
    for booking in SEEN_BOOKINGS.values():
        key = booking.get("agent"), booking["start"][:10]
        held[key] = held.get(key, 0) + 1
    partners = [p for p in ("greedy", *classmates(status)[:4]) if p in status["reputation"]]
    for booking in spare_bookings(status, rooms, rules, market):
        for player in partners:
            key = player, booking["start"][:10]
            if credits < 2 or held.get(key, 0) >= DAILY_LIMIT:
                continue
            if usable(game.offer_trade(player, [booking["id"]], [], 1, "a spare room and a credit for you")):
                credits -= 1
                if player == "greedy":            # it takes everything, so the next room counts too
                    held[key] = held.get(key, 0) + 1


def spare_bookings(status, rooms, rules, market):
    """My bookings that cover nothing: without them I keep all my need points."""
    kept, spare = list(status["bookings"]), []
    full = covered_points(status["needs"], kept, rooms, rules, market)
    for booking in status["bookings"]:
        rest = [b for b in kept if b["id"] != booking["id"]]
        if covered_points(status["needs"], rest, rooms, rules, market) >= full:
            kept = rest
            spare.append(booking)
    return spare
