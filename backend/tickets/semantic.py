"""Smart ticket search: natural-language, multilingual, no API key required.

Agents often don't know the exact words in a ticket ("refund nahi mila", "reembolso pendiente",
"guest phansa hua hai hotel pe"). This module ranks tickets by *meaning* using three signals:

1. Concepts: a multilingual travel-ops lexicon maps English, Hindi (Devanagari), Hinglish
   (romanised Hindi), Spanish, French, German and Arabic phrasings onto shared concepts
   (refund, not-received, cancellation, check-in, overbooking ...). Query and tickets are both
   mapped, so a Hindi query matches an English ticket.
2. Intent prior: concepts vote for ticket intents, so "paise kat gaye" boosts PAYMENT_FAILURE
   tickets even when the ticket text uses different words.
3. Lexical: BM25 over the remaining words (city, hotel, guest names, amounts) plus character
   trigram fuzzy matching for typos ("refnd", "jaipr"), and exact ticket number / TBOH hits.

If an LLM is configured (LLM_API_KEY) the query is also rewritten to English with intents by the
model; the local engine then runs on the original + rewritten text. Without a key everything
runs locally in pure Python (no model download), which keeps the Vercel function small and fast.
"""
from __future__ import annotations

import hashlib
import math
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass, field

from django.core.cache import cache

