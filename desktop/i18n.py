"""Ukrainian source strings. Each translation catalog uses the same named fields."""

from desktop.english import ENGLISH

LANGUAGES = {"uk": "Українська", "en": "English"}
CATALOGS = {"uk": {}, "en": ENGLISH}
language = "uk"


def set_language(code):
    global language
    language = code if code in LANGUAGES else "uk"


def t(source, **fields):
    text = CATALOGS[language].get(source, source)
    return text.format(**fields) if fields else text


def status(report):
    for phrase in (" · недоступно", "Показано й попередні збіги."):
        report = report.replace(phrase, t(phrase))
    return report
