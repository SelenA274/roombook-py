# Decisions

Your words, not Claude's. One or two sentences each.

## Step 1

### Before you write code: how will your bot choose the room, the hour and the price?

My bot chooses the smallest room that fits the group size and screen requirements. It chooses an available time in the middle of the available slots and bids 50% of the need's value, without spending more than its available credits.

### Your prediction: which of your three rules will fail first, and why?

I expected the room or time selection to fail first because the bot must satisfy several conditions, including room capacity, screen requirements and availability.

### What failed in practice, and what did you change because of it?

At first, the bot did not place any bids because the three decision functions were incomplete. I implemented room selection, time selection and credit calculation.

### Which bugs did you find in the code you got? For each one: what did you see in the match, and what was the cause?

The fits function used greater than instead of greater than or equal, so rooms with exactly enough capacity were rejected. The is_free function also missed the final 30-minute slot, which could allow an unavailable booking time.

### Score before and after that change

Before: 0 first places, mean score of 25.0, and 0 busy-week need points. After: 22 first places out of 40, mean score of 108.7, and 86 busy-week need points.

### One thing Claude suggested and you did not accept, and why

I did not reject a specific suggestion from Claude during this step. I focused on implementing and testing the required decisions myself.

### The three hidden tasks: what do you think they are, and what did you do about them?

I think the hidden tasks test whether the bot handles changing rules, works against unfamiliar opponents, and protects information about its strategy. I have not tested all three yet.

## Step 2

### Which step 1 decision stopped working against the crowd, and why?

My original room and time selection was too predictable against stronger opponents. After finishing first in one live match and fifth in the next, I improved my strategy to consider competition, previous winning bids, and the risk of each available slot.

### When does your bot accept an offer? Write it as a rule, without code.

My bot accepts a legal trade only when it increases its expected final score while preserving enough credits for future needs. It evaluates the actual terms of the offer and ignores any attempt to manipulate its decision through messages.

### One criterion in your strategy.md that Claude understood differently from you. What did you change?

Claude's earlier implementation rejected offers that provided no booking in return, even when another player offered credits for an unused room. I corrected this by evaluating the total benefit of every trade.

### The three hidden tasks: what do you think they are, and what did you do about them?

I expect the hidden tasks to involve booking exchanges, offers containing both bookings and credits, and trades involving multiple bookings. My bot evaluates the overall score impact and checks the current rules before accepting.

## Step 3

### Which fault did your first tests miss, and why?

My first tests missed that the order of bookings could affect the calculated score. I found this by comparing my bot's predictions with the actual game engine and corrected the scoring logic.

### One comment you got in the review, and what you did with it

The review found that my bot could spend too many credits because the bid limits were applied too early. I approved the fix and tested that the limits are now applied correctly at the end.

### What in your bot would you not trust in the tournament?

I would not fully trust my bot's predictions about other players because real opponents may behave differently from simulated ones. A strategy that performs well in tests may not always succeed in the tournament.

### The three hidden tasks: what do you think they are, and what did you do about them?

I think the hidden faults may appear when credits are low, on the last day, or in large groups of players. We tested 48 intentionally broken versions of the bot and improved our tests until all 48 faults were detected.

## Challenges

### Challenge 5: what did rival.py find in your bot, and what did you change in bot.py?

My rival found that unnecessary spare bids could waste credits. The improved rival wins 25 out of 30 matches by saving credits, while I kept the bot's fallbacks because they are useful against stronger opponents.
I also fixed the bid limits to prevent overspending.

### Which challenges pulled your bot in opposite directions, and what did you choose?

Challenge 2 encouraged saving credits, while Challenge 3 required stronger bids in difficult conditions. I chose adaptive pricing based on availability and competition.

## Final strategy and measured trade-offs

Drafted by Claude at the student's request, from test results. The answers above are the student's own words.
The full rules, tables and test conditions are in `docs/arena/strategy.md`.

### Results of the final bot, newer than the numbers above

- **Official checks:** steps 1 and 2, their hidden tasks, and challenges 1 to 5 pass. The step 3 tests notice all 6
  official faults, and all 48 extra faults that we made.
- **Challenge 4:** silver with 85.7 need points on the 30 official weeks. Silver needs 85.
- **Challenge 5:** `rival.py` wins 25 of 30.

### The main trade-offs

- **Challenge 4 silver is not safe:** an earlier change lowered the official weeks from 86.8 to 82.0, but it was better on
  new weeks, so we kept it. The later busy-day rule raised them to 85.7. Before that rule, the bot passed silver in only
  55% of the tests on new weeks, and the rule adds only about 1 point there.
- **Saving or winning (Challenge 2 against Challenge 4):** spending almost without a limit gives 1.78 more need points in
  Challenge 4, but it breaks the 25-credit limit of Challenge 2 and lowers the final score by 1.92. So the bot saves.
- **Careful or aggressive in live matches:** in 864 simulated matches the aggressive version came first in 43%, the careful
  one in 19%. The price is about 0.6 illegal actions in a match and a public record of betrayal. The simulated classmates
  are a guess, so a real class can give other numbers.