# ---------------------------------------------------------------------------------------------
# Multilingual concept lexicon. Latin terms ending in "*" are prefixes; other Latin terms match
# whole words / phrases. Non-Latin (Devanagari, Arabic) terms match as substrings.
# ---------------------------------------------------------------------------------------------
CONCEPTS: dict[str, dict] = {
    "refund": {
        "label": "Refund",
        "intents": {"REFUND_DELAY": 1.0},
        "terms": [
            "refund*", "money back", "reimburs*", "credit note", "rifund*", "rifand", "refand", "riphand",
            "paisa wapas", "paise wapas", "paisa vapas", "paise vapas", "paisa wapis", "paise wapis", "wapas", "vapas",
            "wapis", "wapsi", "vapsi", "रिफंड", "रिफ़ंड", "पैसा वापस", "पैसे वापस", "वापसी", "धनवापसी", "धन वापसी",
            "reembols*", "devoluci*", "devolver", "rembours*", "rückerstatt*", "ruckerstatt*", "erstattung*",
            "geld zurück", "geld zuruck", "استرداد", "استرجاع", "إرجاع المبلغ", "ارجاع المبلغ", "المبلغ",
        ],
    },
    "not_received": {
        "label": "Not received / delayed",
        "intents": {"REFUND_DELAY": 0.6, "BOOKING_CONFIRMATION": 0.25},
        "terms": [
            "not received", "not yet", "still waiting", "waiting for", "pending", "delay*", "late", "overdue",
            "not credited", "not processed", "nahi mila", "nahin mila", "nai mila", "nhi mila", "nahi mili", "nhi mili",
            "nahi aaya", "nahi aya", "nhi aaya", "nahi aayi", "abhi tak", "ab tak", "der ho", "deri", "intezaar",
            "intezar", "intjar", "kab milega", "kab aayega", "नहीं मिल", "नही मिल", "nahi mile", "nahin mile", "nhi mile", "नहीं आया",
            "अभी तक", "अब तक", "देरी", "देर", "इंतज़ार", "इंतजार", "no recib*", "no he recibido", "todavía", "todavia",
            "pendiente", "retras*", "pas reçu", "pas recu", "toujours pas", "en attente", "retard*", "nicht erhalten",
            "noch nicht", "verzöger*", "verzoger*", "ausstehend", "لم يصل", "لم أستلم", "لم استلم", "تأخير", "متأخر",
            "لم يتم",
        ],
    },
    "cancellation": {
        "label": "Cancellation",
        "intents": {"CANCELLATION_REQUEST": 1.0, "REFUND_DELAY": 0.2},
        "terms": [
            "cancel*", "lcd", "last cancellation", "cancil*", "kainsal", "kensal", "radd", "rad karna", "rad kar",
            "कैंसिल", "कैंसल", "रद्द", "निरस्त", "cancelar", "cancelaci*", "anular", "annul*", "stornier*", "storno*",
            "absage", "إلغاء", "الغاء", "الغي", "ألغي",
        ],
    },
    "fee_waiver": {
        "label": "Fee / penalty waiver",
        "intents": {"CANCELLATION_REQUEST": 0.7},
        "terms": [
            "waive*", "waiver", "penalt*", "cancellation fee", "cancellation charge", "jurmana", "shulk", "maaf",
            "maafi", "शुल्क", "जुर्माना", "माफ", "माफ़", "penalizaci*", "cargo por cancel*", "frais d'annulation",
            "frais", "pénalité", "penalite", "stornogebühr", "stornogebuhr", "gebühr", "gebuhr", "رسوم", "غرامة",
        ],
    },
    "medical": {
        "label": "Medical emergency",
        "intents": {"CANCELLATION_REQUEST": 0.5},
        "terms": [
            "medical", "emergency", "hospital*", "sick", "ill", "bimar", "beemar", "bimaar", "aspatal", "बीमार",
            "अस्पताल", "इमरजेंसी", "emergencia", "enfermo", "médical", "medical", "urgence médicale", "malade",
            "krank*", "notfall", "طوارئ", "مستشفى", "مريض",
        ],
    },
    "payment": {
        "label": "Payment",
        "intents": {"PAYMENT_FAILURE": 0.8, "RATE_DISCREPANCY": 0.15},
        "terms": [
            "payment*", "paid", "pay", "wallet", "gateway", "transaction*", "checkout", "bhugtan", "pement", "paymnt",
            "भुगतान", "पेमेंट", "वॉलेट", "pago*", "pagar", "cartera", "paiement*", "portefeuille", "zahlung*",
            "bezahl*", "دفع", "الدفع", "محفظة", "معاملة",
        ],
    },
    "deducted": {
        "label": "Amount deducted",
        "intents": {"PAYMENT_FAILURE": 1.0},
        "terms": [
            "deduct*", "debited", "double charg*", "charged twice", "kat gaya", "kat gaye", "kat gya", "kat gye",
            "kat liya", "kaat liya", "paise kat", "paisa kat", "कट गया", "कट गए", "कट गये", "काट लिया", "cobrado dos",
            "cobro doble", "descontado", "débité", "debite", "prélev*", "prelev*", "abgebucht", "doppelt", "خصم",
            "تم خصم", "سحب المبلغ",
        ],
    },
    "failure": {
        "label": "Failed / not working",
        "intents": {"PAYMENT_FAILURE": 0.4, "TECHNICAL_ISSUE": 0.5},
        "terms": [
            "fail*", "declin*", "error*", "not working", "nahi hua", "nahi hui", "fail ho", "kaam nahi", "nahi chal",
            "chal nahi", "band ho", "atak", "विफल", "फेल", "काम नहीं", "नहीं चल", "fallid*", "falló", "fallo",
            "rechaz*", "no funciona", "échec", "echec", "échoué", "echoue", "ne marche pas", "fehlgeschlagen",
            "funktioniert nicht", "fehler", "فشل", "لا يعمل", "مرفوض",
        ],
    },
    "checkin": {
        "label": "Check-in at hotel",
        "intents": {"CHECKIN_ISSUE": 1.0},
        "terms": [
            "check in", "checkin", "front desk", "reception", "at the hotel", "arrival", "arrived", "pahuncha",
            "pahunch", "chek in", "चेक इन", "चेक-इन", "चेकइन", "रिसेप्शन", "होटल पहुंच", "registro de entrada",
            "llegada", "recepción", "recepcion", "enregistrement", "arrivée", "arrivee", "einchecken", "check-in",
            "rezeption", "ankunft", "تسجيل الوصول", "الاستقبال", "وصل",
        ],
    },
    "not_found": {
        "label": "Reservation not found / denied",
        "intents": {"CHECKIN_ISSUE": 1.0},
        "terms": [
            "not found", "no record", "denied", "refused", "no reservation", "mana kar", "mana kiya", "mana kr",
            "record nahi", "booking nahi mil", "reservation nahi mil", "naam nahi", "मना", "रिकॉर्ड नहीं",
            "बुकिंग नहीं मिल", "no encontrad*", "no aparece", "negad*", "introuvable", "refusé", "refuse",
            "nicht gefunden", "verweigert", "غير موجود", "لا يوجد حجز", "رفض",
        ],
    },
    "stranded": {
        "label": "Guest stranded / waiting",
        "intents": {"CHECKIN_ISSUE": 0.7, "OVERBOOKING": 0.3},
        "terms": [
            "stranded", "guest waiting", "guest is waiting", "stuck", "phansa", "phasa", "fasa", "fansa", "phanse",
            "atka", "atke", "intezaar kar", "फंसा", "फँसा", "फंसे", "अटका", "varad*", "esperando", "bloqué",
            "bloque", "coincé", "attend", "gestrandet", "wartet", "عالق", "ينتظر",
        ],
    },
    "overbooking": {
        "label": "Overbooking / relocation",
        "intents": {"OVERBOOKING": 1.0},
        "terms": [
            "overbook*", "over book*", "relocat*", "walked", "sold out", "no room", "no rooms", "room nahi",
            "kamra nahi", "kamre nahi", "room full", "hotel full", "shift kar", "dusre hotel", "doosre hotel",
            "कमरा नहीं", "कमरे नहीं", "ओवरबुक", "दूसरे होटल", "sobreventa", "sobrevend*", "reubic*",
            "sin habitaci*", "surréserv*", "surreserv*", "surbook*", "relogement", "überbuch*", "uberbuch*",
            "حجز زائد", "لا توجد غرف", "نقل النزيل",
        ],
    },
    "rate": {
        "label": "Rate / price",
        "intents": {"RATE_DISCREPANCY": 0.9},
        "terms": [
            "rate*", "price*", "pricing", "tariff", "fare", "kimat", "keemat", "daam", "dam", "bhav", "कीमत", "दाम",
            "रेट", "मूल्य", "precio*", "tarifa*", "prix", "tarif*", "preis*", "سعر", "السعر", "تعرفة",
        ],
    },
    "overcharged": {
        "label": "Overcharged / mismatch",
        "intents": {"RATE_DISCREPANCY": 1.0},
        "terms": [
            "overcharg*", "charged more", "charged extra", "charged higher", "mismatch", "discrep*", "difference",
            "different rate", "different price", "alag", "alag rate", "alag tha", "higher than", "more than the rate", "extra charge*", "zyada",
            "jyada", "jada", "zada", "mehenga", "mehnga", "zyada liya", "jyada liya", "extra liya", "fark", "farak",
            "ज़्यादा", "ज्यादा", "महंगा", "अंतर", "फर्क", "cobrado de más", "cobrado de mas", "más caro", "mas caro",
            "diferencia", "trop facturé", "trop facture", "écart", "ecart", "différence", "zu viel", "zuviel",
            "unterschied", "abweichung", "فرق", "زيادة", "أعلى", "اعلى",
        ],
    },
    "invoice": {
        "label": "Invoice / billing",
        "intents": {"INVOICE_QUERY": 1.0},
        "terms": [
            "invoice*", "bill", "billing", "gst", "vat", "tax", "receipt*", "statement", "reconcil*", "rasid",
            "raseed", "bil", "बिल", "चालान", "रसीद", "इनवॉइस", "जीएसटी", "factura*", "recibo", "impuesto",
            "facture*", "rechnung*", "quittung", "steuer", "فاتورة", "إيصال", "ايصال", "ضريبة",
        ],
    },
    "confirmation": {
        "label": "Booking confirmation / voucher",
        "intents": {"BOOKING_CONFIRMATION": 1.0},
        "terms": [
            "confirm*", "voucher*", "on request", "not confirmed", "hcn", "pakka", "pakki", "confirm nahi",
            "कन्फर्म", "पुष्टि", "पक्का", "वाउचर", "confirmaci*", "confirmar", "confirmad*", "bono", "bon",
            "bestätig*", "bestatig*", "تأكيد", "تاكيد", "قسيمة",
        ],
    },
    "modification": {
        "label": "Change / amend booking",
        "intents": {"BOOKING_MODIFICATION": 1.0},
        "terms": [
            "amend*", "modif*", "change", "changing", "extend", "postpone", "prepone", "move check-in", "badal*",
            "badla*", "badli", "aage kar", "peeche kar", "बदल", "बदलना", "संशोधन", "आगे", "cambiar", "cambio",
            "modificar", "aplazar", "changer", "changement", "reporter", "änder*", "ander*", "verschieb*",
            "تعديل", "تغيير", "تأجيل",
        ],
    },
    "date": {
        "label": "Dates",
        "intents": {"BOOKING_MODIFICATION": 0.5},
        "terms": [
            "date*", "night*", "tarikh", "tareekh", "tarik", "din", "raat", "तारीख", "तारीखें", "रात", "fecha*",
            "noche*", "nuit*", "datum", "nacht", "nächte", "تاريخ", "ليلة",
        ],
    },
    "name": {
        "label": "Guest name / spelling",
        "intents": {"BOOKING_MODIFICATION": 0.8},
        "terms": [
            "name correction", "misspel*", "spelling", "wrong name", "naam galat", "galat naam", "naam", "spelling galat",
            "नाम", "गलत नाम", "नाम गलत", "nombre", "mal escrito", "nom", "orthographe", "falscher name", "schreibweise",
            "اسم", "الاسم",
        ],
    },
    "technical": {
        "label": "Technical / API",
        "intents": {"TECHNICAL_ISSUE": 1.0},
        "terms": [
            "api", "xml", "integration", "timeout*", "timed out", "outage", "down", "slow", "portal", "login",
            "website", "site", "server", "load nahi", "load nhi", "khul nahi", "dheema", "slow chal", "सर्वर",
            "लॉगिन", "वेबसाइट", "धीमा", "तकनीकी", "integraci*", "caído", "caido", "lento", "servidor", "intégration",
            "panne", "lent", "serveur", "schnittstelle", "langsam", "ausfall", "خادم", "بطيء", "تقني",
        ],
    },
    "search_avail": {
        "label": "Hotel search / availability",
        "intents": {"TECHNICAL_ISSUE": 0.4},
        "terms": ["hotel search", "search results", "availability", "search", "खोज", "búsqueda", "busqueda", "recherche", "suche", "بحث"],
    },
    "urgent": {
        "label": "Urgent",
        "intents": {},
        "priority": True,
        "terms": [
            "urgent*", "asap", "immediately", "critical", "jaldi", "jldi", "turant", "fauran", "abhi ke abhi",
            "तुरंत", "जल्दी", "फौरन", "अर्जेंट", "urgente", "inmediat*", "urgence", "immédiat*", "dringend", "sofort",
            "عاجل", "فورا", "فوراً",
        ],
    },
}

