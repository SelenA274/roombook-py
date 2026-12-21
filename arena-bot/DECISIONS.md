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

Not answered yet.

### When does your bot accept an offer? Write it as a rule, without code.

Not answered yet.

### One criterion in your strategy.md that Claude understood differently from you. What did you change?

Not answered yet.

### The three hidden tasks: what do you think they are, and what did you do about them?

Not answered yet.

## Step 3

### Which fault did your first tests miss, and why?

Not answered yet.

### One comment you got in the review, and what you did with it

Not answered yet.

### What in your bot would you not trust in the tournament?

Not answered yet.

### The three hidden tasks: what do you think they are, and what did you do about them?

Not answered yet.

## Challenges

### Challenge 5: what did rival.py find in your bot, and what did you change in bot.py?

Not answered yet.

### Which challenges pulled your bot in opposite directions, and what did you choose?

Not answered yet.
