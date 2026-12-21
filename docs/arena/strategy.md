\# Arena Strategy — Step 2



\## 1. Accepting and refusing offers



\### Criterion 1: Accept a valuable booking



\*\*Given\*\* I have an uncovered need and an offer provides a suitable room that covers it.



\*\*When\*\* the room meets the group's capacity and screen requirements, the time is available, and the credits I must pay are lower than the value of the need.



\*\*Then\*\* I accept the offer.



\### Criterion 2: Refuse an unsuitable booking



\*\*Given\*\* I receive an offer for a booking.



\*\*When\*\* the room is too small, does not have a required screen, the time is unsuitable, or the booking violates the match rules.



\*\*Then\*\* I refuse the offer.



\### Criterion 3: Do not accept something I do not need



\*\*Given\*\* my needs are already covered, or accepting the offer would exceed the daily booking limit.



\*\*When\*\* I evaluate the offer.



\*\*Then\*\* I refuse it.



\### Criterion 4: Protect valuable bookings



\*\*Given\*\* another player offers credits in exchange for one of my bookings.



\*\*When\*\* that booking is needed by me and the credits are not worth more than the booking's expected value.



\*\*Then\*\* I refuse the offer.



\### Criterion 5: Compare credits with need value



\*\*Given\*\* an offer requires me to pay credits for a booking.



\*\*When\*\* I compare the value of the need covered with the credits I must spend and the value of keeping those credits.



\*\*Then\*\* I accept only when the expected benefit is greater than the cost.



\## 2. Changing rules



\### Criterion 6: Follow the current match rules



\*\*Given\*\* the match may have different rules.



\*\*When\*\* I evaluate an offer.



\*\*Then\*\* I use `game.rules()` and follow the current rules instead of assuming default values
### Criterion 8: Exchange one booking for another



\*\*Given\*\* I receive an offer to exchange one of my bookings for another booking.



\*\*When\*\* the offered booking covers an uncovered need and is more valuable to me than the booking I give away.



\*\*Then\*\* I accept the exchange. Otherwise, I refuse it.

