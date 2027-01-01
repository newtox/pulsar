"""Finds out which language a viewer wrote into the text field of the Twitch reward."""
import re
from difflib import get_close_matches
from functools import cache

from . import i18n
from .languages import LANGUAGES, simplify

# High enough that Schwäbisch doesn't become Swedish, and low enough for a typo.
SIMILARITY = 0.84
SEPARATORS = " .,;:!?\"'()/#@"
# What viewers write besides the names in the languages of the interface.
OTHER_NAMES = {
    "sq": "Shqip", "am": "አማርኛ", "ar": "العربية", "hy": "հայերեն", "az": "Azərbaycan", "eu": "Euskara",
    "be": "Weißrussisch беларуская", "bn": "Bangla বাংলা", "my": "မြန်မာ", "bg": "български",
    "zh-Hans": "Chinesisch Chinese Mandarin 中文 zh cn", "zh-Hant": "Taiwanesisch tw", "da": "Dansk dk",
    "de": "ger", "en": "eng gb us", "et": "Eesti", "fil": "Philippinisch Tagalog ph", "fi": "Suomi",
    "fr": "Français", "gl": "Galego", "ka": "ქართული", "el": "Ελληνικά gr", "gu": "ગુજરાતી",
    "he": "Iwrit עברית", "hi": "Indisch हिन्दी", "is": "Íslenska", "it": "Italiano", "ja": "Nihongo 日本語 jp jap",
    "kk": "қазақ", "ca": "Català", "km": "Kambodschanisch ខ្មែរ", "ko": "한국어 kr", "hr": "Hrvatski", "lo": "ລາວ",
    "lv": "Latviešu", "lt": "Lietuvių", "ms": "Melayu", "mk": "македонски", "mn": "монгол", "ne": "नेपाली",
    "nl": "Nederlands Holländisch", "no": "Norsk nb", "fa": "Farsi فارسی", "pl": "Polski",
    "pt-BR": "Portugiesisch Portuguese Português Brasilianisch pt br", "pa": "ਪੰਜਾਬੀ", "ro": "Română",
    "ru": "русский", "sv": "Svenska se", "sr": "Srpski српски rs", "si": "සිංහල", "es": "Español",
    "sw": "Kiswahili", "ta": "தமிழ்", "te": "తెలుగు", "th": "ไทย", "cs": "Čeština cz", "tr": "Türkçe",
    "uk": "українська ua", "hu": "Magyar", "ur": "اردو", "vi": "vn", "zu": "isiZulu",
}


@cache
def _words():
    """Every word that stands for a language, with its code."""
    words = {}
    translated = [i18n.load_catalog(code).get("_languages", {}) for code in i18n.available_languages()
                  if code != i18n.DEFAULT_LANGUAGE]
    for names in (LANGUAGES, *translated):
        for code, name in names.items():
            words[simplify(code)] = words[simplify(name).strip(SEPARATORS)] = code
    for code, names in OTHER_NAMES.items():
        for name in simplify(names).split():
            words.setdefault(name, code)
    return words


def find_language(text):
    """Understands names, codes, small typos and sentences like "in Japanese please".

    Returns:
        The code, or None if there is no language in the text.
    """
    text = simplify(text).strip(SEPARATORS)
    words = _words()
    if text in words:
        return words[text]
    # Short words like "is" or "no" are codes, but in a sentence they mean something else.
    names = {word: code for word, code in words.items() if len(word) > 3 or not word.isascii()}
    parts = re.split(f"[{re.escape(SEPARATORS)}\\s]+", text)
    for part in parts:
        if part in names:
            return names[part]
    for part in parts:
        if similar := get_close_matches(part, names, n=1, cutoff=SIMILARITY):
            return names[similar[0]]
    return None
