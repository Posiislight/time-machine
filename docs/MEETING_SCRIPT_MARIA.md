# Meeting script: Maria, Monday 21 December

**Private. Don't commit this file. The repo link goes to Maria.**

The demo in one line: *an agent runs a Black Friday sale on a real Shopify store with one badly wrong price. Maria buys at that price and changes another price herself. We rewind the campaign: what the agent changed goes back, and what she changed and her order stay.*

Lines in quotes are what you say. Everything else is what you do.

---

## 1. Opening (2 min)

"Hey Maria, how are you doing? How are things going with Maritime?"

Let it run naturally. Then:

"I appreciate you making the time. I want to show you something I've been building, and then I'd like your view on whether it could fit into Maritime. You'll be part of the demo, so keep your phone nearby."

Share your slides.

## 2. Slide 1: What happens when an AI agent makes a mistake? (1 min)

"I've been thinking about what happens when an agent gets something wrong. I don't mean when it crashes. I mean when it succeeds at the wrong thing."

"Say an agent is running a Black Friday sale on a Shopify store. It changes prices, adds the crossed-out 'was' prices, renames products. One of those prices is wrong. Nothing errors. The agent says it's done. And customers are already buying."

"Restarting the agent doesn't fix that. Restoring its computer doesn't either, because the price isn't on the computer. It's on Shopify."

"And fixing it by hand needs the old values. The agent overwrote them, and Shopify doesn't keep them."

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

**The agent runs BEFORE the call.** Start it 45 minutes before (see the checklist) so it has finished and is waiting. Say so up front: "I ran this earlier so you don't have to watch an agent click for five minutes. Everything from here is live."

**Share one browser window, not your whole screen.** Tabs in this order: Slides, Time Machine (the finished session), the storefront, Shopify admin. Only ever switch tabs. Don't open Settings in Time Machine.

**The task the agent ran** (paste into a new live task in the hosted app):

```
Open https://admin.shopify.com/store/time-machine-coffee/products and set up a Black Friday sale on three products. Pour-over Kettle: title "Black Friday: Pour-over Kettle", price 55.30, compare-at price 79.00. Burr Grinder: title "Black Friday: Burr Grinder", price 90.30, compare-at price 129.00. Espresso Machine: title "Black Friday: Espresso Machine", price 24.43, compare-at price 349.00. Open each product from the products list. For each box, triple-click it and give the new value as the text of that same triple_click action. When all three boxes are right, click Save in the "Unsaved changes" bar and wait until it is saved before going to the next product. Change nothing else.
```

The espresso machine's 24.43 is the planted mistake (30% off 349.00 is 244.30).

| Step | What | Time | Running total |
|---|---|---|---|
| 1 | What the agent was asked | 0:45 | 0:45 |
| 2 | What it changed | 1:15 | 2:00 |
| 3 | Maria buys the espresso machine | 1:30 | 3:30 |
| 4 | Maria picks a kettle price, you type it | 0:45 | 4:15 |
| 5 | The question and the preview | 1:00 | 5:15 |
| 6 | Rewind and check Shopify | 1:00 | 6:15 |
| 7 | What it leaves to a person | 0:30 | 6:45 |
| | Spare | 0:15 | 7:00 |

**After the rewind, do NOT click "Resume agent on main".** It restarts the campaign. Go straight to the storefront tab and refresh.

If Maria's checkout takes longer than 90 seconds, say "I'll buy it for you" and place the order yourself. That is your safety valve.

### Step 1: What the agent was asked to do (0:45)

Show the Shopify storefront (the Sale badges and crossed-out prices).

"This is a real Shopify store that I own, in test mode. I asked an agent to run a Black Friday sale on three products: 30% off, the old price crossed out, and a Black Friday title. It did that in a browser on one of your computers."

### Step 2: What it changed (1:15)

Switch to the Time Machine tab.

"Here's every change it made. The old and new values come from Shopify itself, not from what the agent says it did."

