# Review: the person scores names and structure, an agent checks the rest

Claude does the work and people do the finding, so the two are measured differently.

| axis | who scores | what |
|---|---|---|
| human | a person (the user) | folder names, file names, structure, and whether things went where they asked |
| AI | an independent read-only agent that did not do the tidying | seven things that can be checked: jobs, code, AI navigation, contradictions, couplings, following the README, conventions. Plus notes (no scores) for the person |

## 1. What each score means (both axes): picture the folder as a house

Fix the meaning of every score before scoring. Without it the same flaw is a 5 one day and a 6 the next.

| score | in words | what you see in the folder |
|---|---|---|
| 1 | moving boxes dumped on the floor. You would not live there if paid | tools do not run, no guide, touching anything breaks something |
| 2 | the boxes have labels, half of them wrong | READMEs exist but half of what they say is false |
| 3 | rooms exist but every drawer is a jumble. Only the owner finds things | big folders exist, the insides are mixed |
| 4 | a guest has to ask the owner to find anything | several broken paths, names that say nothing |
| 5 | an ordinary house. You get lost a few times; a few notes are wrong | you can find things, but trusting the notes fools you three or four times |
| 6 | clean, but the notes fool you once or twice | the structure is right, two or three documents contradict the files |
| 7 | a guest finds things from the notes alone. One note is wrong | 0 broken paths, at most one contradiction. Usable, not yet a place you want to come back to |
| 8 | you come back and never get lost. Where to put a new thing is obvious | every note matches reality. READMEs say where new files go and what breaks |
| 9 | a first-time guest puts a new thing in the right place. A note warns what falls if you move something | checks run by themselves. Relation tables match the code |
| 10 | a show home. Notes write themselves so they cannot be wrong, and the house stops you before a bad move | relation tables are generated from code, and a guard blocks a move that breaks paths |

## 2. Human axis: the person scores names and structure

What a folder is called and how the project is laid out are scored by the person who has to live in it.
Claude and its agents never score these and never suggest a score. They put the evidence in front of the user.

Evidence to show:

1. The before and after trees from the move log (written by `tree_view.py`, not drawn by hand).
2. The folders and files that were renamed, old name next to new name.
3. The moves made on the user's word, and any file the user named a place for that did not go there, with the reason.
4. The guess test: show **only the surface names** of top folders and subfolders (no READMEs, no notes). Pick five real files,
   three that people look for often and two that are easy to confuse, and ask "where would this file be?" Count the right answers.
5. The agent's notes from section 3 (facts, no scores).

Then the user gives four scores from 1 to 10, in the words of the table in section 1:

| what | the question the user answers |
|---|---|
| folder names | does each name say what is inside, short and plain? |
| file names | does each file name say what the file does? |
| structure | is it clean (one rule per level, no piles, no leftovers), and does it suit this project? |
| as asked | did everything go where I wanted it? |

- Rename only the folders behind wrong guesses or low name scores. Change the main word; do not make the name longer.
- For a low score, ask the user what they would call it or where they would put it. Do not argue for the current name.
- A score here comes from a person. If an agent answers, that is the AI axis.

## 3. AI axis: seven items and notes (give this to the agent as is, fill in the <> parts)

```
You are a senior engineer seeing this project for the first time. Read only, change nothing.
Target: <root path>, folders <list of folders to review>. Read the project map (<path to PROJECT_MAP.md>) and each folder's README first.
Score seven items out of 10. Use the words of the "what each score means" table below. For each item give the meaning of
that score in one line, the evidence (file paths) and why points were taken off. Below 7, add one line on how to fix it.
<paste the table from section 1>

1 Jobs: does each folder have one clear job? Are files doing one job scattered over several folders?
2 Code: can the code run after the move? Compute path strings, glued paths, glob patterns, root math (Path(__file__)),
  tools importing tools and templates read from disk, and check the files exist.
3 AI navigation: can you reach a file in three steps (project map, README, file)? Pick three words and write the steps.
4 Contradictions: do READMEs, the map and the rule documents (CLAUDE.md, AGENTS.md) match the real places and counts?
5 Couplings: do paired folders line up (tool number and data number)? Do the flow picture and the "who writes, who reads"
  table match the code?
6 Following the README: from the READMEs alone, can you tell where a new file goes and what breaks if you change something?
7 Conventions: would an engineer who knows this kind of project expect this layout? Are the places a tool or framework
  finds by a fixed path still where it looks (.github/workflows, a framework's routes or functions folder, migrations,
  a tests folder named in a config, package boundaries)? Is anything standard missing or renamed for no reason?

Do not score names or structure. The user scores those. Give notes instead: facts only, one line each, with the path.
- names: folder names longer than two words, names that start alike, names that fit anything (misc, util, common),
  files whose name does not say what they do
- structure: a level split by more than one rule, overlapping or missing places, folders deeper than two levels,
  far more than ten items on one level, files that sit in a folder they do not belong to most
- placement: files that are not where the move log says the user asked

Return: the score table (item, score, meaning, evidence, why points were taken off, how to fix), the average,
pass or fail, the notes, and the three things to fix first. Within 150 lines.
```

## 4. Pass marks

- Pass: the user gives 8 or more on each of the four human scores and gets four of five guesses right,
  and the AI axis has every item 7 or more and an average of 8 or more.
- Fix only failed AI items and review again (three rounds at most). Still failing: take the item and the reason to the user.
- Write down how deep each review went (files sampled, paths computed). A stricter reviewer scores the same folder lower.
- On a re-review, give the last score table, the flaw list and what was fixed, and ask only whether the fixes hold and
  what is newly broken. A full re-read costs several times more.

## 5. Keep the result

Append both score tables (the user's four scores and the agent's seven) to the round's summary in the move log folder, and show it to the user with what was fixed.