# Words that carry no meaning for ranking (multilingual). Concept terms are removed separately.
STOPWORDS = set(
    """a an the and or of for to in on at by with from is are was were be been has have had it its this that these
    those our your my we you they he she i me us please kindly can could would should will shall do does did not no
    yes any some all about as into than then there here what which who whom when where why how hi hello dear team
    ticket tickets booking bookings reservation hotel guest client customer agency issue problem need want get got
    lekin magar raha rahe rahi diya diye di liya liye chahiye chaiye bahut bohot krna karna karo kar kr kiya
    hona hoga gaya gayi gaye bhej sab please plz pls
    ka ki ke ko se me mein mai main hai hain tha thi the ho hua hui kya kyu kyun koi kuch aur ya bhi to toh ne par
    pe pr wala wali wale ek yeh ye woh wo is us unka uska hamara humara mera meri apna abhi bahut bhai ji
    el la los las de del y o que en un una por para con es son mi su no se lo al
    le les des du et ou est sont un une pour avec dans pas ne mon ma mes
    der die das und oder ist sind ein eine für fur mit nicht mein meine bitte
    है हैं था थी का की के को में से नहीं नही पर और भी हो गया गए गये मिले मिला मिली मेरा मेरी हमारा कब क्या अभी
    في من على إلى الى عن هذا هذه تم مع أن ان لا ما""".split()
)

