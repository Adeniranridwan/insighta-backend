import re

COUNTRY_MAP = {
    "nigeria": "NG", "ghana": "GH", "kenya": "KE", "angola": "AO",
    "tanzania": "TZ", "ethiopia": "ET", "cameroon": "CM", "uganda": "UG",
    "senegal": "SN", "mali": "ML", "niger": "NE", "benin": "BJ",
    "togo": "TG", "ivory coast": "CI", "côte d'ivoire": "CI",
    "south africa": "ZA", "egypt": "EG", "morocco": "MA", "algeria": "DZ",
    "mozambique": "MZ", "zambia": "ZM", "zimbabwe": "ZW",
    "rwanda": "RW", "somalia": "SO", "sudan": "SD", "chad": "TD",
    "united states": "US", "usa": "US", "uk": "GB", "united kingdom": "GB",
    "france": "FR", "germany": "DE", "india": "IN", "brazil": "BR",
    "canada": "CA", "australia": "AU", "china": "CN", "japan": "JP",
}

AGE_GROUP_MAP = {
    "child": "child", "children": "child",
    "teenager": "teenager", "teenagers": "teenager", "teen": "teenager", "teens": "teenager",
    "adult": "adult", "adults": "adult",
    "senior": "senior", "seniors": "senior", "elderly": "senior",
}


def parse_nl_query(q: str) -> dict | None:
    q = q.lower().strip()
    filters = {}
    matched = False

    if re.search(r'\bmales?\b', q):
        filters["gender"] = "male"; matched = True
    elif re.search(r'\bfemales?\b|\bwomen\b|\bwoman\b|\bgirls?\b', q):
        filters["gender"] = "female"; matched = True

    if re.search(r'\byoung\b', q):
        filters["min_age"] = 16; filters["max_age"] = 24; matched = True

    for keyword, group in AGE_GROUP_MAP.items():
        if re.search(rf'\b{keyword}\b', q):
            filters["age_group"] = group; matched = True; break

    m = re.search(r'\b(?:above|over|older than)\s+(\d+)', q)
    if m:
        filters["min_age"] = int(m.group(1)); matched = True

    m = re.search(r'\b(?:below|under|younger than)\s+(\d+)', q)
    if m:
        filters["max_age"] = int(m.group(1)); matched = True

    m = re.search(r'\b(?:aged?)\s+(\d+)', q)
    if m:
        age = int(m.group(1))
        filters["min_age"] = age; filters["max_age"] = age; matched = True

    m = re.search(r'\b(?:from|in)\s+([a-z\s\']+?)(?:\s*$|\s+(?:and|who|with|aged|above|below|over|under))', q)
    if m:
        country_raw = m.group(1).strip()
        country_id  = COUNTRY_MAP.get(country_raw)
        if country_id:
            filters["country_id"] = country_id; matched = True

    return filters if matched else None
