---
name: ask-market
description: Answer questions about how Indian stocks, Nifty, Bank Nifty or gold behaved in the past, using real daily prices from the user's Kite CLI. Use for "what does X usually do after Y", "what if I'd invested every time Z", "which stocks recovered fastest", or comparing stocks. Not for live prices, orders or advice.
---

Run `ask-market "<the user's question, in their own words>"` and show its output as it is.

- Never work out or change a number yourself. If the user wants a different test, ask the tool a new question.
- Point out the "What I tested" line if it differs from what the user meant.
- Keep its warnings. Don't turn a result into advice.
- If it can't answer, say so. Don't answer from memory.
- If it says prices are missing, suggest `ask-market update`. Only the user logs in to Kite.