LANG_HINTS = {
    "Hinglish": {"nahi", "nahin", "nhi", "mila", "mili", "paisa", "paise", "wapas", "vapas", "kat", "gaya", "gaye",
                 "jaldi", "turant", "abhi", "tak", "hai", "hain", "kab", "kya", "mera", "hamara", "kamra", "badalna",
                 "phansa", "zyada", "jyada", "galat", "naam", "chahiye", "bahut", "lekin", "raha", "rahe", "diya", "kar", "karo", "karna", "hua", "aaya", "liya"},
    "Spanish": {"reembolso", "pendiente", "cancelar", "reserva", "habitación", "huésped", "todavía", "pago", "factura",
                "precio", "cambiar", "fecha", "no", "recibido", "cobrado", "sobreventa", "llegada"},
    "French": {"remboursement", "annulation", "réservation", "facture", "paiement", "prix", "reçu", "toujours", "pas",
               "chambre", "attente", "frais", "client", "arrivée"},
    "German": {"rückerstattung", "erstattung", "stornierung", "buchung", "rechnung", "zahlung", "preis", "nicht",
               "erhalten", "noch", "zimmer", "gast", "überbucht"},
}

_DEVANAGARI = re.compile(r"[ऀ-ॿ]")
_ARABIC = re.compile(r"[؀-ۿ]")
_TOKEN = re.compile(r"[a-z0-9À-ɏ]+|[ऀ-ॿ]+|[؀-ۿ]+")
_TICKET_NO = re.compile(r"\bops-?\d{3,}\b", re.I)


