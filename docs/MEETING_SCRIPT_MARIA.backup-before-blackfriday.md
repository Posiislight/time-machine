# Meeting script: Maria, Monday 21 December

**Private. Don't commit this file. The repo link goes to Maria.**

The demo in one line: *an agent updates a real Shopify store, one price is badly wrong, Maria buys at that price, and we undo only that one change.*

Lines in quotes are what you say. Everything else is what you do.

---

## 1. Opening (2 min)

"Hey Maria, how are you doing? How are things going with Maritime?"

Let it run naturally. Then:

"I appreciate you making the time. I want to show you something I've been building, and then I'd like your view on whether it could fit into Maritime. You'll be part of the demo, so keep your phone nearby."

Share your slides.

## 2. Slide 1: What happens when an AI agent makes a mistake? (1 min)

"I've been thinking about what happens when an agent gets something wrong. I don't mean when it crashes. I mean when it succeeds at the wrong thing."

"Say an agent is running a sale on a Shopify store. It changes a few prices, and one of them is wrong. Nothing errors. The agent says it's done. And customers are already buying."

"Restarting the agent doesn't fix that. Restoring its computer doesn't either, because the price isn't on the computer. It's on Shopify."

"So the question I got stuck on was: how do you undo only what the agent got wrong, and leave everything else alone?"

## 3. Slide 2: Introducing Time Machine (1 min)

"That's what Time Machine does. It sits between the agent and its tools. Before each action runs, it writes down what's about to change and what was there before."

"So when something goes wrong, you can see every action, pick the bad one, preview exactly what undoing it would change, and then undo it. Afterwards it reads the value back to check it really worked."

"And some things can't be undone, like a sent email. It tells you that plainly instead of pretending."

## 4. Slide 3: Where it could fit into Maritime (1 min)

Visual: Agent → Time Machine → Maritime computer and other tools

"Maritime gives agents real computers, and you already have snapshots. Snapshots bring back the machine. I think of this as the other half: bringing back what the agent changed on other people's servers."

"I'm not assuming how it should plug in. I'd like to get your view on that after the demo."

"Let me show you. This is a real Shopify store, and the agent worked on it from a Maritime computer."

---

## 5. The demo (7 min)

**Timed on the real store, 17 December.** The agent needs about 8½ minutes to change the three prices (19 steps, one every ~15 seconds), so it can never run live inside your 7 minutes. **Start it 20 minutes before the call** and let it finish. Undo itself takes about 10 seconds.

| Step | What | Time | Running total |
|---|---|---|---|
| 1 | What the agent was asked | 0:45 | 0:45 |
| 2 | What it did (the wrong price) | 1:00 | 1:45 |
| 3 | Maria buys the espresso machine | 2:00 | 3:45 |
| 4 | The question | 0:30 | 4:15 |
| 5 | Preview | 0:45 | 5:00 |
| 6 | Undo and check Shopify | 1:00 | 6:00 |
| 7 | What it leaves to a person | 0:30 | 6:30 |
| | Spare | 0:30 | 7:00 |

**Update, 18 December: the agent now takes about 2½ minutes (was 8½).** Last run on the real store: 2 min 36 s, 12 steps, no stops. The undo takes 8 to 11 seconds. If you want it live on screen, start it as soon as the demo begins and narrate while it works (what it was asked, what Time Machine is recording). Then: agent 2:40, show the wrong price 0:30, Maria buys 2:00, question and preview 0:50, undo and check 0:40 = 6:40, with 20 seconds spare. Safer: still run it before the call, as the table above says.

**Maritime computer wear:** Maritime's desktop helper leaks about one display connection per action. After roughly 250 actions the computer starts returning 502 errors for everything. One run is about 40 actions, so **restart the demo computer (sleep and wake) every 3 practice runs, and once right before the real demo.** Check with a quick agent run that nothing is stuck.

If Maria's checkout takes longer than 2 minutes, say "I'll buy it for you" and place the order yourself (30 seconds). That is your safety valve.

*The agent must be finished before Maria buys. If her order lands while the agent is still working, the run stops and waits for approval, and the kettle price never gets set.*

### Step 1: What the agent was asked to do (0:45)

Show the Shopify products page.

"This is a real Shopify store that I own, in test mode. I asked an agent to put three products on sale at 10% off. It opened Shopify in a browser on one of your computers, and changed each price and pressed Save, the way a person would."

### Step 2: What it did (1:00)

Show Time Machine.

"Here's everything it changed. The grinder, the kettle, and the espresso machine. The old and new prices come from Shopify itself, not from what the agent says it did."

Point to the espresso machine: **349.00 → 31.41**.

"And there's the problem. 10% off $349 is $314.10. I put a typo in the instructions on purpose, and the agent did exactly what it was told."

### Step 3: Maria buys something (2:00)

Paste the store link and the store password in the chat.

"Maria, could you open that and buy the espresso machine? It's in test mode, so use the test card I've put in the chat. Nothing is charged."

Wait for her order to appear in Shopify.

"There you are. You've just bought a $349 machine for $31.41. Good deal."

### Step 4: The question (0:30)

**Slow down here. This is the moment that matters.**

"So what do we do now? Restoring a snapshot of the computer changes nothing, because the price is on Shopify. And I don't want to undo everything. The other two prices are right, and you've placed an order."

"I only want to undo one thing."

### Step 5: Preview (0:45)

