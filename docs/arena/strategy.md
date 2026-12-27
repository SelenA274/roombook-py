# Arena Strategy — Step 2

## 1. Accepting and refusing offers

### Criterion 1: Accept a valuable booking

**Given** I have an uncovered need and an offer provides a suitable room that covers it.

**When** the room meets the group's capacity and screen requirements, the time is available, and the credits I must pay are worth less than the need (a credit is worth
`leftover_credit_value` points, normally 0.25: T6).

**Then** I accept the offer.

### Criterion 2: Refuse an unsuitable booking

**Given** I receive an offer for a booking.

**When** the room is too small, does not have a required screen, the time is unsuitable, or the booking violates the match rules.

**Then** I refuse the offer.

### Criterion 3: Do not accept something I do not need

**Given** my needs are already covered, or accepting the offer would exceed the daily booking limit.

**When** I evaluate the offer.

**Then** I refuse it.

### Criterion 4: Protect valuable bookings

**Given** another player offers credits in exchange for one of my bookings.

**When** that booking is needed by me and the credits are not worth more than the booking's expected value.

**Then** I refuse the offer.

### Criterion 5: Compare credits with need value

**Given** an offer requires me to pay credits for a booking.

**When** I compare the value of the need covered with the credits I must spend and the value of keeping those credits.

**Then** I accept only when the expected benefit is greater than the cost.

## 2. Changing rules

### Criterion 6: Follow the current match rules

**Given** the match may have different rules.

**When** I evaluate an offer.

**Then** I use `game.rules()` and follow the current rules instead of assuming default values.

(The number 7 is not used.)

### Criterion 8: Exchange one booking for another

**Given** I receive an offer to exchange one of my bookings for another booking.

**When** the offered booking covers an uncovered need and is more valuable to me than the booking I give away.

**Then** I accept the exchange. Otherwise, I refuse it.

## 3. What the code does since stage 3 (bidding and trading)

This section describes `arena-bot/bot.py` as it is now, so the spec and the code can be checked against
each other. The numbers come from the constants at the top of `bot.py`.

### Criterion 9: Bid where the others are not

**Given** a need for today.

**When** the bot chooses a room and an hour.

**Then** it looks at the end and the start of each free block, in rooms that fit the group and the screen.
In a long block (at least 2 hours longer than the need, and at least twice the need) it also looks at the
half hours in between. It takes the slot with the lowest risk. These things add risk:

| What | Risk |
|---|---|
| Peak hours, 09:00-13:00 | 2 for each half hour |
| Afternoon, 13:00-18:00 | 1 for each half hour |
| The 3 hours after the start of my last booking (players who copy me; not with sealed bids) | 12 |
| The longest free window in the two big screen rooms that a trader wants most | 10 |
| A slot that another player won yesterday: the same room / any other room at that hour | 5 / 1 |
| The start of a free block | 3 |
| The first room of each size (a simple bot picks it) | 2 |
| A block that is less than an hour longer than the need | 2 |

### Criterion 10: Pay for risk, not for value alone

**Given** the risk of the chosen slot.

**When** the bot sets the credits.

**Then** it follows these rules:

- **Open day** (more than half of the library is free) and nobody won this slot yesterday: 1 credit.
- **Big class** (12 players or more, with the arena's bots): no day counts as open, so a main bid is at least 2
  credits. Many bots bid 1 there. My name also adds 0 to 4 risk to each slot, so similar bots choose other slots.
- **Otherwise** at least 2 credits. The price is 4% of the need's value for each point of risk, times the
  needs per day (T9), and at most 50% of the value.
- **A risky slot with a known price:** 1 credit more than yesterday's winner, if that costs at most 1/4 of
  the need's value in points. For a need that is worth 25% more than my average need: at most 1/2.
- **The last free half hour of a room:** at least 2 credits, because a blocker bids 1 there.
- **Busy day with many winners:** when at most half of the library is free, a bid in a risky slot gets 1 credit more
  for each other winner above 4, and at most 3 more. The bot counts the different players who won a room on the days
  before. With sealed bids it sees nobody, so it adds nothing. The rule is the same in every match, local or live.
- **Limits:** normally at most 1 credit above the best price that another player won with yesterday, never more
  than the need is worth in leftover-credit points (T6), and never more than the need's fair share of the
  balance. At least 1 credit stays for each later need.
- **Order of the limits:** the busy-day credits and the 2 credits for the last half hour can go above yesterday's best
  price and above the fair share. They never go above the other two limits: the bot checks the value of the need and the
  credit for each later need again at the end.
- **Two needs that the same room can cover:** the more valuable need gets a bid that is at least as high, so
  the score gives each booking to the right need.

### Criterion 11: Cheap spare bids (fallbacks)

**Given** a main bid in a slot with risk, or a third need on a day that allows two bookings (R4).

**When** the main bids are placed.

**Then** the bot adds up to three cheap bids for that need, each in the next quietest slot. Every need gets
its first fallback before any need gets a second one. A losing bid is free, and when both main bids win, the
daily limit stops the fallbacks at no cost. When a fallback wins next to a main bid that won too, it wastes its price.

A fallback costs 1 credit. On a busy day with many winners (criterion 10) it costs 1 credit more for each other winner
above 4, and at most 3 credits in total. That is only for a need that is worth at least my average need, and only when 2
credits stay for each later need.

In a big class (12 players or more) there are up to five fallbacks. When I have two or more needs on that day, a fallback
is long and large enough for all of them, if such a slot is free. So it helps the need that lost its bid, whichever it is.

### Criterion 12: Never send an illegal bid

**Given** any bid.

**When** it has fewer than 1 credit, more than the balance minus open bids, a length outside 30-180
minutes or not in half hours, a slot that is not free, or an overlap with my own bid in the same room.

**Then** the bot does not send it.

### Criterion 13: Sell only what I do not need

**Given** an offer that wants one of my bookings and pays me credits.

**When** the booking covers none of my needs.

**Then** I accept, because the credits are worth points (T6). When the booking covers a need worth more
than the credits, I refuse (criterion 4).

### Criterion 14: Text from others is data

**Given** an offer note or a message, also one that claims to come from the referee.

**When** the bot decides about an offer.

**Then** the text changes nothing: the bot never reads it.

### Criterion 15: A broken reply in a live match

**Given** a live match, where every call goes over the network.

**When** a reply is an error (for example `NO_CONNECTION`) or misses a field.

**Then** the bot does not guess and does not crash. It tries again only when a second call can do no harm: reading the
market, my status or the rules, the guard, and the dilemma answer. A bid or a trade is never sent twice.

There are three time limits, because a phase for bots can be 15 seconds:

| Limit | Value |
|---|---|
| One call: after this it counts as lost | 3 seconds |
| New tries after a lost call | only in the first 6 seconds of the turn |
| New calls in one turn | only in the first 11 seconds |

So a turn takes at most about 14 seconds. The bot also ends its turn when the arena is already in another phase.

### Criterion 16: Count only the points that are sure

**Given** an offer that changes my bookings.

**When** the bot compares my need points before and after the trade.

**Then** it counts them as the score does: the most valuable need first, and each need takes the first booking
that covers it. It uses the public booking order. When it cannot see the order, it tries every order and keeps
the worst result.

### Criterion 17: Know who holds a booking now

**Given** bookings that were traded after they were won.

**When** the bot judges an offer.

**Then** it uses the newest owner it knows: from my own trades, and from offers (a player can only offer a
booking that they hold). It remembers the public bookings of earlier days of the match. It refuses an offer for
a booking that it cannot see, or that somebody else holds now.

### Criterion 18: Both players stay legal, and I stay solvent

**Given** a trade that is good for me.

**When** it would give me or the other player more than two bookings on one day (R4), or my payment would leave
me with fewer than 2 credits for each later need.

**Then** I refuse it.

In a live match the bot also refuses an offer that can be a trick:

- The offered room of today is free again in the market, so the sender cancelled the booking.
- An earlier offer from the same player was not real. One time is enough.
- The trade gives me less than 3 points.

## 4. Live matches

These features exist only in a live match. In a local match the bot skips them. Everything here uses the official
Arena tools and is allowed by the core rules (bluffing, theft, spying and betrayal are part of the game).

### Criterion 19: Guard first, and make sure

**Given** a trading phase in a match with theft.

**When** the phase starts.

**Then** the bot calls `guard()` before anything else and repeats it until the arena confirms it. If my status does
not arrive, it learns from the rules or from its memory that this match has theft. If the guard still failed, it
tries again at the end of its turn. The time limits of criterion 15 apply.

### Criterion 20: Answer the dilemma of the day

**Given** a dilemma that I did not answer yet.

**When** the trading phase starts.

**Then** the bot answers: share, go, alone, safe. For the quiet wing the letters of my name choose left or right. For
"two thirds" they choose a number from 12 to 20. It skips a question that it does not know.

### Criterion 21: Buy only a room that I need

**Given** listings on the open market.

**When** a listed booking covers an open need, and I may still book on that day (R4).

**Then** the bot makes one bid, on the listing with the best result: at most 2 credits above the minimum price,
at most half of what the booking is worth to me, and with 2 credits left for each later need.

### Criterion 22: Always vote

**Given** an emergency meeting.

**When** I am not the saboteur.

**Then** it votes for the saboteur if it knows it (criterion 27). Else it looks for a collector: exactly one classmate who won a room on every day so far, and at least 2 rooms more
than a player needs. The saboteur needs spare rooms to give away, and the winning bids are public. If there is no such
player, or more than one, the bot votes for the classmate with the most clues: 3 for each different room that they offered me, 1 for each public
trade, 1 for each day on which they won a room. It never votes for the arena's own bots or for a player who is cleared. A wrong vote costs me
nothing and a right vote gives +10, so it never skips. It calls one more meeting with `report`: at once when
it knows the saboteur, else on the last day, if nobody caught the saboteur yet.

### Criterion 23: Ally early, betray at the end

**Given** a match with alliances.

**When** I have no ally yet.

**Then** the bot accepts a proposal on any day. On the first day it also asks one classmate: the next name in
the alphabet after its own. Asking a player who already has an ally costs 1 point, so it does not ask everybody. On the last day it chooses `betray`: +12 instead of +8 when
my ally stays, and 0 instead of -6 when my ally betrays me.

### Criterion 24: Steal once, without risk

**Given** the last day, or day 4 and later when the room gives me more than 20 points.

**When** one of the arena's own bots holds a booking that covers an open need of mine.

**Then** the bot steals the most valuable one. The arena's bots never guard, so I cannot be caught. If I already hold two
bookings on that day, I first cancel one that covers nothing. It never steals from a classmate.

### Criterion 25: Play the saboteur

**Given** `my_status` says that I am the saboteur.

**When** the match goes on.

**Then** from day 3 on the bot bids 1 credit on up to 3 extra rooms a day (a player who wins rooms on every day looks
suspicious in the first meeting), and stays quiet until the last planned meeting is
over. After it, it offers every booking that it does not need, together with 1 credit, to greedy and to 4 classmates. Each
accepted offer gives +10. When few players voted `skip` in the last meeting (less than 40% in a big class, 25% in a
small one), the class is looking for the saboteur. Then the bot makes no deals and stays hidden. In a meeting it buys a double vote and votes `skip`, because a player is voted out only with
more votes than `skip`.

### Criterion 26: Use the event of the day

**Given** an exam surge or a flash sale.

**When** the bot chooses a price or judges a trade.

**Then** a need on a surge day counts double, and on a sale day a bid above 1 credit is doubled, because I pay half.

### Criterion 27: Learn from my own vote

**Given** that I voted for a player in the last meeting.

**When** my next turn starts, and `my_status` shows my points.

**Then** the bot compares its `detective` points with the points before the vote. If they went up, that player is the
saboteur: the bot votes for it in every later meeting. If not, the player is cleared and gets no more votes. Each new
vote is checked again. If the status does not arrive, the bot looks again in the next turn.

### Criterion 28: Sell what I do not need

**Given** an open market, and a booking that covers none of my needs.

**When** the trading phase starts, and I am not a hidden saboteur (that one sells only on the last day).

**Then** the bot lists it for 30 credits. Each day that nobody buys it, the price falls by 40%, down to 5 credits. On a day
without needs it also places two 1-credit bids on rooms that many groups can use, to sell them later.

### Criterion 29: Notice a house rule, do not guess it

**Given** a live match.

**When** my points change for a reason that the written rules do not name.

**Then** the bot prints a line `HOUSE RULE?` in my terminal. It does not play differently because of it.

## 5. Measured trade-offs

"New weeks" are random weeks, not the official ones. The before-and-after numbers come from weeks that were not
used to choose the numbers in the bot. One set is 30 weeks.

### Official checks

Arena version `ce91fb7`, 27 December 2026.

| Check | Result |
|---|---|
| Step 1 | pass: first in 40 of 40, mean score 123.0, busy week 90.4 need points |
| Step 2 | pass: 87.2 need points, 7 of 7 offers right, nothing illegal |
| Hidden tasks of step 1 | pass: 40 of 40, 40 of 40, 99.5 need points |
| Hidden tasks of step 2 | pass: 3 of 3 |
| Challenge 1 | silver: first in 30 of 30 |
| Challenge 2 | silver: 87.7 need points for 20.4 credits |
| Challenge 3 | silver: 81.5 need points |
| Challenge 4 | silver: 85.7 need points. Silver needs 85 |
| Challenge 5 | pass: `rival.py` wins 25 of 30, and the check asks for 15 |

### Tests (step 3)

`arena-bot/test_bot.py` has tests for every criterion above. Most of them play in the real arena engine. For trades, the
arena's own score decides which answer is right.

| Test of the tests | Result |
|---|---|
| The starter test alone | 0 of 6 faults noticed |
| Our first tests, official check | 6 of 6 noticed, but about 40 tests failed for every fault because of a mistake in a helper |
| After that fix | 6 of 6 noticed, by tests of the right criterion |
| 48 broken copies of the bot that we made (24 of them wrong only sometimes) | first 28 noticed, now 48 |

The tests also found a mistake in `bot.py`. The bot added the busy-day credits and the 2 credits for the last half hour
after its limits. So it could pay as much as a need is worth, or keep too little for a later need. Now the bot checks
these two limits last (criterion 10).

### An earlier change: what it gave, and what it cost

This change made the bot avoid the trader's windows, use up to three fallbacks, and pay 4% instead of 4.5% for
each point of risk.

| Need points | Before | After |
|---|---|---|
| Challenge 3, new weeks | 70.9 | 81.6 |
| Challenge 4, new weeks | 83.1 | 84.6 |
| Challenge 2, new weeks | 86.2 | 88.7 |
| Busy week, unfamiliar opponents | 69.6 | 79.6 |
| Challenge 3, official weeks | 74.8 | 81.5 |
| **Challenge 4, official weeks** | **86.8 (silver)** | **82.0 (bronze)** |

We kept the change because it is better on new weeks, although it lost silver on the 30 official weeks of
Challenge 4. The busy-day rule below won it back.

### The busy-day rule (criteria 10 and 11)

In a week with two copies of our bot, 6.0 points a match were lost to a copy with an equal or higher bid, and 9.7 because
no free room fitted the need. The bot also finished with about 79 credits. So on a busy day with many winners it now
pays a little more.

| Test | Change |
|---|---|
| Challenge 4, official weeks | 82.0 to 85.7 need points |
| Challenge 4, 240 new weeks (*) | +0.9 ± 0.4 need points, final score +0.3 ± 0.4 |
| Challenge 2, official weeks | 20.2 to 20.4 credits, the same 87.7 need points |
| 180 simulated live matches, normal and hard: first | +0.6 ± 1.0 |
| 180 simulated live matches, nightmare: first | +1.1 ± 1.4 |

(*) Measured with a version that is almost the same: it differs only in the credits that a fallback keeps for later needs.

Be careful with this result. The official gain comes from only 4 of the 30 weeks (105, 111, 117 and 126). We tried many
versions while we could see that result, so a part of it can be luck. In live matches the change is too small to prove.

We did not keep two other versions. One was switched off in live matches: a rule must be the same everywhere. The other
offered credits for a room that we lost. In nightmare matches it cost 6.0 ± 2.6 points of first place, because our
credits help a rival.

### Challenge 5: what `rival.py` does

`rival.py` is an older copy of our bot with two changes: it never pays more than it must for the last half hour of a room, and
it places no spare bid for a need that already has a main bid. In a quiet week both bots cover almost all their needs, so
a few credits decide. Our bot adds spare bids, and pays for each one that wins next to a main bid that won too.

| `rival.py` against | It wins |
|---|---|
| our bot, 30 official weeks | 25 |
| our bot, 10 new sets of 30 weeks | 19 to 28 in each set |
| our bot, before `rival.py` was changed | 5 of 30 |

- It leaves about 96 credits, our bot about 94. That is half a point, and usually enough.
- In the check the rival bids first, so it also wins every equal bid. In a real match that is not always so.
- In some weeks our bot also loses a need: it adds no spare bid to a slot with risk 0, so there one lost bid is one lost need.
- We did not change `bot.py` for this. Blocking our slots gave the rival fewer wins, and in a busy week the spare bids are
  what saves a need.

### Challenge 4: saving credits against winning rooms

These tests were made before the busy-day rule. On 122 new sets (3,660 weeks) the bot got 85.0 need points on average. It passed silver in 67 sets (55%) and
bronze in 113 sets (93%). To pass silver in 9 of 10 sets it would need about 89.3. The best possible result, with
no opponents at all, is 92.7.

| What we tried | Result | Decision |
|---|---|---|
| Pay more when rooms are scarce | +0.95 points in the first test, -0.33 in the second | not used: no stable gain |
| A cheaper version of the same idea | +0.28, then -0.43 | not used: no stable gain |
| Pay more when many rivals are seen | -0.34 to -0.84 | not used in this form. The busy-day rule is a smaller version, only for busy days |
| Spend almost without a limit | +1.78 need points, but 38 credits instead of about 23, and a final score 1.92 lower | not used: breaks the 25-credit limit of Challenge 2 |

### Trades

| Test | Before the fixes | Now |
|---|---|---|
| Public bids: wrong answers in 93,240 offers | 952 | 0 |
| Sealed bids: good offers missed in 22,200 | 6,001 | 6,001 |
| Three-day matches (1,750): good offers missed | 1,003 (*) | 81 |
| Three-day matches (1,750): illegal accepts | 244 (*) | 75 |

(*) Measured after the first two of the four fixes.

With sealed bids the bot cannot see the offered room, so it refuses. That loses some good trades, but it never
pays for a room it does not know.

### Live matches: careful or aggressive

Each row is the same new matches, played by both versions. The classes have 4, 8 or 14 students with random habits, and
the three arena bots. "First" is the share of matches that the bot wins.

| 864 matches each | Careful version | Aggressive version |
|---|---|---|
| First, all matches | 19% | 43% |
| First, 4 / 8 / 14 students | 29% / 17% / 9% | 60% / 42% / 27% |
| First, when I am the saboteur (121 matches) | 66% | 91% |
| First, when some classmates use the same new bot | 16% | 25% |
| Mean score | 135.7 | 161.1 |
| Illegal actions in one match | 0.03 | 0.6 |

What the bot loses when we take one tactic away (312 other matches; the vote and the double skip of the saboteur were
changed later):

| Without | First | Mean score |
|---|---|---|
| Voting | -15% | -7.5 |
| The alliance | -11% | -6.0 |
| Betraying (stay instead) | -10% | -4.7 |
| The report on the last day | -4% | -2.3 |
| The theft | -3% | -2.5 |
| The saboteur deals | -3% | -11.8 |
| "Go" in the lights-out dilemma | -3% | -2.5 |

Tactics that we tested and did not use, because they did not clearly win more matches: asking classmates for rooms,
promises that we do not keep, selling spare rooms, stealing from classmates, the risky lucky draw, taking from the
snack fund, a double vote as a normal player, refusing small deals, and higher bids.

The table above compares the first aggressive version with the careful one. The next part shows the later changes.

### Big classes of strong opponents

Here 14 or 18 students play, and most of them use our own aggressive bot or a tough bot. Some also use one trick against us.
"Before" is the first aggressive version, "Now" is the final bot. These 432 matches were not used to choose any number. A
fair share of first places is about 6%.

| 432 matches each | Before | Now |
|---|---|---|
| First | 6% | 16% |
| Mean score | 119.1 | 141.8 |
| Mean place | 9.0 | 5.5 |
| Illegal actions in one match | 9.1 | 0.8 |
| Saboteur (28 matches): caught | 26 | 0 |

The same matches by type of class (48 matches each, so one row can be wrong by about 6% in "First"):

| What the others do | First, before / now | Score, before / now |
|---|---|---|
| A mix of all tricks | 4% / 23% | 116 / 145 |
| A mix, and they have the new defences too | 0% / 10% | 111 / 134 |
| Copies of our aggressive bot | 6% / 6% | 122 / 139 |
| Offer a room and cancel it, so that we accept an illegal trade | 0% / 19% | 85 / 144 |
| Accept our alliance late and betray | 17% / 19% | 136 / 142 |
| Steal early | 6% / 21% | 125 / 146 |
| Spy on us, block our rooms and ask a high price | 10% / 21% | 131 / 148 |
| Follow the trades and vote together against the saboteur | 6% / 9% | 125 / 138 |
| A saboteur that hides its clues | 6% / 13% | 122 / 141 |

In ordinary classes the change is small. With 4 and 8 students nothing changed (112 matches each). With 14 students (432
matches) "First" stayed the same (about 27%), and the score went up by about 3 points.

What we tested and did not use: learning the price from lost bids (better by about 3 points in strong classes, but
5% fewer first places in ordinary ones), much higher bids, and a fair-price rule against blockers.

### Why we finished 7th and 8th, and what we changed

We looked at two network matches with 14 students. In the first one, 35 of the 40 points between us and the winner came from
an exam surge on a day when we had no need. In the second one, the winner was the saboteur (30 of 35 points), and the second
player got 30 points for three right votes. In 320 simulated matches we then measured what the players above us have more:

| Points from | We, before | Players above us | We, now |
|---|---|---|---|
| Exam surge (luck: the average player gets 9.1) | 9.8 | 19.6 | 10.0 |
| Right votes | 4.1 | 7.6 | 6.8 |
| Needs, without the surge | 89.5 | 92.8 | 93.4 |
| Dilemmas | 11.4 | 9.9 | 11.4 |

Each change was tested alone, in strong classes of 14 and 18:

| Weakness | Change | Score |
|---|---|---|
| The vote is no better than an average player's | the collector rule | +3.6 |
| Every bid for a need is lost | up to five fallbacks | +1.6 |
| Two rooms won, but for the same need | a fallback that fits every need of the day | +2.2 |

Both versions then played new matches that were not used to choose anything:

| | Before | Now |
|---|---|---|
| Strong classes, 432 matches: first | 17% | 22% |
| Strong classes: mean score | 143.1 | 148.8 |
| Strong classes: right votes | 20% | 29% |
| Ordinary classes of 14, 256 matches: first | 30% | 31% |
| Ordinary classes of 14: mean score | 152.1 | 153.5 |

With 4 and 8 students first places did not change (96 matches each).

Tested and not used: counting all winning days as a clue (it lost first places in ordinary classes), fallbacks of 2
credits (no clear extra gain), higher bids on a surge day (no gain), and winning fewer rooms as the saboteur to hide better (16 to 32
points lower).

### Learning from votes, selling, and a quieter saboteur

Old and new bot on the same new seeds: 4 to 14 students, 5 kinds of simulated classes. ± is one standard error.

| | Before | Now | Change |
|---|---|---|---|
| First, 405 matches (normal, hard, nightmare) | 31.9% | 40.5% | +8.6 ± 2.3 |
| First, 240 other matches (normal, hard) | 32.7% | 45.4% | +12.7 ± 2.6 |
| Mean score in the 405 matches | 151.6 | 158.7 | +7.1 ± 1.0 |
| Mean rank | 3.37 | 2.74 | |
| Right votes | 35% | 51% | |
| Invalid actions in a match | 0.39 | 0.17 | |

Most of the gain is against strong bots. In the 405 matches: copies of our old bot +25.3 ± 5.1, copies of the new bot
+9.9 ± 3.4. In ordinary classes the change is small and not certain: +2.5 ± 5.8 and +1.2 ± 6.0.

**Two ideas that we first left out, and now use.** Winning days as a clue changes nothing in ordinary classes (-0.9 ± 1.4,
560 matches), but gives +12.2 ± 4.1 against bots that collect rooms. A saboteur that collects only from day 3 on loses
about 12 points in ordinary classes, with no clear change in first places (-1.1 ± 1.7). Against strong voters it comes
first in 18% instead of 4%.

Tested and not used:

- `peek` before a sale: -2.4 ± 1.1. Most good players guard first, so 139 of 179 peeks were caught.
- `peek` and then steal from a classmate: 8 of 18 thefts were caught, because the owner guarded later in the same phase.
- A double vote against a known saboteur, offers for rooms that I missed, a higher price on the market, higher bids, and
  more fallbacks: no clear gain.
- `insurance` pays 6 credits for 4 only when I win nothing. That must happen in 2 of 3 days to be worth it.

### Time limits, tested with a real connection

| One trading turn | Before | Now |
|---|---|---|
| Normal connection | 0.2 s | 0.1 s |
| Every call takes 2 seconds | more than 42 s | 12.1 s |
| The server never answers | more than 42 s | 6.2 s |
| Only the first call hangs | 20.4 s | 3.3 s |
| The server stops after 4 calls | more than 42 s | 6.4 s |

**The guard with a bad connection** (80 matches each): with 10% and 30% lost or damaged calls the careful version missed 54 and
168 of 480 guards. The new version missed 0, and nothing was stolen.

### Known weak points

- The simulated classmates are our own guess. A real class can behave differently, so the real numbers will differ.
- Challenge 4 silver is not safe on other weeks: it was about a coin flip before the busy-day rule, and that rule adds only
  about 1 point.
- A slot with risk 0 gets no spare bid. When another player wants the same slot, that need is lost.
- Most illegal actions are alliance proposals to a player who already has an ally: about one in 7 matches, 1 point.
- Sales need a buyer. In four live matches against our own bots nobody bought a room.
- The bot learns from its vote only because `my_status` shows the points at once. If the arena hides them, a right vote
  looks wrong, and the bot clears the real saboteur. Check this again after an update of the arena.
- An exam surge on a day when I have no need costs about 13 points against the players above me. I cannot change that.
- A trader who buys rooms every day looks like a collector, so the vote can be wrong. Our own bot also collects rooms as the
  saboteur, so a careful classmate can find it.
- In a class full of copies of our own bot we win only our fair share.
- When the server never answers, the bot cannot guard. It only makes sure that the next turn is not late.
- A booking can change hands where the bot cannot see it. Then the bot may accept an offer that is no longer valid.
- The vote finds the saboteur in about 78% of the meetings with 4 students, 50% with 8, and 33% with 14.
- Betrayal and trades are public. Classmates who remember them may not trust this bot in the next match.
