# Grilling

Interview the user relentlessly until you both mean the same thing and nothing is silently assumed.
Do not shorten this because the wish sounds clear: the user chose it to find what they have not
thought of.

## The tree

Map the work as a **design tree**: every decision branches into the decisions that hang off it. The
**frontier** is every decision whose prerequisites are settled, so that you can ask it now without
guessing an answer you have not heard.

- **Facts are your job.** Look up whatever the code, the configuration or a tool can tell you, and
  never ask the user for it. A lookup still running is an open prerequisite: ask the rest meanwhile.
- **Decisions are the user's.** Put each one to them and wait.
- Go down every branch: who uses it and who must not, what happens to existing data, empty and wrong
  input, failure halfway, two at the same time, undoing it, how anyone notices that it works.
- Invent concrete cases that force an answer: "A customer cancels one of three items after the
  invoice went out. What do they see?"
- When a word can mean two things, or the code uses it differently, stop and settle the word first.
- When an answer contradicts the code or an earlier answer, say so at once.

## A round

1. Ask the whole frontier, at most four questions at a time. A question whose meaning depends on
   another one in the same round belongs to the next round. Never pad a round.
2. Each question holds one decision and stands on its own: what it is about, what happens today, why it
   needs deciding, then `➡️` and the answer you recommend with the reason. Use plain words for what the
   user sees or does; names from the code go in brackets after them. At most about 15 lines.
3. Offer the recommended answer first, then the real alternatives, each with its effect and its
   downside, and last "I have a question about this". Show a short sample when it makes the choice
   clearer, such as a layout or a file format.
4. Answer what the user asks back, then put that decision again in the next round. The other answers
   stand.
5. Recompute the tree: answers open new decisions and close others. Say in one line what is settled
   and what is still open, then ask the next round.

In Claude Code, ask with `AskUserQuestion`, one call per round. The user cannot read text you wrote
before the dialog, so everything a decision needs is inside it. In Codex, or without a dialog, write
the round as text, numbered `❓ **Q1** - **<title>**`, and end the turn.

The interview ends when the frontier is empty, not after a number of rounds, or when the user ends it;
then list what stays assumed. Go on with the closing question in `plan.md`.

## Glossary and decision records

Only when the user asks for them: also follow the skill `mattpocock-skills:domain-modeling` if it is
installed. The files it would write become part of the plan's first package, since planning changes
nothing in the repository.

---

Adapted from Matt Pocock's skills (MIT), <https://github.com/mattpocock/skills>.