Select the espresso machine change and open the rollback preview.

"This is a preview. Nothing has happened yet. One action will be undone. The price goes from $31.41 back to $349. Everything else stays."

Stop talking. Let her read it.

### Step 6: Undo it (1:00)

Click **Confirm rollback**, then refresh Shopify.

"The espresso machine is back to $349. The grinder and the kettle are still on sale. And your order is still there, Maria, at $31.41."

"Time Machine didn't assume that worked. It read the price back from Shopify and checked it."

### Step 7: What it leaves to a person (0:30)

"Whether I honour your $31.41 order is my decision, not the agent's. Time Machine doesn't touch it."

"That's the idea. Undo the mistake, keep everything else, and be honest about what can't be undone."

### If something breaks

| What breaks | What you do |
|---|---|
| Her checkout is fiddly | Place the order yourself. "I'll buy it for you." |
| Shopify asks the agent to prove it's human | Do the demo on your own test shop, Northwind |
| Nothing loads | Play the backup recording. "Here's the same run from earlier." |
| The agent run says "failed" or is still going when you check | It takes about 9 minutes. Run `python scripts/shopify_demo.py start` again (it resets the prices first). If less than 9 minutes remain, use the backup recording |
| The agent stops and says "Needs your approval" | Don't click Approve. Stop it, run `start` again. An approved wrong-word stop used to make the step un-undoable; this is fixed, but a fresh run is cleaner |
| Undo says "Conflict detected" | That is the product working: someone changed the price after the agent. Say so, then restore it by hand in Shopify |
| Undo seems to do nothing | Click it once more. Then read the result line aloud |

---

## 6. Get her reaction (3 min)

"That's the prototype. I'll send you the repo and a short video after this."

"What stood out to you? And what would you have done differently?"

**Then stop talking.** If she's brief: "Could you say more about that?"

## 7. How Maritime handles this today (4 min)

"How do you currently think about recovering when an agent does something it shouldn't have?"

Listen for: what snapshots cover, whether customers have asked for this, and what happens to changes made outside the computer.

"Looking at what I've shown you, where would something like this sit in your architecture?"

## 8. How it could plug in (3 min)

"I can see three ways to do it:"

- "**An SDK**, where developers wrap the actions they want to be able to undo."
- "**Through MCP**, which is how the demo works. The agent connects to Time Machine, and Time Machine connects to your tools."
- "**Inside your runtime**, so every Maritime computer has it without any setup."

"Given how Maritime is built, which makes the most sense to you?"

If she suggests a fourth way, follow hers.

## 9. What would need to be true (2 min)

"What would you need to see working before you'd consider something like this?"

Write her answer down word for word. Then:

"If I could show you that, would it be enough to take the next step?"

## 10. Working together (3 min)

"I built this on my own, but it would be much better built against how Maritime really works. I'd like to work on it with you."

Pause. If she's positive:

"We could start small. One workflow, one integration, and a clear test for whether it worked. I'll write up the scope, timeline and cost on one page, and you can decide from there."

Only if **she** brings up hiring: "I'd be open to that too, if there's a fit."

## 11. Close (1 min)

"What's the most useful next step from here?"

Before you hang up, agree **who does what, by when**.

"Thanks, Maria. I'll send you a summary today."

---

## Hard questions

**"Why not just use snapshots?"**
"Use both. A snapshot brings the computer back, but the price was on Shopify. This fixes what changed there."

**"What if someone changed the prices after the agent did?"**
"It stops and tells you there's a conflict. It won't overwrite someone else's change."

**"Does it work with any website?"**
"The agent can use any website. An exact undo needs a way to read the old value and write it back. Shopify works because it has an API. Where there isn't one, it says the outcome wasn't checked instead of guessing."

**"What about shell commands?"**
"They're recorded, but not undone. That's where building this into your runtime would help most."

**"Can agents hosted on Maritime use it today?"**
"Not yet. It runs on my machine. That would be the first piece of an integration."

**"Was that mistake real?"**
"I planted it. The recording, the undo and the check afterwards are real."

## Don't say

- "It can undo anything on any website."
- "It's ready for production."
- "It rewinds the agent." It rewinds the agent's *actions*, not its memory.

---

## Checklist

**By Friday**
- [ ] Shopify store, app and three products set up
- [ ] Signed in to Shopify on the demo computer
- [ ] First full run, with a test order

**Weekend**
- [ ] Five clean runs in a row
- [ ] Someone else buys from their own phone, to test the password and test card
- [ ] Backup recording made
- [ ] Northwind backup demo run once
- [ ] Slides match sections 2 to 4
- [ ] Repo checked: what you want Maria to see is pushed, and private notes are not

**20 minutes before the call**
- [ ] Time Machine server running from the shopify-demo folder (`python server.py`)
- [ ] Demo computer is still signed in to Shopify (open the Maritime link, look, click Done)
- [ ] Start the agent: `python scripts/shopify_demo.py start`. Open the dashboard link it prints
- [ ] At the 9 minute mark: all three prices changed (31.41, 116.10, 71.10), status "completed"

**One hour before**
- [ ] Store password (Shopify admin, Online Store, Preferences) and test card number `1` ready to paste
- [ ] Store link, store password and test card ready to paste
- [ ] Laptop set not to sleep, notifications off

**Same day, after**
- [ ] Send the summary: her feedback, the integration idea, what she needs to see, who does what by when