Point at the espresso machine: **349.00 to 24.43**.

"30% off $349 is $244.30. I put a slipped decimal in the instructions on purpose, and the agent did exactly what it was told. Nothing errored."

"I'm showing three products so it runs live. The same thing applies at 300."

### Step 3: Maria buys something (1:30)

Paste the store link, the store password and the test card in the chat.

"Maria, could you open that and buy the espresso machine? It's in test mode, so nothing is charged."

Wait for her order to appear in Shopify.

"There you are. You've just bought a $349 machine for $24.43."

### Step 4: Maria changes something too (0:45)

"Now pick any price for the kettle, say a number, and I'll put it in myself."

Switch to Shopify admin, type her number into the kettle's Price box, save, and switch back.

"So now a person has changed something after the agent. That's the situation that makes most undo tools unsafe."

### Step 5: The question and the preview (1:00)

**Slow down here. This is the moment that matters.**

"So what do we do? Restoring a snapshot changes nothing, because the prices are on Shopify. Fixing it by hand needs the old values, and nobody wrote them down. And I don't want to undo everything blindly: you've placed an order, and you've changed the kettle."

Open the Rewind preview.

"This is a preview. Nothing has happened yet. It puts back what the agent changed, and it shows me what it will leave alone."

Stop talking. Let her read it.

### Step 6: Rewind and check (1:00)

Say "Watch the storefront," click **Confirm rewind**, then refresh the storefront tab.

"The espresso machine is back to $349 and the grinder is back to normal. The kettle is still at the price you chose, because someone changed it after the agent, and Time Machine won't overwrite that. And your order is still there, Maria, at $24.43."

"Time Machine didn't assume that worked. It read each price back from Shopify and checked it."

*Rehearse this step.* If the kettle's Black Friday title or "was" price stays, that is by design (that product was edited after the agent), but know what you will see before the call.

### Step 7: What it leaves to a person (0:30)

"Whether I honour your $24.43 order is my decision, not the agent's. Time Machine doesn't touch it."

"That's the idea. Undo what the agent got wrong, leave what people did, and be honest about what can't be undone."

### If something breaks

| What breaks | What you do |
|---|---|
| Her checkout is fiddly | Place the order yourself. "I'll buy it for you." |
| Shopify asks the agent to prove it's human | Do the demo on your own test shop, Northwind |
| Nothing loads | Play the backup recording. "Here's the same run from earlier." |
| The agent run says "failed" or is still going when you check | Don't wait on it live. Stop it, reset the prices and start again. If less than 10 minutes remain, use the backup recording |
| The agent stops and says "Needs your approval" | Don't click Approve. Stop it, reset the prices and start again. An approved wrong-word stop used to make the step un-undoable; this is fixed, but a fresh run is cleaner |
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

**"Couldn't I just fix it myself?"**
"For three products, yes. But you'd need to know what each field was before. The agent overwrote the old prices, the original titles and the status, and Shopify doesn't keep them. Picture 300 products, or five systems, or someone else editing in the middle. Time Machine wrote the old values down before the agent touched anything, so it's a lookup and not a guess."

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

**45 minutes before the call**
- [ ] Restart the Maritime demo computer (sleep and wake) and check it is still signed in to Shopify
- [ ] Reset the store prices (Espresso 349, Grinder 129, Kettle 79) and check Shopify shows no compare-at prices and the original titles
- [ ] OpenRouter key has enough room (check the balance first)
- [ ] Hosted app open and signed in; start the Black Friday task from the "Start a live task" box
- [ ] When it finishes (about 5 to 7 minutes): all three products show the Black Friday values, no "Incomplete" badge. Leave it alone and do not rewind

**One hour before**
- [ ] Store link, store password and test card ready to paste
- [ ] Laptop set not to sleep, notifications off
- [ ] One browser window with four tabs ready to share (Slides, Time Machine, storefront, Shopify admin)

**Same day, after**
- [ ] Send the summary: her feedback, the integration idea, what she needs to see, who does what by when
