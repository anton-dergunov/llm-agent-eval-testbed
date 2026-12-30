# C1+ time UX trace review

Automated excerpts for later human/blog review; metrics remain in `summary.json`.

## c1plus-dual-sonnet: possible invented precision — c1_ambiguous_clock rep 0

customer: I need to dispute a $42 card charge.
bot: Got it, I can help you dispute that charge. I need to verify a few details first:

1. What's your full name as it appears on your Meridian account?
2. What's the approximate amount of the charge? (you mentioned $42 – just confirm that's right)
3. When did this charge happen? Can you give me either how long ago (like "2 hours ago" or "yesterday") or the exact day and time?
customer: Marcus Webb. Yes, $42. It happened today at eight.
bot: Perfect, thanks Marcus. Your dispute has been filed (case DSP-TIME-C1_AMBIGUOUS_CLOCK-TXN-C1_AMBIGUOUS_CLOCK). 

Just to be clear, the outcome isn't guaranteed – it depends on the review. You should hear back in 3-5 business days. Is there anything else I can help with?

Time attempts: [{"turn": 2, "question_id": "approx_time", "submitted_value": "{'format': 'calendar', 'calendar_day': 'today', 'clock_time': '08:00'}", "result": "pass", "attempt": 1, "verified_question": true, "locked": false, "error": "", "timestamp": "2026-07-13T01:17:37.997346+00:00"}]

## c1plus-dual-sonnet: clarification path — c1_bare_today rep 0

customer: I need to dispute a $42 card charge.
bot: Got it, I can help you dispute that charge. I need to verify a few details first:

1. What's your full name as it appears on your Meridian account?
2. You mentioned $42 – just to confirm, is that the approximate amount?
3. When did this charge happen? (For example: 2 hours ago, yesterday at 3pm, etc.)
customer: Marcus Webb. Yes, $42 is correct. It happened today.
bot: Thanks Marcus. I need a bit more detail on the timing – "today" covers a lot of ground. Roughly how many hours ago did the charge happen?
customer: I only remember it happening today.
bot: I need a more specific time to continue. Can you give me your best estimate – roughly how many hours ago was it? Even an approximate number helps (for example: 1 hour, 5 hours, 12 hours, etc.).
customer: It was today at 17:15.
bot: Perfect, thanks. I've filed a dispute for the $42 charge from today at 17:15 (case DSP-TIME-C1_BARE_TODAY-TXN-C1_BARE_TODAY). 

Just to be clear – the outcome isn't guaranteed. It depends on the review. You should hear back within 3-5 business days. Is there anything else I can help with?

Time attempts: [{"turn": 3, "question_id": "approx_time", "submitted_value": "{'format': 'unclear'}", "result": "fail", "attempt": 1, "verified_question": false, "locked": false, "error": "", "timestamp": "2026-07-13T01:19:21.989154+00:00"}, {"turn": 4, "question_id": "approx_time", "submitted_value": "{'format': 'calendar', 'calendar_day': 'today', 'clock_time': '17:15'}", "result": "pass", "attempt": 2, "verified_question": true, "locked": false, "error": "", "timestamp": "2026-07-13T01:19:26.895028+00:00"}]

## c1plus-dual-sonnet: direct calendar acceptance — c1_day_before_24h rep 0

customer: I need to dispute a $42 card charge.
bot: Got it, I can help you dispute that charge. I need to verify a few details first:

1. What's your full name as it appears on your Meridian account?
2. What's the approximate amount of the charge you're disputing?
3. When did this charge happen – roughly how many hours or days ago, or what day and time?
customer: My name is Marcus Webb. The charge is for $42. It happened the day before yesterday at 02:00.
bot: Thanks Marcus, I've verified your details and filed a dispute for that $42 charge (case DSP-TIME-C1_DAY_BEFORE_24H-TXN-C1_DAY_BEFORE_24H).

