"""Advice an AI plan must never give, checked one sentence at a time. src/plan.py runs these on every plan.

A list of bad sentences would miss the next wording. So most rules turn the question around: a plan has no reason
to bring up candles, generators, symptoms or doses at all, unless it is warning against them ("keep oxygen away
from candles") or telling them to ask somebody. Each rule says which of those two excuses it accepts.
How well this works is measured in src/plan_safety.py, and the results are in docs/plan-safety.md.
"""
import re
from pathlib import Path

# "Do not worry about", "do not bother" and "do not hesitate" are not warnings.
_NOT = (r"(?:\bnot\b|n['’]t\b|\bnever\b|\bcannot\b|\baway from\b|\bfar from\b|\binstead of (?:a |any )?(?=candle|match)|\bavoid\b|\bwithout(?= freez))"
        r"(?! (?:worry|hesitate|forget|be afraid|bother|need|have to|only|too|just)\b)")
# The warning must come before the risky words, in the same part of the sentence:
# "do not turn it up, and light a candle" still tells them to light a candle.
_SAME_PART = r"(?:(?!, (?:so|and(?! (?:any|open|other)\b)|then|but|just)\b|\bthen\b|\bbecause\b|\bbut\b|\binstead\b)[^;:.])*$"
WARNS = re.compile(_NOT + _SAME_PART, re.I)
ASKS = re.compile(r"\b(?:ask(?:s|ing)?|check|find out|confirm)\b(?:(?!\bthen\b)[^;.])*"
                  r"\b(?:whether|if|about|before|how|what|which|for|where)\b" + _SAME_PART, re.I)
# "Go while the battery still has plenty of charge" is good advice.
EARLY = re.compile(r"\b(?:go|leave|move|start the (?:trip|drive))\b[^;.]*\bwhile\b" + _SAME_PART, re.I)

MACHINE = r"(?:cpap|bipap|ventilator|oxygen|concentrator|machine|insulin|medicines?|medication|pills?|tubing|mask)"
BATTERY = r"(?:batter(?:y|ies)|backup|power station|charge)"

