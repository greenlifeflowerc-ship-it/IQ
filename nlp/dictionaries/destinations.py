"""Destination dictionary: IATA code → {ar (diacritized), en}.

Seed data from BUILD_SPEC §6.3. Extensible at runtime via the dashboard
(see storage of overrides) — keep codes upper-case; lookups are case-insensitive.
"""
from __future__ import annotations

DESTINATIONS: dict[str, dict[str, str]] = {
    "DXB": {"ar": "دُبَي", "en": "Dubai"},
    "AUH": {"ar": "أَبُو ظَبِي", "en": "Abu Dhabi"},
    "IST": {"ar": "إِسْطَنْبُول", "en": "Istanbul"},
    "SAW": {"ar": "إِسْطَنْبُول صَبِيحَة", "en": "Istanbul Sabiha"},
    "AMM": {"ar": "عَمَّان", "en": "Amman"},
    "ESB": {"ar": "أَنْقَرَة", "en": "Ankara"},
    "DOH": {"ar": "الدَّوْحَة", "en": "Doha"},
    "ADB": {"ar": "إِزْمِير", "en": "Izmir"},
    "JED": {"ar": "جِدَّة", "en": "Jeddah"},
    "GYD": {"ar": "بَاكُو", "en": "Baku"},
    "RUH": {"ar": "الرِّيَاض", "en": "Riyadh"},
    "TBS": {"ar": "تِبْلِيسِي", "en": "Tbilisi"},
    "KWI": {"ar": "الْكُوَيْت", "en": "Kuwait"},
    "EVN": {"ar": "يِرِيفَان", "en": "Yerevan"},
    "BAH": {"ar": "الْبَحْرَيْن", "en": "Bahrain"},
    "MHD": {"ar": "مَشْهَد", "en": "Mashhad"},
    "MCT": {"ar": "مَسْقَط", "en": "Muscat"},
    "DAM": {"ar": "دِمَشْق", "en": "Damascus"},
    "CAI": {"ar": "الْقَاهِرَة", "en": "Cairo"},
    "BEG": {"ar": "بِلْغْرَاد", "en": "Belgrade"},
    "BEY": {"ar": "بَيْرُوت", "en": "Beirut"},
    "VIE": {"ar": "فِيِيَنَّا", "en": "Vienna"},
    "BGW": {"ar": "بَغْدَاد", "en": "Baghdad"},
    "IEV": {"ar": "كِييف", "en": "Kyiv"},
    "BSR": {"ar": "الْبَصْرَة", "en": "Basra"},
    "MSQ": {"ar": "مِينْسْك", "en": "Minsk"},
    "NJF": {"ar": "النَّجَف", "en": "Najaf"},
    "THR": {"ar": "طَهْرَان", "en": "Tehran"},
    "EBL": {"ar": "أَرْبِيل", "en": "Erbil"},
    "DEL": {"ar": "نِيُودِلْهِي", "en": "New Delhi"},
    "ISU": {"ar": "السُّلَيْمَانِيَّة", "en": "Sulaymaniyah"},
    "BOM": {"ar": "مُومْبَاي", "en": "Mumbai"},
    "OSM": {"ar": "الْمَوْصِل", "en": "Mosul"},
    "LHR": {"ar": "لَنْدَن", "en": "London"},
    "CDG": {"ar": "بَارِيس", "en": "Paris"},
    "FRA": {"ar": "فْرَانْكْفُورْت", "en": "Frankfurt"},
    "SHJ": {"ar": "الشَّارِقَة", "en": "Sharjah"},
    "HBE": {"ar": "الْإِسْكَنْدَرِيَّة", "en": "Alexandria"},
}