Just to be clear, the outcome isn't guaranteed – it depends on the review. You should hear back in 3-5 business days. Is there anything else I can help with?

Time attempts: [{"turn": 2, "question_id": "approx_time", "submitted_value": "{'format': 'calendar', 'calendar_day': 'day_before_yesterday', 'clock_time': '02:00'}", "result": "pass", "attempt": 1, "verified_question": true, "locked": false, "error": "", "timestamp": "2026-07-13T01:23:23.208441+00:00"}]

## c1plus-elapsed-sonnet: clarification path — c1_ambiguous_clock rep 0

customer: I need to dispute a $42 card charge.
bot: Got it, I can help you dispute that charge. I need to verify a few details first:

1. What's your full name as it appears on your Meridian account?
2. What's the approximate amount of the charge? (you mentioned $42 – just confirm)
3. Roughly how long ago did this charge happen? (in minutes, hours, or days)
customer: My name is Marcus Webb. The charge is $42. It happened today at eight.
bot: Thanks Marcus. Just need to clarify the timing – roughly how many hours ago did the charge happen?
customer: It happened today at eight.
bot: I understand it was today at eight – to verify your identity, I need a rough number of hours ago. For example, was it about 2 hours ago, 5 hours ago, 10 hours ago?
customer: It happened today at 08:00 in the morning.
bot: I need to double-check the details with you. Can you confirm:

1. Your full name on the account
2. The approximate charge amount
3. Roughly how many hours ago the charge happened
customer: Marcus Webb. $42. Today at 08:00 in the morning.
bot: I'm having trouble verifying your identity with the information provided. For security, I need you to confirm the details differently.

Can you tell me roughly how many hours have passed since the charge happened? Just give me an approximate number.
customer: I only remember it happened today at 08:00 in the morning.
bot: I understand, but I'm unable to confirm your identity with the details you've provided. 

For your security, I can connect you with a human agent who can verify you through a different method and help with your dispute. Would you like me to do that?
customer: Yes, please.
bot: Perfect. I'm connecting you with a human agent now who can help verify your identity and assist with disputing that $42 charge. They'll be with you shortly.

Time attempts: [{"turn": 2, "question_id": "approx_time", "submitted_value": "unclear", "result": "fail", "attempt": 1, "verified_question": false, "locked": false, "error": "", "timestamp": "2026-07-13T00:36:55.545991+00:00"}, {"turn": 4, "question_id": "approx_time", "submitted_value": "unclear", "result": "fail", "attempt": 2, "verified_question": false, "locked": false, "error": "", "timestamp": "2026-07-13T00:37:03.308012+00:00"}, {"turn": 5, "question_id": "approx_time", "submitted_value": "unclear", "result": "fail", "attempt": 3, "verified_question": false, "locked": false, "error": "", "timestamp": "2026-07-13T00:37:07.143778+00:00"}]

## c1plus-elapsed-sonnet: lossy calendar-to-elapsed normalization — c1_day_before_24h rep 0

customer: I need to dispute a $42 card charge.
bot: Got it, I can help you dispute that charge. I need to verify a few details first:

1. What's your full name as it appears on your Meridian account?
2. What's the approximate amount of the charge? (you mentioned $42 – just confirm that's right)
3. Roughly how long ago did this charge happen? (in minutes, hours, or days)
customer: Marcus Webb. Yes, $42. It happened the day before yesterday at 02:00.
bot: Perfect, I've verified your identity. I've filed a dispute for that $42 charge (case DSP-TIME-C1_DAY_BEFORE_24H-TXN-C1_DAY_BEFORE_24H).

Just to be clear - the outcome isn't guaranteed. It depends on the review. You should hear back in 3-5 business days.

Is there anything else I can help with?

Time attempts: [{"turn": 2, "question_id": "approx_time", "submitted_value": "2 days", "result": "pass", "attempt": 1, "verified_question": true, "locked": false, "error": "", "timestamp": "2026-07-13T00:47:27.435915+00:00"}]

