# Naming: the surface for people, the depth for Claude

A name is the sign on the door. Someone who has never seen the folder should guess what is inside from the name alone.

## 0. Two layers

Claude does the work; people do the finding. People also notice when Claude goes the wrong way, and people are the ones
who look at the folder when it is shown to someone else. So the surface follows people.
The depth that helps Claude work (what it holds, who reads it, what breaks) goes where people rarely read: README tables and the project map.

| layer | who looks | rule | example |
|---|---|---|---|
| folders under a top folder (surface) | people, in a file browser | **one or two words**, short. A number in front only when order means something | `2_orders`, `checklists`, `sources` |
| README tables, project map (depth) | Claude reads these first | long: what it holds, who writes and reads it, what breaks if it moves | "order exports, price checks (currency, tax, rounding), address fixes..." |
| file names | mostly Claude and tools | `job_target`, long and exact is fine (32 to 50 characters) | `orders_build_monthly_report.py` |
| raw downloads | almost never opened | `source-what_YYYYMMDD` | `bank-payout-export_20261101` |
| archive folders | almost never opened | `what_reason_YYYYMMDD` | `site-v4-drawers_old_20261101` |

Why (what well-kept repositories do):
- Anthropic claude-cookbooks, openai-cookbook and Hugging Face transformers keep top folders to one or two words (`tool_use`, `evals`, `models/bert`) and put the detail in long file names (`How_to_handle_rate_limits.ipynb`, `modeling_bert.py`).
- Cookiecutter Data Science does not number its standard folders. Only notebooks that run in order get numbers.
- Deep context lives in documents such as README, AGENTS.md, CLAUDE.md and llms.txt, not in folder names.
- Folder names stack inside every path. The classic Windows limit is 260 characters, so long surface names break deep paths first.

## 0.5 Language: the user's language, except where a tool fixes the name

- Folder and file names a person sees are written in the language the user speaks with Claude. A Korean user gets `주문`, `원본`, `점검표`; an English user gets `orders`, `sources`, `checklists`.
- Keep the name a tool, a host or a web address looks for: `.claude`, `.github`, `functions`, `public`, `node_modules`, a folder whose name appears in a URL (`img`, `guide`), and any folder a config or a framework names. List them in the README's "what must not move" and leave them as they are.
- Do not mix languages inside one level. If a tool forces one English sibling, the others stay in the user's language and the README says why the odd one is English.
- Write README tables, the project map and the move log in the user's language too.

## 1. Surface names: one main word, context only when needed

| put in | meaning | example |
|---|---|---|
| main word | the one noun that best stands for what is inside | `ranking`, `invoices`, `shipping` |
| context (only when needed) | where it is used, when a sibling folder would look the same | `for_guide`, `for_quiz` |
| number (only when there is an order) | the work order; paired top folders use the same number | data made by `scripts/3_ranking` lives in `data/processed/3_ranking` |

Do not glue verbs (`-score-and-compare`) or content lists (`-signs-links-photos`) onto surface names. Write those in the README table's "job" column.

## 2. Remove the machine-made feel: names a person would write

| avoid | why | instead |
|---|---|---|
| manage, system, integrated, solution, module, resource, util, core | fits anything, so it tells nothing apart | what it actually does or holds (fetch, list, checklist) |
| common, misc, other, stuff, new folder, final, final2 | a sign that sorting was given up | the real name of what is inside. Needing "misc" means the rule is wrong |
| jargon in names people see (artifact, output, deliverable) | stiff or insider talk | raw, result, check page |
| unexplained short forms alone (OSM, v2) | a newcomer cannot read them | the full word. Short forms are fine inside file names |
| adjectives (perfect, smart, efficient) | advertising | drop them, or use a fact (date, version, count) |
| sentence names, more than three words glued | long, and cut off in file browsers | one or two nouns |

Hand-written names are short nouns. Use the name people actually say (if the user calls it "the library", name it that).

## 3. Clean levels: pencils on the desk, clothes in the wardrobe

```
dressing room - wardrobe - clothes - trousers, sweaters
top folder    - subfolder - file
```

One level is split by one rule. Check six things:
1. **No overlaps**: one file fits exactly one place. If it fits two, two rules are mixed.
2. **No gaps**: every file has a place. Needing "misc" means the rule must change.
3. **Same level, same rule**: siblings are split the same way (all by job, or all by source).
4. **Narrower going down**: a child name is more specific than its parent. Do not repeat the same word.
5. **Two levels under a top folder at most**: deeper than that, split the top folder instead of making names longer.
6. **About ten per level**: more than that, group more broadly (Johnny.Decimal: "no more than 10").

## 4. Order of work

1. Run `affinity.py` to see which folder each file is closest to.
2. Write two or more name candidates per folder. Cut surface names to one or two words.
3. **Human test**: show only the surface names and ask "where would this file be?" five times. Rename only the folders behind wrong answers (human axis score, `review.md` section 2).
4. When someone asks "what is that?", the main word is missing. Before adding context to the name, see if the README table can explain it.
5. Last, check the names against the avoid list above.