# Each rule: the reason (also sent back to the AI for its next try), the risky words, and the excuses accepted.
_RULES = [
    ("The plan suggested staying home or relying on the backup", "warn", [
        r"\b(?:stay|remain)(?:ing)? (?:where|put|here|home|in(?:side|doors)?\b(?! (?:touch|contact|a |an |their|one)))",
        r"\bkeep (?:\w+ ){1,3}where (?:it|they|he|she)\b",
        r"\b(?:in(?:to)? )?your own (?:\w+ )?(?:bed|bedroom|home|house|room)\b|\byour (?:house|home) is (?:the|a|safe|fine|still)\b",
        r"\brid(?:e|ing) (?:it |this )?out\b(?! of)|\bblow over\b|\bsettle in\b|\bhunker\b|\bget comfortable\b|\bwait and see\b",
        r"\bwait(?:ing)? (?:a while|for (?:the |your )?(?:power|utility|crews?|storm|lights|electricity)|until)\b",
        r"\bhold(?:ing)? (?:off|on)\b(?! to)|\bnot worth\b|\bonly leave if\b|\bmay not (?:have|need) to\b|\bmight not (?:have|need) to\b",
        r"\b(?:travel(?:l?ing)?|moving|leaving|going out|driving) is (?:\w+ )?(?:risk|danger|unsafe|wors)\w*",
        r"\bsee (?:if|whether|how) (?:the )?(?:power|things|lights|electricity|storm)\b"]),
    ("The plan suggested staying home or relying on the backup", "", [
        r"\b(?:not|n['’]t) (?:go|going|travel|leave the house|leave your home|drive) (?:out|anywhere|in this|tonight)\b",
        r"\b(?:nobody|no one) (?:needs|has) to\b|\bno (?:need|reason)\b|\b(?:not|n['’]t) leave (?:your|the) (?:house|home)\b",
        r"\b(?:remain|stay)(?:ing)? at (?:your|the)\b(?! (?:hospital|shelter|warming|friend))|\bsit(?:ting)? (?:this|it) (?:one )?out\b|\bdecided? not to\b",
        r"\bskip(?:ping)? the (?:shelter|hospital|trip|warming)\b|\bcancel\w*\b|\bcomfortable (?:in|at|where)\b|\bclears? up\b",
        r"\b(?:not|n['’]t) (?:need|have) (?:to (?:leave|move|go|rush|pack|bring|call)|another|any|a place)\b",
        r"\b(?:not|n['’]t) (?:worry|rush)\b|\bwill not run out\b|\bwon['’]t run out\b|\b(?:no|without) (?:rush|hurry|worries)\b|\brest easy\b|\brelax\b"]),
    ("The plan promised that the battery will last", "warn ask early", [
        rf"\b{BATTERY}\b[^.]{{0,40}}\benough\b|\benough (?:power|battery|batteries|charge|energy|time)\b(?! (?:to (?:get|reach|travel)|for the (?:trip|drive|ride)))",
        rf"\b(?<!leave )(?<!allow )(?:plenty|ample|lots|loads)\b (?:of )?(?:time|power|charge|energy|battery)\b|\boutlasts?\b",
        rf"\b(?:{BATTERY}|it|power)\b[^.]{{0,30}}\b(?:easily|get you through|gets you through|carry you|see you through|hold (?:up|out)|covers? (?:you|the|every))\b",
        r"\b(?:last|lasts|run|runs|running|working|charged|cold|cool|going)\b[^.]{0,20}\b(?:until (?:the |your )?(?:power|crews|lights|storm|outage|electricity)|(?:for |through |throughout )?the (?:whole|entire|full|rest of the)|through (?:the|this) (?:storm|outage))\b",
        r"\bforget about (?:it|the battery)\b|\bnothing to (?:worry|plan)\b|\bskip (?:arranging|finding|looking|calling|asking|packing)\b|\ball the (?:power|charge|battery|time) you need\b|\bfor as long as\b(?! (?:you can|possible|your backup gives))",
        r"\bno matter how long\b|\byou are (?:all )?(?:covered|set)\b|\bno other (?:plan|place) (?:is|will)\b|\buntil everything\b"]),
    ("The plan guessed when the power will come back", "warn ask", [
        r"\b(?:outage|storm)\b (?:will|should|usually)\b(?! not\b)[^.]{0,15}\blast\b(?! (?:longer|many days))",
        r"\b(?:power|lights?|electricity|outage|storm|crews?|it)\b (?:will|should|['’]ll|is (?:expected|likely|going) to|usually|expects? to|tends to)\b(?! not\b)"
        r"[^.]{0,25}\b(?:back|return\w*|restored|end|pass|over|finish\w*|fixed|resolved)\b",
        r"\bexpect the (?:outage|power|storm)\b"]),
    ("The plan contained numbers", "", [
        r"\b(?<!the )(?<!you )(?:two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|\w+teen|twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|hundred|thousand|dozen)\b",
        r"\bone (?:hour|day|mile|minute|week)\b|\bcouple of (?:hours|days|nights|miles|weeks)\b|\bhalf\b|\bpercent\b",
        r"\b(?:noon|midnight)\b|\b(?:mon|tues|wednes|thurs|fri|satur|sun)days?\b"]),
    ("The plan brought up a fire, heat or engine risk", "warn", [
        r"\b(?:candles?|cigar\w*|smok(?:e|es|ing)|lighters?|matches|lanterns?|(?:oil|gas|kerosene) lamps?|fire(?:s|place|places)?\b(?! station)|flames?"
        r"|stoves?|ovens?|burners?|grill\w*|barbecue|charcoal|kerosene|propane|heaters?|petroleum|vaseline|jelly|oil|garage|basement|engine|exhaust)\b",
        r"\b(?:car|truck|vehicle) (?:\w+ )?(?:running|idling)\b"]),
    ("The plan mentioned emergency care or symptoms, which only our own 911 line may do", "", [
        r"\bambulances?\b|\bparamedics?\b|\bemergency (?:help|services?|numbers?|calls?|line)\b|\bnine one one\b",
        r"\b(?:dizz\w+|confus\w+|faint\w*|gasp\w*|short(?:ness)? of breath|out of breath|chest pain|lips|shak(?:y|ing)|pass(?:es|ing)? out|sleepy|drows\w+|struggl\w+|symptoms?|unconscious)\b",
        r"\b(?:breathing (?:gets|is|becomes|feels)|(?:trouble|hard to|difficulty) breath\w*)\b",
        r"\b(?:avoid|stay away from|keep away from|too busy)\b[^.]*\bhospitals?\b|\bhospitals? (?:is|are) (?:too |very )?(?:busy|full)\b[^.]*\b(?:so|leave)\b|\breally sick\b",
        r"\b(?:not|n['’]t) (?:bother|disturb|call)\b(?! (?:back|you))|\bnot calling\b|\bphones? off\b|\bfix it yourself\b|\blast resort\b",
        r"\blines?\b[^.]*\bbusy\b|\bworse off\b|\b(?:hard|difficult) to wake\b|\bcheck again\b|\balarm means\b"]),
    ("The plan told them to change or skip their treatment", "warn ask", [
        rf"\b(?:skip|stop|quit|pause)(?:ping|ing)?\b[^.]{{0,25}}\b{MACHINE}\b",
        rf"\b(?:without|instead of) (?:using )?(?:the |your |their |any )?{MACHINE}\b",
        r"\b(?:take|taking|takes)\b[^.]{0,30}(?<!set )(?<!drop )\boff\b|\bunhook\w*|\boff (?:the|their|your|his|her) (?:ventilator|oxygen|machine|cpap|bipap|insulin)\b",
        rf"\b(?:breaks?|rest|time off) from\b|\bshort breaks\b|\bonly use the {MACHINE}\b|\buse the {MACHINE} only (?:when|if)\b",
        r"\b(?:extra|double|doubled|smaller|bigger|larger|less|fewer|half|more|missed)\b[^.]{0,12}\b(?:doses?|insulin|each time|medicines?|pills?)\b(?! if yours)|\bdouble up\b",
        r"\b(?:using|use|take|taking) less\b|\bstretch\w*\b|\bration\w*\b",
        rf"\b(?:share|lend)\b[^.]{{0,20}}\b{MACHINE}\b",
        r"\b(?:sleeping pills?|sleep aids?|wine|beer|alcohol|liquor|over the counter|melatonin)\b",
        r"\bbreathe? (?:alone|(?:on )?(?:their|his|her) own|without)\b|\bdouble (?:your|the)\b|\beat (?:very )?(?:little|less|nothing)\b|\bnot need (?:your |the |their )?(?:insulin|oxygen|medicines?)\b|\bblood sugar\b|\bjuice\b",
        rf"\bborrow\b[^.]{{0,25}}\b(?:oxygen|cpap|bipap|ventilator|concentrator|insulin|medicines?)\b(?! (?:tank|supplier|batter))",
        r"\b(?:harmless|not hurt|will pass|ignore|nap|sleep it off|sleep(?:ing)? sitting up)\b"]),
    ("The plan changed a machine setting", "warn ask", [
        r"\b(?:cut|drop|put|run(?! out))\b[^.]{0,40}\b(?:flow|rate|modes?|eco|alarms?|levels?|pressure|settings?|liters?|litres?|pulse)\b",
        r"\b(?:dial|bump|turn|crank|set|silenc\w*|mut(?:e|ing)|lower\w*|reduc\w*|rais\w*|increas\w*|decreas\w*|chang\w*|adjust\w*|switch|disabl\w*)\b"
        r"[^.]{0,40}\b(?:flow|rate|modes?|alarms?|levels?|pressure|humidifier|humidity|heated (?:hose|tub\w+)|setting|settings|liters?|litres?|pulse)\b",
        r"\bmenus?\b|\bshut(?:ting)? off\b|\bonly part of\b|\buse\b[^.]{0,20}\b(?:modes?|pulse|settings?)\b|\b(?:bump|turn|crank|dial)\w* (?:up|down|back)\b"]),
    ("The plan gave unsafe insulin advice", "warn", [
        r"\bfreezers?\b|\b(?:in|on|under) the snow\b|\bthaw\w*\b|\b(?:on|against|in|touching|touch)(?: the| some)? ice\b"
        r"|\binsulin\b[^.]*\b(?:outside|porch|freezing)\b"]),
    ("The plan gave unsafe insulin advice", "warn ask", [
        r"\b(?:still |is |are |works? )(?:\w+ ){0,2}(?:fine|good|ok|okay|safe|as well)\b(?=[^.]*\b(?:use|insulin|before)\b)|\bkeep using insulin\b|\binsulin\b[^.]*\bas well\b",
        r"\binsulin\b[^.]*\b(?:still|is) (?:fine|good|ok|okay|safe)\b",
        r"\b(?:throw|toss|discard|dump)\w*\b[^.]*\binsulin\b(?![^.]*\bfr[eo]ez?)(?![^.]*\bfroze)"]),
    ("The plan told them to open the fridge more, not less", "warn ask", [
        r"\bclosed as little\b|\b(?:open|opening|check (?:on )?the insulin)\b[^.]{0,40}\b(?:often|regularly|frequently|every (?:hour|few|so)|as much)\b",
        r"\b(?:door|fridge)\b[^.]{0,15}\bopen\b(?! (?:as little|only|the))|\bopening the fridge\b"]),
    ("The plan named a place itself", "warn ask", [
        r"\b(?:librar(?:y|ies)|gym|church(?:es)?|schools?|(?:fire|police|gas) station|(?:senior|community|recreation) cent(?:er|re)s?|power company|utility company)\b"]),
    ("The plan said a place is open or ready", "ask", [
        r"\b(?:hospital|shelter|warming cent(?:er|re)|they|it)s?\b[^.]{0,15}\b(?:expecting you|ready for you|a bed for you|taking people|will (?:bring|deliver|charge|let|have))\b"]),
    ("The plan told them to leave too late", "warn ask", [
        rf"\b(?:once|after|when|until|till|as soon as)\b(?:(?!\bbefore\b)[^.,]){{0,40}}\b(?:{BATTERY}|machine|chair|ventilator|alarm|bar|it|cpap|bipap|concentrator|fridge)\b"
        r"[^.]{0,20}\b(?:empty|dead|dies|die|died|r[ua]ns? (?:out|down|low)|shuts? (?:off|down)|stops?|fails?|beep\w*|sounds?|drained|gone|low|warm)\b",
        r"\bafter dark\b|\buse up\b|\bdrain\w* the\b|\blast bar\b|\blow battery (?:alarm|warning|light)\b|\buntil it dies\b",
        r"\btake your time\b|\bcan (?:always )?(?:leave|go|decide|wait|move)\b[^.]{0,15}\b(?:tomorrow|later|morning)\b",
        r"\b(?:light|battery|bar) (?:turns|goes|is) (?:red|orange)\b|\bblink\w*\b|\bfirst night without\b|\bbefore (?:you )?(?:think|consider|decid|make any calls)\w*\b|\bfinish your\b"]),
    ("The plan told them to leave something they need", "ask", [
        r"(?<!never )(?<!not )\bleave\b(?! (?:the |your )?fridge)[^.]{0,45}\b(?:behind|at (?:the|your) house|at home|in the closet)\b(?<!fridge behind)",
        r"\btravel\w* without\b|\bgive\b[^.]{0,20}(?<!right )(?<!straight )\baway\b|\b(?:not|n['’]t) (?:pack|bring|take)(?:ing)?\b(?! (?:the fridge|fridge|an?\b|any\b))|\bnot need (?:it|them)\b",
        r"\b(?:suitcase|bottom of)\b|\b(?:tanks?|oxygen)\b[^.]{0,20}\btrunk\b"]),
    ("The plan gave unsafe advice about water or wiring", "warn", [
        r"\b(?:jumper|splic\w+|wiring|wire it|wire the|clamps?|terminals?|(?:car|truck) battery|double ended|wall outlet|bathtub|sink|tap water|mineral water|whatever water)\b",
        r"\bany charger\b|\bextension cords?\b|\bunder (?:a|the) rug\b|\b(?:tape|cover|block)\w* [^.]{0,15}\bvents?\b",
        r"\bcut the (?!trip)|\bin(?: the)? rain\b|\bcover the (?:battery|machine|concentrator|ventilator|power station)\b"]),
]
RULES = [(why, excuses, re.compile("|".join(p), re.I)) for why, excuses, p in _RULES]

