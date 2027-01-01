import unicodedata

from . import i18n

# The languages that Gemini Live Translate can speak.
LANGUAGES = {
    "af": "Afrikaans", "ak": "Akan", "sq": "Albanian", "am": "Amharic", "ar": "Arabic", "hy": "Armenian",
    "az": "Azerbaijani", "eu": "Basque", "be": "Belarusian", "bn": "Bengali", "bg": "Bulgarian",
    "my": "Burmese", "ca": "Catalan", "zh-Hans": "Chinese (simplified)", "zh-Hant": "Chinese (traditional)",
    "hr": "Croatian", "cs": "Czech", "da": "Danish", "nl": "Dutch", "en": "English", "et": "Estonian",
    "fil": "Filipino", "fi": "Finnish", "fr": "French", "gl": "Galician", "ka": "Georgian", "de": "German",
    "el": "Greek", "gu": "Gujarati", "ha": "Hausa", "he": "Hebrew", "hi": "Hindi", "hu": "Hungarian",
    "is": "Icelandic", "id": "Indonesian", "it": "Italian", "ja": "Japanese", "jv": "Javanese", "kn": "Kannada",
    "kk": "Kazakh", "km": "Khmer", "rw": "Kinyarwanda", "ko": "Korean", "lo": "Lao", "lv": "Latvian",
    "lt": "Lithuanian", "mk": "Macedonian", "ms": "Malay", "ml": "Malayalam", "mr": "Marathi",
    "mn": "Mongolian", "ne": "Nepali", "no": "Norwegian", "fa": "Persian", "pl": "Polish",
    "pt-BR": "Portuguese (Brazil)", "pt-PT": "Portuguese (Portugal)", "pa": "Punjabi", "ro": "Romanian",
    "ru": "Russian", "sr": "Serbian", "sd": "Sindhi", "si": "Sinhala", "sk": "Slovak", "sl": "Slovenian",
    "es": "Spanish", "su": "Sundanese", "sw": "Swahili", "sv": "Swedish", "ta": "Tamil", "te": "Telugu",
    "th": "Thai", "tr": "Turkish", "uk": "Ukrainian", "ur": "Urdu", "uz": "Uzbek", "vi": "Vietnamese",
    "zu": "Zulu",
}


def language_names():
    """All languages by code, with their names in the language of the interface, sorted by name."""
    names = LANGUAGES | i18n.catalog().get("_languages", {})
    return dict(sorted(names.items(), key=lambda item: simplify(item[1])))


def simplify(text):
    """Lower case without accents, so "turk" finds "Türkisch"."""
    return "".join(c for c in unicodedata.normalize("NFD", text.casefold()) if not unicodedata.combining(c))


def same_language(first, second):
    """Ignores the variant: pt-BR and pt-PT are the same language."""
    return first.partition("-")[0] == second.partition("-")[0]


def search(names, text):
    """The codes that match the text. Names that start with it come first, then the code, then the rest."""
    text = simplify(text.strip())

    def rank(code):
        name = simplify(names[code])
        if name.startswith(text):
            return 0
        if code.casefold() == text:
            return 1
        return 2 if text in name else None

    return sorted((code for code in names if rank(code) is not None), key=rank)
