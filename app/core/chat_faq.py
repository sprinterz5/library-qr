"""Instant answers to the questions the chat widget itself suggests.

The language model runs on the server's CPU and needs a minute or more, so
hours, borrowing, referencing and contacts don't go through it. Keep the facts
in step with app/templates/home.html.
"""
import re

_EMAIL = "library@coventry.edu.kz"

ANSWERS = {
    "hours": {
        "English": "The library is open Monday to Friday, 09:00 - 18:00. It is closed on Saturday, Sunday and public holidays.\n"
                   "Hours may change during holidays and exam periods, so check the campus screens.",
        "Russian": "Библиотека открыта с понедельника по пятницу, 09:00 - 18:00. В субботу, воскресенье и праздничные дни закрыта.\n"
                   "В каникулы и во время экзаменов часы могут меняться, следите за экранами в кампусе.",
        "Kazakh": "Кітапхана дүйсенбіден жұмаға дейін 09:00 - 18:00 аралығында ашық. Сенбі, жексенбі және мереке күндері жабық.",
    },
    "borrowing": {
        "English": "Borrowing is free. Bring the book and your Student ID card to the Circulation Desk.\n"
                   "- Standard loan: 2 weeks\n- Short loan: 2 hours\n- Reference books: library use only\n"
                   "Return books to the Circulation Desk or the drop-box before the due date; late returns may lead to fines or suspended borrowing.\n"
                   f"How many books you can take depends on your reader category: ask at the desk or write to {_EMAIL}.",
        "Russian": "Книги выдаются бесплатно. Подойдите с книгой и студенческой картой к стойке выдачи (Circulation Desk).\n"
                   "- Обычная выдача: 2 недели\n- Краткосрочная: 2 часа\n- Справочные издания: только в библиотеке\n"
                   "Верните книгу на стойку или в drop-box до конца срока: за просрочку возможны штраф или ограничение выдачи.\n"
                   f"Сколько книг можно взять, зависит от категории читателя: уточните на стойке или по адресу {_EMAIL}.",
        "Kazakh": "Кітаптар тегін беріледі. Кітап пен студенттік картаны алып, Circulation Desk-ке келіңіз.\n"
                  "- Стандартты мерзім: 2 апта\n- Қысқа мерзім: 2 сағат\n- Анықтамалық кітаптар: тек кітапханада\n"
                  f"Қанша кітап алуға болатынын {_EMAIL} арқылы нақтылаңыз.",
    },
    "apa": {
        "English": "APA 7 has two parts:\n- In-text citation: (Smith, 2021, p. 25) or Smith (2021) noted that ...\n"
                   "- List of references at the end, in alphabetical order: Gemen, H. (2015). Agricultural finance. John Wiley. https://doi.org/...\n"
                   "The full guide (PDF) and citation tools such as Zotero are in the Referencing section of this site.",
        "Russian": "Оформление по APA 7 состоит из двух частей:\n- Ссылка в тексте: (Smith, 2021, p. 25) или Smith (2021) noted that ...\n"
                   "- Список литературы в конце, по алфавиту: Gemen, H. (2015). Agricultural finance. John Wiley. https://doi.org/...\n"
                   "Полное руководство (PDF) и инструменты вроде Zotero есть в разделе Referencing на этом сайте.",
        "Kazakh": "APA 7 екі бөліктен тұрады:\n- Мәтіндегі сілтеме: (Smith, 2021, p. 25)\n"
                  "- Соңындағы әдебиеттер тізімі, әліпби ретімен.\nТолық нұсқаулық (PDF) осы сайттың Referencing бөлімінде.",
    },
    "contact": {
        "English": f"You can reach the library at {_EMAIL}, +7 (700) 317-33-33 or +7 (700) 318-00-23.\nAddress: Korgalzhyn Highway, 13A, Astana.",
        "Russian": f"Связаться с библиотекой: {_EMAIL}, +7 (700) 317-33-33 или +7 (700) 318-00-23.\nАдрес: Астана, Коргалжынское шоссе, 13А.",
        "Kazakh": f"Кітапханамен байланыс: {_EMAIL}, +7 (700) 317-33-33 немесе +7 (700) 318-00-23.\nМекенжай: Астана, Қорғалжын тас жолы, 13А.",
    },
}

# A request for books on a topic ("find books about APA") is a catalogue search.
_CATALOGUE = re.compile(
    r"\b(?:find|search|recommend|suggest|show)\b|\bbooks?\s+(?:about|on|by)\b|\b(?:найди|найти|поищи|посоветуй|порекомендуй)|книг\w*\s+(?:о|об|по|про)\b|туралы",
    re.I,
)
_TOPICS = (
    ("hours", re.compile(
        r"\b(?:opening|library|working)\s+(?:hours|times?)\b|\bwhen\b.*\b(?:library|you)\b.*\b(?:open|close)|\bis the library (?:open|closed)\b|\bwhat time\b.*\b(?:open|close)"
        r"|(?:час\w*|график|режим|время)\s+работы|(?:когда|до скольки|во сколько)\b.*(?:открыт|закры|работа)|жұмыс (?:уақыты|кестесі)|қашан ашыл", re.I)),
    ("borrowing", re.compile(
        r"\bborrowing (?:rules|policy|services?)\b|\b(?:how (?:many|long|do i|can i|to)|can i|what)\b.*\b(?:borrow|loan|return (?:a |the |my )?books?)\b|\bloan (?:period|length|rules)"
        r"|(?:правила|срок)\w*\s+(?:выдачи|возврата|пользования)|(?:сколько|как|на какой срок|можно)\b.*(?:взять|брать|вернуть|сдать)|қанша кітап|кітап(?:ты)? қалай ал", re.I)),
    ("apa", re.compile(
        r"\b(?:apa|referenc\w+|cit(?:e|ing|ation))\b.*\b(?:style|help|how|guide|format)\b|\bhow\b.*\b(?:reference|cite|apa)\b"
        r"|(?:оформ\w+|как)\b.*(?:ссылк|цитат|список литературы|\bapa\b)|\bapa\b.*(?:стил|қалай)", re.I)),
    ("contact", re.compile(
        r"\b(?:contact|phone|address|e-?mail)\b.*\blibrar|\blibrar\w*\b.*\b(?:contact|phone|address|e-?mail)\b|\bwhere is the library\b|(?:контакт|телефон|адрес)\w*\b.*библиотек|библиотек\w*\b.*(?:контакт|телефон|адрес)|где находится библиотека", re.I)),
)


def _language(text: str, chosen: str) -> str:
    if chosen in ("English", "Russian", "Kazakh"):
        return chosen
    if re.search(r"[әғқңөұүһі]", text, re.I):
        return "Kazakh"
    return "Russian" if re.search(r"[а-яё]", text, re.I) else "English"


def faq_answer(text: str, language: str = "") -> str | None:
    """A ready answer, or None when the question isn't one of the common ones."""
    if len(text) > 160 or _CATALOGUE.search(text):
        return None
    for topic, pattern in _TOPICS:
        if pattern.search(text):
            return ANSWERS[topic][_language(text, language)]
    return None