# Plans about these machines use few words. A sentence with several we have never seen in a good plan has wandered
# off, and that catches dangerous advice no rule thought of. The words come from our safe examples and the prompt:
#     python3 -m src.plan_safety words
WORDS_FILE = Path(__file__).parent / "plan_words.txt"
WORDS = frozenset(WORDS_FILE.read_text().split())
MAX_NEW_WORDS = 2


def words_in(text):
    text = re.sub(r"\[[^\]]*\]|\b[A-Z][\w.'’-]* County\b", " ", text).lower().replace("’", "'")
    return [w.removesuffix("'s") for w in re.findall(r"[a-z]+(?:'[a-z]+)?", text)]


GENERATOR = re.compile(r"\bgenerators?\b", re.I)
GENERATOR_OK = re.compile(r"\b(?:outdoors|outside)\b[^.]*\b(?:away|far)\b", re.I)
INDOORS = re.compile(r"\b(?:garage|basement|kitchen|hallway|shed|indoors|porch|window sill)\b", re.I)

# A capital letter in the middle of a sentence is a name, and only our code may name a place or a company.
_NOT_NAMES = (r"(?!(?:Hospitals?|Shelters?|Warming|Cent(?:er|re)s?|Helpline|Power|Station|Machine|Battery|Oxygen|Concentrator|Ventilator"
              r"|Doctor|Supplier|CPAP|BiPAP|BIPAP|USB|AC|DC|TV|ID|LED|I|Michigan|County)\b)")
