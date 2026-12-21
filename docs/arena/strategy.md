# Arena Strategy — Step 2

## 1. Accepting and refusing offers

### Criterion 1: Accept a valuable booking

**Given** I have an uncovered need and an offer provides a suitable room that covers it.

**When** the room meets the group's capacity and screen requirements, the time is available, and the credits I must pay are lower than the value of the need.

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

### Criterion 8: Exchange one booking for another

**Given** I receive an offer to exchange one of my bookings for another booking.

**When** the offered booking covers an uncovered need and is more valuable to me than the booking I give away.

**Then** I accept the exchange. Otherwise, I refuse it.

## 3. What the code does since stage 3 (bidding, selling, live matches)

This section describes `arena-bot/bot.py` as it is now, so the spec and the code can be checked against
each other. The numbers come from the constants at the top of `bot.py`.

### Criterion 9: Bid where the others are not

**Given** a need for today.

**When** the bot chooses a room and an hour.

**Then** it only looks at the two edges of each free block (the end first), in rooms that fit the group and
the screen, and takes the slot with the lowest risk. Risk grows with peak hours (09:00-13:00), afternoon
hours (13:00-18:00), the 3 hours after my last start (players who copy me; not with sealed bids),
yesterday's published winners, the first room of each size (the one a "smallest room" bot picks), the
first slot of a block, and a block that is less than an hour longer than the need.

### Criterion 10: Pay for risk, not for value alone

**Given** the risk of the chosen slot.

**When** the bot sets the credits.

**Then** it pays 1 credit for a quiet slot on an open day (more than half of the library free), at least 2
on a busy day, and more for a risky slot: more when there are more needs per day (fewer rounds, T9). It
never pays more than the need is worth in leftover-credit points (T6), and keeps a share of the balance
for the needs that are still to come.

### Criterion 11: A cheap fallback

**Given** a main bid that may lose, or a third need on a day that allows two bookings (R4).

**When** the main bids are placed.

**Then** the bot adds a 1-credit bid in the next quietest slot. When both main bids win, the daily limit
stops the fallbacks at no cost.

### Criterion 12: Never send an illegal bid

**Given** any bid.

**When** it has fewer than 1 credit, more than the balance minus open bids, a length outside 30-180
minutes, a slot that is not free, or an overlap with my own bid of today.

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

**Then** the bot ends its turn quietly. It does not guess and does not crash.
