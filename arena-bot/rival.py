"""Challenge 5: a rival that attacks bot.py, written by reading bot.py.

Round 1 (fixed in bot.py): bot.py paid at least 2 credits even in an empty library. A clone that paid
1 credit kept more credits and won 21 of 30. bot.py now pays 1 credit for a quiet slot on an open day.

Round 2 (this file): bot.py is predictable. On an open day it takes the end of a free block in a quiet
room (one that a "smallest room" bot skips), and every such slot contains the last half hour before
closing. The rival covers its own needs like bot.py does, but for 1 credit, and with the bookings it has
left today (R4 allows two) it bids 1 credit on that last half hour: first in the rooms where the others
won yesterday (winning bids are public), then in the quiet rooms. 1 credit is enough: an equal bid goes
to the player who bid first (T4), and bot.py bids 1 credit there. Each blocker it wins costs it 1 credit
(0.25 points) and costs bot.py a need, unless the fallback of bot.py saves it. With 2 credits per
blocker the rival paid more than it took, and won only 12 of 30.
"""

import importlib.util
from pathlib import Path

_spec = importlib.util.spec_from_file_location("arena_bot_for_rival", Path(__file__).with_name("bot.py"))
bot = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(bot)

BLOCK_CREDITS = 1


def stingy_credits(need, status, rules, risk=0, value_left=None, open_day=False):
    return 1 if status["balance"] - status["open_bids_credits"] >= 1 else 0


bot.choose_credits = stingy_credits


class Recorder:
    """The game, but it remembers which rooms the rival bid on itself."""

    def __init__(self, game):
        self.game, self.rooms = game, set()

    def __getattr__(self, name):
        return getattr(self.game, name)

    def place_bid(self, room_id, start, end, credits):
        result = self.game.place_bid(room_id, start, end, credits)
        if result.get("ok"):
            self.rooms.add(room_id)
        return result


def play(game, phase):
    if phase != "bids":
        bot.play(game, phase)
        return
    market, status = game.see_market(), game.my_status()
    today = market["round"] - 1
    mine_today = sum(1 for n in status["needs"] if n["day"] == today)
    recorder = Recorder(game)
    bot.play(recorder, phase)

    spare = max(0, bot.DAILY_LIMIT - mine_today)
    obvious = bot.obvious_rooms(market["rooms"])
    me = status["agent"]
    # Winning bids are public: the rooms where the others won yesterday tell me where they go.
    their_rooms = [w["room_id"] for w in market.get("last_winning_bids") or [] if w.get("agent") != me]
    quiet = sorted((r for r in market["rooms"] if r["room_id"] not in recorder.rooms),
                   key=lambda r: (-their_rooms.count(r["room_id"]), r["room_id"] in obvious, r["capacity"]))
    for room in quiet[:spare]:
        if not room["free_30min_starts"]:
            continue
        last = room["free_30min_starts"][-1]
        status = game.my_status()
        if status["balance"] - status["open_bids_credits"] >= BLOCK_CREDITS:
            game.place_bid(room["room_id"], last, bot.add_minutes(last, 30), BLOCK_CREDITS)
