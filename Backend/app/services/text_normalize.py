"""Preprocessing for English, Urdu script and Roman Urdu crisis text.

The Phase 1 constraints require Roman Urdu to be normalized before
classification. Spelling in Roman Urdu varies widely ("sailab", "selaab",
"salab"), so common crisis vocabulary is mapped to one canonical English term,
as is the equivalent Urdu-script vocabulary. Similarity and classification then
compare meaning across all three writing styles.
"""
import re
import unicodedata

# Urdu diacritics (harakat, superscript alef) carry no meaning for matching.
_DIACRITICS = re.compile("[ً-ٰٟۖ-ۭ]")
# Arabic-keyboard letter forms → Urdu forms; Urdu/Arabic digits → ASCII.
_LETTERS = str.maketrans({"ي": "ی", "ى": "ی", "ك": "ک", "ه": "ہ", "ة": "ہ", "ۀ": "ہ", "أ": "ا", "إ": "ا",
                          **{chr(0x06F0 + i): str(i) for i in range(10)}, **{chr(0x0660 + i): str(i) for i in range(10)}})
# Latin words/digits, or runs of Urdu letters (Urdu punctuation such as "،" excluded).
_TOKEN = re.compile(r"[a-z0-9]+|[ء-غف-يٱ-ۓ]+")

# Canonical term ← spellings (Roman Urdu variants and Urdu script).
_VOCABULARY = {
    "flood": ["sailab", "sailaab", "selab", "selaab", "salab", "silab", "سیلاب", "سیلابی", "طغیانی"],
    "water": ["pani", "paani", "panee", "پانی"],
    "rain": ["barish", "baarish", "barsat", "barsaat", "بارش", "برسات"],
    "fire": ["aag", "aagh", "ag", "آگ"],
    "earthquake": ["zalzala", "zalzalah", "zalzalay", "zilzila", "زلزلہ", "زلزلے"],
    "road": ["sadak", "sarak", "sarrak", "sadhak", "سڑک", "روڈ"],
    "blocked": ["band", "bandh", "rukawat", "بند", "رکاوٹ"],
    "bridge": ["pul", "pull", "پل"],
    "explosion": ["dhamaka", "dhamaaka", "dhamakay", "دھماکہ", "دھماکے"],
    "shooting": ["firing", "goli", "goliyan", "فائرنگ", "گولی"],
    "protest": ["jaloos", "jalus", "dharna", "dharnaa", "ehtijaj", "ihtijaj", "جلوس", "دھرنا", "احتجاج"],
    "injured": ["zakhmi", "zakhmee", "زخمی"],
    "dead": ["halak", "jaan bahaq", "mout", "maut", "ہلاک", "جاں بحق", "موت"],
    "accident": ["hadsa", "haadsa", "hadisa", "حادثہ", "حادثے"],
    "help": ["madad", "madat", "مدد"],
    "river": ["darya", "dariya", "nehar", "nehr", "دریا", "نہر"],
    "landslide": ["lainslide", "pahar gira", "لینڈ سلائیڈنگ"],
    "building": ["imarat", "imaarat", "عمارت"],
    "collapse": ["gir gaya", "gir gayi", "girna", "گر گئی", "گر گیا"],
    "traffic": ["trafic", "ٹریفک"],
    "near": ["qareeb", "kareeb", "paas", "قریب", "پاس"],
    "much": ["zyada", "ziada", "ziyada", "زیادہ"],
}
_CANONICAL = {variant: term for term, variants in _VOCABULARY.items() for variant in variants}
_PHRASES = sorted((v for v in _CANONICAL if " " in v), key=len, reverse=True)

# Function words in English, Roman Urdu and Urdu that do not describe an event.
STOPWORDS = frozenset("""
a an the is are was were be been being of in on at to for from by with and or but not no this that these those it its
there here very too just about into over near have has had do does did i we you they he she my our your their me us
hai hain tha thi thay ho hy he ka ki ke ko se mein main me par pe aur ya bhi nahi nhi bohat bahut boht ye yeh wo woh
aa gaya gayi gaye raha rahi rahe hua hui huay log kar karo
ہے ہیں تھا تھی تھے کا کی کے کو سے میں پر اور یا بھی نہیں بہت یہ وہ گیا گئی رہا رہی لوگ
""".split())


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).casefold().translate(_LETTERS)
    return _DIACRITICS.sub("", text)


def canonical_tokens(text: str) -> list[str]:
    """Meaningful tokens with Roman Urdu / Urdu crisis vocabulary mapped to English."""
    text = normalize(text)
    for phrase in _PHRASES:
        text = text.replace(phrase, f" {_CANONICAL[phrase]} ")
    tokens = []
    for token in _TOKEN.findall(text):
        token = _CANONICAL.get(token, token)
        if token not in STOPWORDS and (len(token) > 1 or token.isdigit()):
            tokens.append(token)
    return tokens


def canonical_terms(text: str) -> list[str]:
    """Canonical crisis terms recognised in the text, for classifier hints."""
    terms = set(_VOCABULARY)
    return sorted({token for token in canonical_tokens(text) if token in terms})