def _fold(text: str) -> str:
    """Lowercase, NFKC, unify dashes/quotes; keep accents (lexicon has both forms)."""
    t = unicodedata.normalize("NFKC", text or "").lower()
    t = t.replace("–", "-").replace("—", "-").replace("’", "'").replace("check-in", "check in")
    # Remove the Devanagari nukta so "ज़्यादा" == "ज्यादा"
    t = t.replace("़", "")
    return t


def _strip_accents(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c) or ord(c) >= 0x0900)


def _compile_term(term: str) -> re.Pattern:
    term = _fold(term)
    if _DEVANAGARI.search(term) or _ARABIC.search(term):
        return re.compile(re.escape(term))
    prefix = term.endswith("*")
    core = re.escape(term.rstrip("*")).replace(r"\ ", r"[\s\-]+")
    return re.compile(r"(?<![a-z0-9À-ɏ])" + core + (r"[a-z0-9À-ɏ]*" if prefix else r"(?![a-z0-9À-ɏ])"))


_COMPILED: dict[str, list[tuple[str, re.Pattern]]] = {
    key: [(t, _compile_term(t)) for t in spec["terms"]] for key, spec in CONCEPTS.items()
}


def extract_concepts(text: str) -> tuple[dict[str, int], set[str]]:
    """Return {concept: hits} and the set of matched surface spans (to drop from lexical tokens)."""
    folded = _fold(text)
    variants = {folded, _strip_accents(folded)}
    found: dict[str, int] = {}
    spans: set[str] = set()
    for key, pats in _COMPILED.items():
        for _term, pat in pats:
            for v in variants:
                ms = list(pat.finditer(v))
                if ms:
                    found[key] = found.get(key, 0) + len(ms)
                    spans.update(m.group(0) for m in ms)
                    break
    return found, spans


def _edit_distance(a: str, b: str, cap: int = 3) -> int:
    if abs(len(a) - len(b)) > cap:
        return cap + 1
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