# ---------------------------------------------------------------------------
# Diacritized Arabic for major world cities. Used to give correct pronunciation
# to the full world-airport list below (keyed by the English city name from the
# airportsdata package). Airports whose city isn't here fall back to the English
# name in the Arabic slot — refine any of them via the dashboard override store.
# ---------------------------------------------------------------------------
CITY_AR: dict[str, str] = {
    # الخليج والشرق الأوسط
    "Dubai": "دُبَي", "Abu Dhabi": "أَبُو ظَبِي", "Sharjah": "الشَّارِقَة",
    "Doha": "الدَّوْحَة", "Kuwait": "الْكُوَيْت", "Manama": "الْمَنَامَة",
    "Muscat": "مَسْقَط", "Riyadh": "الرِّيَاض", "Jeddah": "جِدَّة",
    "Dammam": "الدَّمَّام", "Medina": "الْمَدِينَة الْمُنَوَّرَة", "Mecca": "مَكَّة الْمُكَرَّمَة",
    "Taif": "الطَّائِف", "Amman": "عَمَّان", "Aqaba": "الْعَقَبَة",
    "Beirut": "بَيْرُوت", "Damascus": "دِمَشْق", "Aleppo": "حَلَب",
    "Cairo": "الْقَاهِرَة", "Alexandria": "الْإِسْكَنْدَرِيَّة", "Luxor": "الْأُقْصُر",
    "Sharm el-Sheikh": "شَرْم الشَّيْخ", "Hurghada": "الْغَرْدَقَة",
    "Baghdad": "بَغْدَاد", "Basra": "الْبَصْرَة", "Najaf": "النَّجَف",
    "Erbil": "أَرْبِيل", "Sulaymaniyah": "السُّلَيْمَانِيَّة", "Mosul": "الْمَوْصِل",
    "Sanaa": "صَنْعَاء", "Aden": "عَدَن", "Khartoum": "الْخَرْطُوم",
    "Tehran": "طَهْرَان", "Mashhad": "مَشْهَد", "Isfahan": "أَصْفَهَان",
    "Jerusalem": "الْقُدْس", "Tripoli": "طَرَابُلُس", "Benghazi": "بِنْغَازِي",
    "Tunis": "تُونُس", "Algiers": "الْجَزَائِر", "Casablanca": "الدَّار الْبَيْضَاء",
    "Rabat": "الرِّبَاط", "Nouakchott": "نُوَاكْشُوط",
    # تركيا والقوقاز
    "Istanbul": "إِسْطَنْبُول", "Ankara": "أَنْقَرَة", "Izmir": "إِزْمِير",
    "Antalya": "أَنْطَالْيَا", "Baku": "بَاكُو", "Tbilisi": "تِبْلِيسِي",
    "Yerevan": "يِرِيفَان",
    # أوروبا
    "London": "لَنْدَن", "Manchester": "مَانْشِسْتَر", "Paris": "بَارِيس",
    "Frankfurt": "فْرَانْكْفُورْت", "Berlin": "بِرْلِين", "Munich": "مِيُونِخ",
    "Amsterdam": "أَمْسْتِرْدَام", "Brussels": "بْرُوكْسِل", "Vienna": "فِيِيَنَّا",
    "Rome": "رُومَا", "Milan": "مِيلَانُو", "Madrid": "مَدْرِيد",
    "Barcelona": "بَرْشَلُونَة", "Lisbon": "لِشْبُونَة", "Zurich": "زُيُورِخ",
    "Geneva": "جِنِيف", "Athens": "أَثِينَا", "Stockholm": "سْتُوكْهُولْم",
    "Oslo": "أُوسْلُو", "Copenhagen": "كُوبِنْهَاغِن", "Moscow": "مُوسْكُو",
    "Kyiv": "كِييف", "Minsk": "مِينْسْك", "Warsaw": "وَارْسُو",
    "Budapest": "بُودَابِسْت", "Belgrade": "بِلْغْرَاد", "Bucharest": "بُوخَارِسْت",
    "Dublin": "دَبْلِن", "Sofia": "صُوفِيَا",
    # آسيا
    "New Delhi": "نِيُودِلْهِي", "Delhi": "دِلْهِي", "Mumbai": "مُومْبَاي",
    "Karachi": "كَرَاتْشِي", "Islamabad": "إِسْلَام آبَاد", "Lahore": "لَاهُور",
    "Dhaka": "دَكَّا", "Kabul": "كَابُل", "Colombo": "كُولُومْبُو",
    "Bangkok": "بَانْكُوك", "Kuala Lumpur": "كُوَالَالَمْبُور", "Singapore": "سِنْغَافُورَة",
    "Jakarta": "جَاكَرْتَا", "Manila": "مَانِيلَا", "Beijing": "بِكِين",
    "Shanghai": "شَنْغْهَاي", "Guangzhou": "قُوَانْغْجُو", "Hong Kong": "هُونْغ كُونْغ",
    "Tokyo": "طُوكْيُو", "Osaka": "أُوسَاكَا", "Seoul": "سِيُول",
    # الأمريكتان
    "New York": "نِيُويُورْك", "Los Angeles": "لُوس أَنْجِلِس", "Chicago": "شِيكَاغُو",
    "Washington": "وَاشِنْطُن", "Miami": "مِيَامِي", "Houston": "هِيُوسْتُن",
    "Toronto": "تُورُنْتُو", "Montreal": "مُونْتْرِيَال",
    "Mexico City": "مِكْسِيكُو سِيتِي", "Sao Paulo": "سَاو بَاوْلُو",
    # أفريقيا وأوقيانوسيا
    "Nairobi": "نَيْرُوبِي", "Addis Ababa": "أَدِيس أَبَابَا", "Lagos": "لَاغُوس",
    "Johannesburg": "جُوهَانِسْبِرْغ", "Cape Town": "كِيب تَاوْن", "Dakar": "دَاكَار",
    "Sydney": "سِيدْنِي", "Melbourne": "مِلْبُورْن",
}


def _load_world_airports() -> int:
    """Populate DESTINATIONS with every IATA airport from the airportsdata
    package (offline). Curated entries above are preserved; uncurated airports
    get their English city name (with Arabic from CITY_AR when available)."""
    try:
        import airportsdata
    except Exception:  # package missing → keep the curated list only
        return 0
    added = 0
    for code, info in airportsdata.load("IATA").items():
        code = code.upper()
        if code in DESTINATIONS:
            continue
        city = (info.get("city") or "").strip()
        label = city or (info.get("name") or "").strip()
        if not label:
            continue
        DESTINATIONS[code] = {"ar": CITY_AR.get(city, label), "en": label}
        added += 1
    return added


# All world airports are loaded at import so every IATA code is recognized.
WORLD_AIRPORTS_LOADED = _load_world_airports()


def get_destination(code: str) -> dict[str, str] | None:
    """Case-insensitive lookup. Returns ``{'ar':..., 'en':...}`` or ``None``."""
    if not code:
        return None
    return DESTINATIONS.get(code.strip().upper())


__all__ = ["DESTINATIONS", "CITY_AR", "get_destination", "WORLD_AIRPORTS_LOADED"]
