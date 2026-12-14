"""Whole-word English profanity matching; deliberately no substring matching."""
import re

# Explicit forms avoid false positives such as 'class', 'Scunthorpe' or 'assess'.
# "Damn" and "goddamn" are not curse words here (owner, 14 December 2026).
WORDS=set("fuck fucks fucked fucking fuckin fucker fuckers motherfuck motherfucker motherfuckers motherfucking motherfuckin shit shits shitty shittier shitting shitted shithead shitheads bullshit bullshitting bullshitter dipshit dipshits horseshit dogshit batshit apeshit bitch bitches bitching bitchy bastard bastards asshole assholes arsehole arseholes dumbass dumbasses jackass jackasses dick dicks dickhead dickheads cock cocks cocksucker cocksuckers cunt cunts piss pissed pissing twat twats wanker wankers".split())
TOKEN=re.compile(r"\b[^\W\d_]+(?:['’][^\W\d_]+)?\b",re.UNICODE)
# Speech recognizers sometimes print a curse already masked: f***, f**king, s**t.
MASKED=re.compile(r"(?<!\w)(?:f|s|b|c|d|a|mother\s?f|bull\s?s)[a-z]{0,2}\*{2,}[a-z]*(?!\w)",re.IGNORECASE)
# Compounds whose harmless first half stays audible and readable.
CLEAN_STARTS=("mother","bull","dip","horse","dog","bat","ape","dumb","jack")


def is_curse(word):
    return word.lower().replace("’","'").removesuffix("'s") in WORDS


def contains_curse(text):
    return bool(MASKED.search(text)) or any(is_curse(match.group()) for match in TOKEN.finditer(text))


def clean_start(word):
    lower=word.lower()
    return next((len(start) for start in CLEAN_STARTS if lower.startswith(start) and is_curse(word)),0)


def kept_letters(text):
    """Share of a curse word that is harmless and stays audible, e.g. "dumb" in dumbass."""
    for match in TOKEN.finditer(text):
        if is_curse(match.group()):return clean_start(match.group())/len(match.group())
    return 0.


def censor_text(text):
    def mask(match):
        word=match.group()
        if not is_curse(word):return word
        clean=clean_start(word)
        visible=clean+1 if clean else 2 if word.lower().startswith(("sh","bi","pi")) else 1
        return word[:visible]+"*"*(len(word)-visible)
    return TOKEN.sub(mask,text)