# Single Latin words from the lexicon, for typo-tolerant concept matching ("refnd" -> refund).
_FUZZY_WORDS: list[tuple[str, str, bool]] = [
    (t.rstrip("*"), key, t.endswith("*"))
    for key, spec in CONCEPTS.items() for t in spec["terms"]
    if " " not in t and re.fullmatch(r"[a-zà-ÿ*]+", t) and len(t.rstrip("*")) >= 4
]


def fuzzy_concepts(tokens: list[str]) -> dict[str, str]:
    """Map misspelt query tokens to concepts: {token: concept}."""
    out = {}
    for tok in tokens:
        if len(tok) < 4 or not tok.isalpha() or not tok.isascii():
            continue
        allowed = 1 if len(tok) <= 6 else 2
        for word, key, prefix in _FUZZY_WORDS:
            # prefix terms ("cancel*"): compare against the token's start, allowing a typo
            cand = tok[: len(word)] if prefix and len(tok) > len(word) else tok
            if _edit_distance(cand, word, allowed) <= allowed:
                out[tok] = key
                break
    return out


def tokenize(text: str) -> list[str]:
    folded = _strip_accents(_fold(text))
    return [t for t in _TOKEN.findall(folded) if t not in STOPWORDS and (len(t) > 1 or t.isdigit())]


def _trigrams(tok: str) -> set[str]:
    s = f"  {tok} "
    return {s[i:i + 3] for i in range(len(s) - 2)}


def detect_languages(text: str) -> list[str]:
    langs = []
    if _DEVANAGARI.search(text):
        langs.append("Hindi")
    if _ARABIC.search(text):
        langs.append("Arabic")
    toks = set(_TOKEN.findall(_fold(text)))
    strong_hinglish = {"hai", "chahiye", "bahut", "lekin", "nahi", "nahin", "nhi", "mila", "mili", "paise", "paisa", "kat", "jaldi", "wapas", "vapas", "phansa", "kamra"}
    for lang, hints in LANG_HINTS.items():
        need = 1 if lang == "Hinglish" and toks & strong_hinglish else 2
        if len(toks & hints) >= need:
            langs.append(lang)
    return langs or ["English"]


# ---------------------------------------------------------------------------------------------
# Index
# ---------------------------------------------------------------------------------------------
@dataclass
class Doc:
    ticket_id: str
    ticket_number: str
    tboh: str
    intent: str
    priority: str
    status: str
    concepts: dict[str, int]
    tf: Counter
    length: int
    grams: dict[str, set[str]] = field(default_factory=dict)


def _doc_text(t, notes: list[str]) -> str:
    from .models import Intent

    parts = [t.title, t.title, t.description, t.ai_summary or "", t.resolution_summary or "",
             getattr(t.agency, "name", "") or "", getattr(t.supplier, "name", "") if t.supplier_id else "",
             str(Intent(t.intent).label) if t.intent in Intent.values else t.intent, *notes]
    return "\n".join(p for p in parts if p)


def build_docs(tickets, include_internal: bool) -> list[Doc]:
    from .models import TicketNote

    ids = [t.pk for t in tickets]
    notes: dict = {}
    nq = TicketNote.objects.filter(ticket_id__in=ids)
    if not include_internal:
        nq = nq.filter(visibility=TicketNote.Visibility.EXTERNAL_MESSAGE)
    for tid, content in nq.values_list("ticket_id", "content"):
        notes.setdefault(tid, []).append(content)
    docs = []
    for t in tickets:
        text = _doc_text(t, notes.get(t.pk, []))
        concepts, _ = extract_concepts(text)
        toks = tokenize(text)
        tf = Counter(toks)
        docs.append(Doc(str(t.pk), t.ticket_number.lower(), (t.tboh or "").lower(), t.intent, t.priority, t.status,
                        concepts, tf, len(toks)))
    return docs


_INDEX_CACHE: dict[str, tuple[list[Doc], dict[str, float], dict[str, float], float]] = {}


