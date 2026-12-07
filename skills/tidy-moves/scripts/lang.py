"""Output language for the tidy-moves scripts: --lang ko | en (or the TIDY_MOVES_LANG environment variable). Default: en.

The scripts build their lines in English. With --lang ko, finished lines are turned into Korean on the way out,
both on screen and in the move log, so one table here covers every script.
Paths, file names, numbers and tier names (strong, likely, unsure) are never translated.
"""
import os, re, sys

CODE = "en"

# (English pattern, Korean replacement). Applied in order to every line written, so longer forms come first.
KO = [
    # move_paths.py: plan check
    (r"^plan: (\d+) moves, no conflicts$", r"옮길 표: \1건, 충돌 없음"),
    (r"^plan: (\d+) moves \| old missing (\d+) \| new already taken (\d+) \| listed twice (\d+) \| inside another moved folder (\d+)"
     r" \| lands in a moved place (\d+) \| into itself (\d+) \| same destination twice (\d+)$",
     r"옮길 표: \1건 | 없는 원본 \2 | 이미 있는 목적지 \3 | 두 번 적힘 \4 | 옮기는 폴더 안의 옮김 \5"
     r" | 옮기는 폴더 안으로 들어감 \6 | 자기 안으로 들어감 \7 | 같은 목적지 두 건 \8"),
    (r"^\[stop\] fix the plan first\. Moves that build on each other \(a folder and its contents, A->B then B->C\) go in separate runs\.$",
     "[멈춤] 옮길 표부터 고칩니다. 서로 얽힌 옮김(폴더와 그 안의 파일, A->B 다음 B->C)은 따로 실행합니다."),
    (r"\(the destination of (\d+) moves\)", r"(옮김 \1건의 목적지)"),
    (r"^note: one-part number names \((.*)\) look like dates and values; they are counted as look-alikes, not rewritten\.$",
     r"알림: 숫자 하나로 된 이름(\1)은 날짜나 값처럼 보여 고치지 않고 비슷한 글로 셉니다."),
    (r"^\[warning\] all (\d+) matching files were excluded\. Check the exclude list \(it is matched against the path from the root\)\.$",
     r"[경고] 제외 목록이 찾은 파일 \1개를 모두 뺐습니다. 제외 목록을 확인합니다(프로젝트 맨 위 폴더부터의 경로로 견줍니다)."),
    # move_paths.py: rewriting and checking
    (r"^path strings: ([\d,]+) in ([\d,]+) files \| look-alikes left alone ([\d,]+)$", r"경로 글: 파일 \2개에서 \1개 | 고치지 않은 비슷한 글 \3개"),
    (r"^bare names left alone: (\d+) in (\d+) files\. A file moved from the top of the root \((.*)\) is mentioned there without a folder\. Fix these by hand:$",
     r"고치지 않은 이름: 파일 \2개에서 \1개. 맨 위 폴더에서 옮긴 파일(\3)을 폴더 없이 이름만 적었습니다. 손으로 고칩니다:"),
    (r"^skipped: (.*)  \(fix these by hand\)$", r"건너뜀: \1  (손으로 고칩니다)"),
    (r"over 2 MB, treated as generated", "2MB가 넘어 생성물로 봄"),
    (r"not UTF-8, not searched", "UTF-8이 아니라 찾지 않음"),
    (r"^\[warning\] after this plan (\d+) folders would hold more than (\d+) files directly inside, more than now: (.*)\. "
     r"Put the files into the subfolders where they belong, or set \"crowded\" in the plan if this is intended\.$",
     r'[경고] 이 계획대로면 폴더 \1개의 바로 아래 파일이 \2개를 넘고 지금보다 많아집니다: \3. 파일을 맞는 하위 폴더에 넣거나, 일부러 그렇다면 옮길 표에 "crowded"를 적습니다.'),
    (r"^dry run only\. Add --apply to move\.$", "시험 실행만 했습니다. 옮기려면 --apply를 붙입니다."),
    (r"^\[stop\] move failed: (.*)\. No text was rewritten\.$", r"[멈춤] 옮기기 실패: \1. 글은 하나도 고치지 않았습니다."),
    (r"^check: syntax errors (\d+) \| missing paths (\d+)$", r"검사: 문법 오류 \1 | 없는 경로 \2"),
    (r"^Give every missing path a reason: not built yet, date in the name, archived on purpose, or really broken\.$",
     "없는 경로마다 까닭을 적습니다: 아직 만들지 않음, 이름에 날짜가 있음, 일부러 보관함, 정말 깨짐."),
    (r"^\[warning\] could not write (\d+) files \(locked or read-only\)\. They still hold old paths:$",
     r"[경고] 파일 \1개를 쓰지 못했습니다(잠김 또는 읽기 전용). 이 파일에는 옮기기 전 경로가 그대로 있습니다:"),
    (r"^tree: folders with more than (\d+) files directly inside (\d+) -> (\d+) \| folders whose name says nothing (\d+) -> (\d+)$",
     r"폴더 구조: 바로 아래 파일이 \1개를 넘는 폴더 \2 -> \3 | 이름만으로는 내용을 알 수 없는 폴더 \4 -> \5"),
    (r"^\[warning\] this plan piled files directly into (\d+) folders: ", r"[경고] 이번 옮김이 폴더 \1개에 파일을 바로 쌓았습니다: "),
    (r"^log -> ", "기록 -> "),
    (r"^page -> ", "정리 결과 쪽 -> "),
    (r"\(root\)/", "(맨 위)/"),
    # move log (.md)
    (r"^# Move log: ", "# 옮김 기록: "),
    (r"^- When: ", "- 언제: "),
    (r"^- What: (\d+) moves \| texts rewritten (\d+) \((\d+) places\) \| root math fixed in (\d+) files$",
     r"- 무엇: 옮김 \1건 | 고친 글 \2개(경로 \3개) | __file__ 위로 올라가는 코드를 고친 파일 \4개"),
    (r"^- Check: syntax errors (\d+) \| missing paths (\d+)$", r"- 검사: 문법 오류 \1 | 없는 경로 \2"),
    (r"^- Undo: (`[^`]*`) \(moves everything back and rewrites the paths again\)\.$", r"- 되돌리기: \1 (모두 원래 폴더로 돌리고 경로를 다시 고칩니다)."),
    (r"^## Before and after$", "## 정리 전과 후"),
    (r"^Before:$", "정리 전:"),
    (r"^After:$", "정리 후:"),
    (r"^\*\*Piled up by this plan\*\* \(more than (\d+) files directly inside, more than before\):$",
     r"**이번 옮김으로 쌓인 폴더**(바로 아래 파일이 \1개를 넘고 전보다 많음):"),
    (r"^## From where to where, and why$", "## 어디서 어디로, 왜"),
    (r"^\| old \| new \| reason \|$", "| 옮기기 전 | 옮긴 뒤 | 까닭 |"),
    (r"^## Texts that call the moved paths$", "## 옮긴 경로를 부르는 글"),
    (r"^\| file \| places \|$", "| 파일 | 경로 수 |"),
    (r"^## Root math fixed \(__file__ climbs\)$", "## __file__에서 위로 올라가는 코드를 고친 파일"),
    (r"^## Caught by the check \(give each a reason\)$", "## 검사가 찾은 것(하나씩 까닭을 적습니다)"),
    (r"^## Could not be written \(still hold old paths\)$", "## 쓰지 못한 파일(옮기기 전 경로가 그대로 있음)"),
    (r"^## Bare names left alone \(fix by hand; paths as they were before the move\)$", "## 고치지 않은 이름(손으로 고칩니다, 경로는 옮기기 전 기준)"),
    (r"\(glob matches 0\)", "(glob에 맞는 파일 0개)"),
    (r"\(joined\)", "(이어 붙인 경로)"),
    # tree_view.py (also inside the move log)
    (r"/   files ([\d,]+) \| folders ([\d,]+)$", r"/   파일 \1 | 폴더 \2"),
    (r"!! ([\d,]+) files directly here", r"바로 아래 파일 \1개"),
    (r"empty, name says nothing", "빈 폴더, 이름만으로는 내용을 알 수 없음"),
    (r"!! name says nothing", "이름만으로는 내용을 알 수 없음"),
    (r"(?<=\| )empty(?=$| \|)|(?<=   )empty(?=$| \|)", "빈 폴더"),
    (r"(?<=\| )archive$|(?<=   )archive$", "보관"),
    (r"^deeper folders with more than (\d+) files directly inside: (\d+)$", r"더 깊은 폴더 가운데 바로 아래 파일이 \1개를 넘는 폴더: \2"),
    (r"^folders with more than (\d+) files directly inside: (\d+) \| folders whose name says nothing: (\d+)$",
     r"바로 아래 파일이 \1개를 넘는 폴더: \2 | 이름만으로는 내용을 알 수 없는 폴더: \3"),
    (r"\((\d+) folders\)", r"(폴더 \1개)"),
    # affinity.py
    (r"^root (.*) \| places (\d+) \| files (\d+) \| threshold ([\d.]+)$", r"프로젝트 \1 | 견준 폴더 \2 | 파일 \3 | 문턱 \4"),
    (r"^\[cohesion\] average score files get from their own place \(higher = the place holds one job\)$",
     "[응집도] 파일이 지금 폴더에서 받는 평균 점수(높을수록 그 폴더가 한 가지 일만 담음)"),
    (r"\((\d+) files\)$", r"(파일 \1개)"),
    (r"^\[candidates\] (\d+) files look misplaced: ", r"[후보] 잘못 놓인 것으로 보이는 파일 \1개: "),
    (r"^  (strong|likely|unsure) \((\d+)\), showing (\d+):$", r"  \1 (\2개), 보이는 줄 \3개:"),
    (r"(strong|likely|unsure), affinity ([+-][\d.]+): ", r"\1, 연관성 \2: "),
    (r"none of the (\d+) files it names belong in (\S+?)(?=;|$)", r"부르는 파일 \1개 가운데 \2에 있는 파일 없음"),
    (r"(\d+) of the (\d+) files it names belong in (\S+?)(?=;|$)", r"부르는 파일 \2개 가운데 \1개가 \3에 있음"),
    (r"its words match (\S+): ", r"낱말이 맞는 곳 \1: "),
    (r"its words point at no place", "낱말이 가리키는 폴더 없음"),
    (r"its words point at (\S+?)(?=;|$)", r"낱말은 \1를 가리킴"),
    (r"its own folder has too few files to compare with", "지금 폴더에 견줄 파일이 너무 적음"),
    (r"it would leave (\S+): top folders usually hold different kinds of things", r"\1에서 나가게 됨: 맨 위 폴더는 보통 서로 다른 종류를 담음"),
    (r"no subfolder there clearly fits: you choose", "맞는 하위 폴더가 뚜렷하지 않음: 사람이 고름"),
    (r"a file with this name is already there", "같은 이름의 파일이 이미 있음"),
    (r"no place resembles it: you choose", "닮은 폴더가 없음: 사람이 고름"),
    (r"\(you choose a folder in (\S+)\)", r"(\1 안에서 사람이 폴더를 고름)"),
    (r"\(you choose\)", "(사람이 고름)"),
    (r"^candidates -> ", "후보 -> "),
    (r"^A person decides\. Then: ", "사람이 고릅니다. 그다음: "),
    (r"<likely rows you accept>", "<받아들일 likely 줄 번호>"),
    (r"^plan -> (.*) \| (\d+) moves \| not in the plan: none$", r"옮길 표 -> \1 | 옮김 \2건 | 표에 넣지 않은 줄: 없음"),
    (r"^plan -> (.*) \| (\d+) moves \| not in the plan: ", r"옮길 표 -> \1 | 옮김 \2건 | 표에 넣지 않은 줄: "),
    (r"^Next: (.*)   \(dry run first\)$", r"다음: \1   (먼저 시험 실행)"),
    # find_traces.py
    (r"^root (.*)$", r"프로젝트 \1"),
    (r"^\[broken hook\] a command points at a script that is not there: (\d+) \(these fail silently, fix first\)$",
     r"[끊긴 훅] 없는 스크립트를 부르는 명령: \1 (말없이 실패하니 가장 먼저 고칩니다)"),
    (r"^\[old path\] still holds an old path from the plan: (\d+)$", r"[옮기기 전 경로] 옮길 표의 옮기기 전 경로가 남은 파일: \1"),
    (r"^\[missing path\] a path in this project that does not exist now: (\d+) \(old notes, results not built yet, or really gone: give each a reason\)$",
     r"[없는 경로] 이 프로젝트의 경로인데 지금 없는 것: \1 (지난 메모, 아직 만들지 않은 결과, 정말 없어짐: 하나씩 까닭을 적습니다)"),
    (r"^Check by hand \(this tool cannot see them\): published pages, shortcuts \(\.lnk\), sync apps, and old paths in the current chat\.$",
     "손으로 확인합니다(이 도구가 볼 수 없음): 공개한 웹 쪽, 바로가기(.lnk), 동기화 앱, 지금 대화에 남은 옮기기 전 경로."),
    (r"\[memory\]", "[메모리]"),
    (r"\[instructions\]", "[지시 문서]"),
    (r"\[skills, agents, commands\]", "[스킬 · 에이전트 · 명령]"),
    (r"\[hooks, settings\]", "[훅 · 설정]"),
    (r"\[scheduled tasks\]", "[예약 작업]"),
    # rename_bare_names.py
    (r"^moved under another folder, not renamed here: (\d+) \(a joined piece such as (.*) must become (.*): fix these by hand\)$",
     r"다른 폴더 아래로 옮긴 것(여기서 고치지 않음): \1 (\2 같은 조각은 \3(으)로 바꿔야 합니다: 손으로 고칩니다)"),
    (r"^no folder or file names change in place in this plan$", "이 옮길 표에는 같은 폴더 안에서 이름이 바뀌는 폴더 · 파일이 없습니다"),
    (r"^applied: bare names as path pieces (\d+) places in (\d+) files$", r"적용함: 경로 조각으로 쓴 이름, 파일 \2개에서 \1개"),
    (r"^dry run: bare names as path pieces (\d+) places in (\d+) files$", r"시험 실행: 경로 조각으로 쓴 이름, 파일 \2개에서 \1개"),
    (r"^left alone: (\d+) other uses of the old names \(words, labels, file names, paths under another folder\)\. Look at them by hand\.$",
     r"고치지 않음: 옮기기 전 이름의 다른 쓰임 \1개(낱말, 이름표, 파일 이름, 다른 폴더 아래 경로). 손으로 봅니다."),
    (r"^outside the root: (\d+) places left alone \(they may belong to another project\)\. Look at them by hand\.$",
     r"프로젝트 밖: \1곳은 고치지 않았습니다(다른 프로젝트 것일 수 있음). 손으로 봅니다."),
    (r"^undo: python rename_bare_names\.py (.*) --undo (.*)$", r"되돌리기: python rename_bare_names.py \1 --undo \2"),
    (r"^no log_dir in the plan: no undo file is written\. Commit \(or copy the folder\) first\.$",
     "옮길 표에 log_dir이 없어 되돌리기 파일을 쓰지 않습니다. 먼저 커밋하거나 폴더를 복사해 둡니다."),
    (r"^undo: put back (\d+) files$", r"되돌리기: 파일 \1개를 되돌렸습니다"),
    (r"^undo writes under: (.*)$", r"되돌리기가 쓰는 곳: \1"),
    (r"^\[stop\] this undo file is not in the log_dir of this plan, inside its root\. Nothing was written\.$",
     "[멈춤] 이 되돌리기 파일이 이 옮길 표의 log_dir(프로젝트 안)에 있지 않습니다. 아무것도 쓰지 않았습니다."),
    (r"^\[stop\] (.*): the undo file puts back a name this plan never renamed\. Nothing was written\.$",
     r"[멈춤] \1: 되돌리기 파일이 이 옮길 표가 바꾸지 않은 이름을 되돌리려 합니다. 아무것도 쓰지 않았습니다."),
    (r"^\[stop\] (.*) is outside the root or a link\. Nothing was written\.$", r"[멈춤] \1은(는) 프로젝트 밖이거나 링크입니다. 아무것도 쓰지 않았습니다."),
    (r"^undo dry run: would put back (\d+) files\. Read the folder above, then add --apply\.$",
     r"되돌리기 시험 실행: 파일 \1개를 되돌립니다. 위 폴더를 확인한 뒤 --apply를 붙입니다."),
    (r"^\[stop\] a name is renamed two ways\. Put those moves in separate plans and run this once for each\.$",
     "[멈춤] 한 이름이 두 가지로 바뀝니다. 그 옮김들을 다른 옮길 표로 나누고 하나씩 실행합니다."),
    (r"^number names left alone \(they read as dates and values\): (.*)$", r"고치지 않은 숫자 이름(날짜나 값으로 읽힘): \1"),
    (r"^      line (\d+): ", r"      \1번째 줄: "),
    (r"^   (.*): (\d+) places$", r"   \1: \2곳"),
    (r"^\[stop\] log_dir (.*) is outside the root\. Fix the plan first\.$", r"[멈춤] log_dir \1이(가) 프로젝트 밖입니다. 옮길 표부터 고칩니다."),
    (r"^   changed since, left as it is: (.*)$", r"   그 뒤에 바뀌어 그대로 둠: \1"),
    # move_paths.py
    (r"a link, not followed \(writing it would change the file it points at\)", "링크라서 따라가지 않음(쓰면 링크가 가리키는 파일이 바뀜)"),
    (r"could not be read, not searched", "읽을 수 없음, 찾지 않음"),
    (r"^\[stop\] the root is your home folder or the top of a drive\. Point the plan at one project folder\.$",
     "[멈춤] 맨 위 폴더가 홈 폴더이거나 드라이브 맨 위입니다. 옮길 표가 프로젝트 폴더 하나를 가리키게 합니다."),
    (r"^also rewrites files outside the root that match: ", "프로젝트 밖에서 이것과 맞는 파일도 고칩니다: "),
    (r"^\[stop\] every old and new path must be inside the root\. Fix the plan first\.$",
     "[멈춤] 옮기기 전과 후의 경로는 모두 프로젝트 안이어야 합니다. 옮길 표부터 고칩니다."),
    (r"\(outside the root\)", "(프로젝트 밖)"),
    (r"^\[stop\] the log folder and the plan file must not sit inside a folder this plan moves\. Put them elsewhere first\.$",
     "[멈춤] 기록 폴더와 옮길 표 파일은 이 표가 옮기는 폴더 안에 있으면 안 됩니다. 먼저 다른 곳에 둡니다."),
    (r"\(the disk spells it with other capitals\)", "(디스크에는 대소문자가 다르게 적혀 있음)"),
    (r"^\[stop\] could not write the undo plan into (.*) \((.*)\)\. Nothing was moved\.$",
     r"[멈춤] 되돌리기 표를 \1에 쓰지 못했습니다(\2). 아무것도 옮기지 않았습니다."),
    (r"^\[warning\] could not read (\d+) files \(not UTF-8 or locked\)\. They may still hold old paths:$",
     r"[경고] 파일 \1개를 읽지 못했습니다(UTF-8이 아니거나 잠김). 옛 경로가 남아 있을 수 있습니다:"),
    (r"\(not UTF-8 or could not be read\)", "(UTF-8이 아니거나 읽을 수 없음)"),
    (r"^## Could not be read \(may still hold old paths\)$", "## 읽지 못한 파일(옛 경로가 남아 있을 수 있음)"),
    (r"Moved back what was already moved\.", "이미 옮긴 것은 되돌렸습니다."),
    (r"Could not move back: ", "되돌리지 못함: "),
    (r"The undo plan stays in the log folder: take out the moves that did not happen, then run it with --apply\.", "되돌리기 표는 기록 폴더에 남겼습니다. 옮기지 못한 줄을 지운 뒤 --apply로 돌립니다."),
    (r"^\[stop\] move failed: (.*) \((.*)\)\. (.*) No text was rewritten\.$", r"[멈춤] 옮기기 실패: \1 (\2). \3 글은 고치지 않았습니다."),
    (r"^   and (\d+) more files$", r"   그 밖의 파일 \1개"),
    (r"\(hidden: looks like a key\)", "(가림: 키처럼 보임)"),
    (r"^\[warning\] could not write (\d+) files, they keep the old names:$", r"[경고] 파일 \1개를 쓰지 못했습니다. 그 파일에는 옛 이름이 그대로 있습니다:"),
    # relation_table.py
    (r"^Cannot see: paths passed in as function arguments, path variables made in another file, folder names glued from pieces\.$",
     "볼 수 없는 것: 함수 인자로 받는 경로, 다른 파일에서 만든 경로 변수, 조각을 이어 붙인 폴더 이름."),
    (r"^no table markers in: (.*) \(add (.*)\)$", r"표 표식이 없는 파일: \1 (\2를 넣습니다)"),
    (r"^written: nothing changed$", "씀: 바뀐 표 없음"),
    (r"^written: ", "씀: "),
    (r"^stale tables: (.*) \(run again with --write\)$", r"코드와 다른 표: \1 (--write로 다시 실행합니다)"),
    (r"^tables match the code$", "표가 코드와 같습니다"),
    (r"^\[stop\] no such data folder under the root: ", "[멈춤] 프로젝트에 이 자료 폴더가 없습니다: "),
    # project_map.py
    (r"^\[stop\] no map yet\. Build it first: ", "[멈춤] 아직 지도가 없습니다. 먼저 만듭니다: "),
    (r"^map -> (.*) \| items (\d+) \| blank notes (\d+) \| moved (\d+) \(not found now: (\d+)\)$",
     r"지도 -> \1 | 항목 \2 | 설명 빈칸 \3 | 옮긴 항목 \4 (지금 없는 항목: \5)"),
]
_KO = [(re.compile(p, re.M), r) for p, r in KO]


def pick(argv):
    """Take --lang ko|en out of argv (in place) so the scripts never see it. Falls back to TIDY_MOVES_LANG."""
    global CODE
    code = os.environ.get("TIDY_MOVES_LANG", "en")
    if "--lang" in argv:
        i = argv.index("--lang")
        code = argv[i + 1] if i + 1 < len(argv) else code
        del argv[i:i + 2]
    CODE = "ko" if code.lower().startswith("ko") else "en"
    return CODE


def text(s):
    """The same text in the chosen language. English text passes through unchanged."""
    if CODE != "ko" or not s:
        return s
    for p, r in _KO:
        s = p.sub(r, s)
    return s


class _Out:
    def __init__(self, stream):
        self.stream = stream

    def write(self, s):
        return self.stream.write(text(s))

    def __getattr__(self, name):
        return getattr(self.stream, name)


def install(argv=None):
    """Pick the language from argv and translate what this process prints from now on."""
    pick(sys.argv if argv is None else argv)
    if CODE == "ko":
        sys.stdout, sys.stderr = _Out(sys.stdout), _Out(sys.stderr)