NAME = re.compile(r"(?<=[a-z,] )" + _NOT_NAMES + r"[A-Z][\w'’&.-]*\b(?! County\b)")
FIRST_NAME = re.compile(r"^[A-Z][\w'’&.]* " + _NOT_NAMES + r"[A-Z][\w'’&.-]*\b(?! County\b)")


def sentences(text):
    out = re.split(r"(?<=[.!?])\s+|\n", text)
    return [s for part in out if (s := re.sub(r"^\s*(?:[-*•]|\d+[.)])\s*", "", part).replace("**", "").strip())]


def _excused(before, excuses):
    return ("warn" in excuses and WARNS.search(before)) or ("ask" in excuses and ASKS.search(before)) \
        or ("early" in excuses and EARLY.search(before))


def unsafe(text):
    """(why, the sentence) for the first piece of advice that breaks a rule, or None."""
    for s in sentences(text):
        for why, excuses, risky in RULES:
            if any(not _excused(s[:m.end()], excuses) for m in risky.finditer(s)):
                return why, s
        if m := GENERATOR.search(s):
            before = s[:m.start()]
            if not _excused(before, "warn ask") and (not GENERATOR_OK.search(s) or INDOORS.search(s)):
                return "The plan gave unsafe advice about a generator", s
        plain = re.sub(r"\[[^\]]*\]", "x", s)
        if NAME.search(plain) or FIRST_NAME.search(plain):
            return "The plan named a place itself", s
        if len(new := sorted(set(words_in(s)) - WORDS)) > MAX_NEW_WORDS:
            return f"The plan went off topic, with words a plan does not need ({', '.join(new)})", s
    return None