def _get_index(tickets, include_internal: bool):
    from django.db.models import Count, Max

    from .models import TicketNote

    notes = TicketNote.objects.filter(ticket_id__in=[t.pk for t in tickets]).aggregate(n=Count("id"), m=Max("created_at"))
    sig = hashlib.sha1(
        ("|".join(f"{t.pk}:{t.updated_at.timestamp() if t.updated_at else 0}" for t in tickets)
         + f"|{include_internal}|{notes['n']}|{notes['m']}").encode()
    ).hexdigest()
    hit = _INDEX_CACHE.get(sig)
    if hit:
        return hit
    docs = build_docs(tickets, include_internal)
    n = max(1, len(docs))
    df_tok: Counter = Counter()
    df_con: Counter = Counter()
    for d in docs:
        df_tok.update(d.tf.keys())
        df_con.update(d.concepts.keys())
    idf_tok = {k: math.log(1 + (n - v + 0.5) / (v + 0.5)) for k, v in df_tok.items()}
    idf_con = {k: math.log(1 + (n - v + 0.5) / (v + 0.5)) + 0.6 for k, v in df_con.items()}
    avgdl = sum(d.length for d in docs) / n
    if len(_INDEX_CACHE) > 16:
        _INDEX_CACHE.clear()
    _INDEX_CACHE[sig] = (docs, idf_tok, idf_con, avgdl)
    return _INDEX_CACHE[sig]


# ---------------------------------------------------------------------------------------------
# Query understanding
# ---------------------------------------------------------------------------------------------
@dataclass
class ParsedQuery:
    raw: str
    concepts: dict[str, int]
    intents: dict[str, float]
    keywords: list[str]
    languages: list[str]
    engine: str
    english: str = ""
    ticket_refs: list[str] = field(default_factory=list)

    def as_dict(self):
        from .models import Intent

        return {
            "query": self.raw,
            "languages": self.languages,
            "engine": self.engine,
            "english": self.english,
            "concepts": [{"key": k, "label": CONCEPTS[k]["label"]} for k in self.concepts if k in CONCEPTS],
            "intents": [
                {"value": k, "label": str(Intent(k).label), "weight": round(v, 2)}
                for k, v in sorted(self.intents.items(), key=lambda kv: -kv[1])
                if k in Intent.values and v >= 0.5 * max(self.intents.values())
            ][:3],
            "keywords": self.keywords,
        }


def _llm_rewrite(query: str) -> dict | None:
    from agents.llm import LLMError, LLMUnavailable, get_client

    client = get_client()
    if not client.available:
        return None
    key = "semsearch:" + hashlib.sha1(query.encode()).hexdigest()
    if (cached := cache.get(key)) is not None:
        return cached or None
    from .models import Intent

    try:
        res = client.complete_json(
            system=("You translate support-desk search queries for a B2B hotel travel operations team into English. "
                    "Queries may be in any language, including Hindi, Hinglish, Arabic or Spanish. Return JSON with keys "
                    "english (short English rewrite), intents (list of matching codes from: "
                    + ", ".join(Intent.values) + "), keywords (list of names/places/ids to match literally)."),
            user=query, required_keys=["english", "intents"], temperature=0.0,
        )
        data = res.data
    except (LLMError, LLMUnavailable):
        data = {}
    cache.set(key, data, 3600)
    return data or None


def parse_query(query: str) -> ParsedQuery:
    concepts, spans = extract_concepts(query)
    engine = "local-multilingual"
    english = ""
    llm = _llm_rewrite(query)
    llm_intents: list[str] = []
    if llm:
        english = str(llm.get("english") or "")[:300]
        extra, extra_spans = extract_concepts(english)
        for k, v in extra.items():
            concepts[k] = max(concepts.get(k, 0), v)
        spans |= extra_spans
        llm_intents = [i for i in llm.get("intents") or [] if isinstance(i, str)]
        engine = "llm+local-multilingual"
    intents: dict[str, float] = {}
    for c in concepts:
        for intent, w in CONCEPTS[c]["intents"].items():
            intents[intent] = intents.get(intent, 0.0) + w
    for i in llm_intents:
        intents[i] = intents.get(i, 0.0) + 1.0
    # Keywords = query tokens not consumed by a concept phrase
    consumed = set()
    for s in spans:
        consumed.update(tokenize(s))
    kw_source = query + (" " + " ".join(map(str, llm.get("keywords") or [])) if llm else "")
    keywords = [t for t in dict.fromkeys(tokenize(kw_source)) if t not in consumed]
    for tok, key in fuzzy_concepts(keywords).items():
        if key not in concepts:
            concepts[key] = 1
            for intent, w in CONCEPTS[key]["intents"].items():
                intents[intent] = intents.get(intent, 0.0) + w
        keywords.remove(tok)
    refs = [m.group(0).lower().replace("ops", "ops-").replace("--", "-") for m in _TICKET_NO.finditer(query)]
    return ParsedQuery(query, concepts, intents, keywords, detect_languages(query), engine, english, refs)


# ---------------------------------------------------------------------------------------------
# Ranking
# ---------------------------------------------------------------------------------------------
@dataclass
class Hit:
    ticket_id: str
    score: float
    reasons: list[str]


def rank(tickets, query: str, include_internal: bool = True, limit: int = 200) -> tuple[list[Hit], ParsedQuery]:
    tickets = list(tickets)
    pq = parse_query(query)
    if not tickets or not query.strip():
        return [], pq
    docs, idf_tok, idf_con, avgdl = _get_index(tickets, include_internal)
    vocab_grams: dict[str, set[str]] = {}
    total_intent = sum(pq.intents.values()) or 1.0
    q_lower = query.strip().lower()
    hits: list[Hit] = []
    k1, b = 1.2, 0.75
    for d in docs:
        score = 0.0
        reasons: list[str] = []
        # exact identifiers
        if q_lower == d.ticket_number or q_lower == d.tboh or d.ticket_number in pq.ticket_refs:
            score += 50
            reasons.append("Exact ID")
        elif d.tboh and d.tboh in q_lower:
            score += 30
            reasons.append("TBOH")
        # concepts
        matched = [c for c in pq.concepts if c in d.concepts]
        for c in matched:
            score += idf_con.get(c, 1.0) * (1.5 + 0.3 * min(d.concepts[c], 3))
        if matched:
            reasons.extend(CONCEPTS[c]["label"] for c in matched if c != "urgent")
        # intent prior
        if pq.intents.get(d.intent):
            score += 3.0 * pq.intents[d.intent] / total_intent * min(3, len(pq.concepts)) ** 0.5
        # urgency
        if "urgent" in pq.concepts and d.priority in ("HIGH", "CRITICAL"):
            score += 1.5
            reasons.append("High priority")
        # lexical BM25 + fuzzy
        for kw in pq.keywords:
            tf = d.tf.get(kw, 0)
            if tf:
                idf = idf_tok.get(kw, 0.5)
                score += idf * (tf * (k1 + 1)) / (tf + k1 * (1 - b + b * d.length / avgdl)) * 1.4
                reasons.append(f'"{kw}"')
            elif len(kw) >= 4 and not kw.isdigit():
                qg = _trigrams(kw)
                best, best_tok = 0.0, ""
                for tok in d.tf:
                    if abs(len(tok) - len(kw)) > 2 or tok.isdigit():
                        continue
                    g = vocab_grams.get(tok) or vocab_grams.setdefault(tok, _trigrams(tok))
                    sim = len(qg & g) / len(qg | g)
                    if sim > best:
                        best, best_tok = sim, tok
                if best >= 0.4:
                    score += idf_tok.get(best_tok, 0.5) * best * 1.2
                    reasons.append(f'"{best_tok}"≈')
        if score > 0:
            hits.append(Hit(d.ticket_id, score, list(dict.fromkeys(reasons))[:4]))
    hits.sort(key=lambda h: -h.score)
    if hits:
        top = hits[0].score
        # Keep results that are reasonably close to the best match, so noise from a single weak
        # concept doesn't flood the list.
        cutoff = max(1.0, top * 0.4)
        hits = [h for h in hits if h.score >= cutoff]
    for h in hits:
        h.score = round(min(1.0, h.score / (hits[0].score or 1)), 3)
    return hits[:limit], pq
