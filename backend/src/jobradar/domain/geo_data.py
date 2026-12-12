"""Reference data for locations: ISO 3166-1 countries, named regions, cities, aliases.

Seeded into ``country``, ``geo_region`` and ``geo_region_country`` by migration 0017b
and used by :mod:`jobradar.domain.geo`. Append-only: a later change adds rows.
"""

from __future__ import annotations

# ISO 3166-1 alpha-2 code, English short name.
_COUNTRIES = """
AD Andorra|AE United Arab Emirates|AF Afghanistan|AG Antigua and Barbuda|AI Anguilla
AL Albania|AM Armenia|AO Angola|AQ Antarctica|AR Argentina|AS American Samoa|AT Austria
AU Australia|AW Aruba|AX Åland Islands|AZ Azerbaijan|BA Bosnia and Herzegovina|BB Barbados
BD Bangladesh|BE Belgium|BF Burkina Faso|BG Bulgaria|BH Bahrain|BI Burundi|BJ Benin
BL Saint Barthélemy|BM Bermuda|BN Brunei|BO Bolivia|BQ Caribbean Netherlands|BR Brazil
BS Bahamas|BT Bhutan|BV Bouvet Island|BW Botswana|BY Belarus|BZ Belize|CA Canada
CC Cocos (Keeling) Islands|CD Democratic Republic of the Congo|CF Central African Republic
CG Republic of the Congo|CH Switzerland|CI Côte d'Ivoire|CK Cook Islands|CL Chile|CM Cameroon
CN China|CO Colombia|CR Costa Rica|CU Cuba|CV Cabo Verde|CW Curaçao|CX Christmas Island
CY Cyprus|CZ Czechia|DE Germany|DJ Djibouti|DK Denmark|DM Dominica|DO Dominican Republic
DZ Algeria|EC Ecuador|EE Estonia|EG Egypt|EH Western Sahara|ER Eritrea|ES Spain|ET Ethiopia
FI Finland|FJ Fiji|FK Falkland Islands|FM Micronesia|FO Faroe Islands|FR France|GA Gabon
GB United Kingdom|GD Grenada|GE Georgia|GF French Guiana|GG Guernsey|GH Ghana|GI Gibraltar
GL Greenland|GM Gambia|GN Guinea|GP Guadeloupe|GQ Equatorial Guinea|GR Greece
GS South Georgia and the South Sandwich Islands|GT Guatemala|GU Guam|GW Guinea-Bissau|GY Guyana
HK Hong Kong|HM Heard Island and McDonald Islands|HN Honduras|HR Croatia|HT Haiti|HU Hungary
ID Indonesia|IE Ireland|IL Israel|IM Isle of Man|IN India|IO British Indian Ocean Territory
IQ Iraq|IR Iran|IS Iceland|IT Italy|JE Jersey|JM Jamaica|JO Jordan|JP Japan|KE Kenya
KG Kyrgyzstan|KH Cambodia|KI Kiribati|KM Comoros|KN Saint Kitts and Nevis|KP North Korea
KR South Korea|KW Kuwait|KY Cayman Islands|KZ Kazakhstan|LA Laos|LB Lebanon|LC Saint Lucia
LI Liechtenstein|LK Sri Lanka|LR Liberia|LS Lesotho|LT Lithuania|LU Luxembourg|LV Latvia
LY Libya|MA Morocco|MC Monaco|MD Moldova|ME Montenegro|MF Saint Martin|MG Madagascar
MH Marshall Islands|MK North Macedonia|ML Mali|MM Myanmar|MN Mongolia|MO Macao
MP Northern Mariana Islands|MQ Martinique|MR Mauritania|MS Montserrat|MT Malta|MU Mauritius
MV Maldives|MW Malawi|MX Mexico|MY Malaysia|MZ Mozambique|NA Namibia|NC New Caledonia|NE Niger
NF Norfolk Island|NG Nigeria|NI Nicaragua|NL Netherlands|NO Norway|NP Nepal|NR Nauru|NU Niue
NZ New Zealand|OM Oman|PA Panama|PE Peru|PF French Polynesia|PG Papua New Guinea|PH Philippines
PK Pakistan|PL Poland|PM Saint Pierre and Miquelon|PN Pitcairn|PR Puerto Rico|PS Palestine
PT Portugal|PW Palau|PY Paraguay|QA Qatar|RE Réunion|RO Romania|RS Serbia|RU Russia|RW Rwanda
SA Saudi Arabia|SB Solomon Islands|SC Seychelles|SD Sudan|SE Sweden|SG Singapore
SH Saint Helena|SI Slovenia|SJ Svalbard and Jan Mayen|SK Slovakia|SL Sierra Leone|SM San Marino
SN Senegal|SO Somalia|SR Suriname|SS South Sudan|ST São Tomé and Príncipe|SV El Salvador
SX Sint Maarten|SY Syria|SZ Eswatini|TC Turks and Caicos Islands|TD Chad
TF French Southern Territories|TG Togo|TH Thailand|TJ Tajikistan|TK Tokelau|TL Timor-Leste
TM Turkmenistan|TN Tunisia|TO Tonga|TR Türkiye|TT Trinidad and Tobago|TV Tuvalu|TW Taiwan
TZ Tanzania|UA Ukraine|UG Uganda|UM United States Minor Outlying Islands|US United States
UY Uruguay|UZ Uzbekistan|VA Vatican City|VC Saint Vincent and the Grenadines|VE Venezuela
VG British Virgin Islands|VI U.S. Virgin Islands|VN Vietnam|VU Vanuatu|WF Wallis and Futuna
WS Samoa|YE Yemen|YT Mayotte|ZA South Africa|ZM Zambia|ZW Zimbabwe
"""
COUNTRIES: dict[str, str] = dict(
    (item.strip()[:2], item.strip()[3:])
    for line in _COUNTRIES.strip().splitlines()
    for item in line.split("|")
)

# Currency per country, only where it is a single, well-known national currency.
CURRENCIES: dict[str, str] = {
    "US": "USD", "IN": "INR", "GB": "GBP", "CA": "CAD", "AU": "AUD", "NZ": "NZD",
    "SG": "SGD", "HK": "HKD", "JP": "JPY", "CN": "CNY", "KR": "KRW", "CH": "CHF",
    "SE": "SEK", "NO": "NOK", "DK": "DKK", "PL": "PLN", "CZ": "CZK", "HU": "HUF",
    "RO": "RON", "IL": "ILS", "AE": "AED", "SA": "SAR", "QA": "QAR", "BH": "BHD",
    "OM": "OMR", "KW": "KWD", "BR": "BRL", "MX": "MXN", "AR": "ARS", "CL": "CLP",
    "CO": "COP", "ZA": "ZAR", "NG": "NGN", "KE": "KES", "EG": "EGP", "TR": "TRY",
    "PH": "PHP", "ID": "IDR", "MY": "MYR", "TH": "THB", "VN": "VND", "PK": "PKR",
    "BD": "BDT", "LK": "LKR", "NP": "NPR", "TW": "TWD", "UA": "UAH",
    **{c: "EUR" for c in (
        "AT", "BE", "CY", "DE", "EE", "ES", "FI", "FR", "GR", "HR", "IE", "IT", "LT",
        "LU", "LV", "MT", "NL", "PT", "SI", "SK",
    )},
}  # fmt: skip

_EU = "AT BE BG CY CZ DE DK EE ES FI FR GR HR HU IE IT LT LU LV MT NL PL PT RO SE SI SK"
_EUROPE_EXTRA = "GB CH NO IS LI UA RS BA ME MK AL MD BY TR GE AM AZ AD MC SM VA GI IM JE GG FO XK"
_MEA = (
    "AE SA QA BH OM KW IL JO LB IQ IR SY YE PS EG MA DZ TN LY SD ZA NG KE GH ET UG TZ RW SN CI "
    "CM AO MZ ZM ZW BW NA MU MG"
)
_APAC = "IN CN JP KR SG HK TW AU NZ ID MY TH VN PH PK BD LK NP MM KH LA MN BT MV BN MO FJ PG"
_LATAM = "MX GT HN SV NI CR PA CU DO PR CO VE EC PE BO BR PY UY AR CL"
REGIONS: dict[str, tuple[str, set[str]]] = {
    "EU": ("European Union", set(_EU.split())),
    "EUROPE": ("Europe", set(_EU.split()) | set(_EUROPE_EXTRA.split()) - {"XK"}),
    "EMEA": (
        "Europe, Middle East and Africa",
        set(_EU.split()) | set(_EUROPE_EXTRA.split()) - {"XK"} | set(_MEA.split()),
    ),
    "APAC": ("Asia-Pacific", set(_APAC.split())),
    "LATAM": ("Latin America", set(_LATAM.split())),
    "NA": ("North America", {"US", "CA", "MX"}),
    "AMERICAS": ("Americas", {"US", "CA"} | set(_LATAM.split())),
    "DACH": ("Germany, Austria, Switzerland", {"DE", "AT", "CH"}),
    "NORDICS": ("Nordic countries", {"SE", "NO", "DK", "FI", "IS"}),
    "GCC": ("Gulf Cooperation Council", {"AE", "SA", "QA", "BH", "OM", "KW"}),
}

# Names and short forms that mean a country (lower case).
COUNTRY_ALIASES: dict[str, str] = {
    "usa": "US", "u.s.": "US", "u.s.a.": "US", "us": "US", "united states of america": "US",
    "america": "US", "uk": "GB", "u.k.": "GB", "england": "GB", "scotland": "GB",
    "wales": "GB", "great britain": "GB", "britain": "GB", "northern ireland": "GB",
    "uae": "AE", "u.a.e.": "AE", "emirates": "AE", "ksa": "SA", "holland": "NL",
    "the netherlands": "NL", "czech republic": "CZ", "korea": "KR", "republic of korea": "KR",
    "turkey": "TR", "russian federation": "RU", "viet nam": "VN", "bharat": "IN",
    "deutschland": "DE", "espana": "ES", "españa": "ES", "brasil": "BR", "méxico": "MX",
    "ivory coast": "CI", "macau": "MO", "swiss": "CH",
    "republic of ireland": "IE", "the united states": "US", "united states (us)": "US",
    "the uk": "GB", "united kingdom (uk)": "GB",
}  # fmt: skip

# Cities common in tech postings → country. A name used in several countries is left
# out (Cambridge, Hyderabad, Birmingham, Portland...), so it needs a country to resolve.
CITIES: dict[str, str] = {
    "bengaluru": "IN", "bangalore": "IN", "mumbai": "IN", "bombay": "IN", "pune": "IN",
    "chennai": "IN", "madras": "IN", "gurugram": "IN", "gurgaon": "IN", "noida": "IN",
    "new delhi": "IN", "delhi": "IN", "kolkata": "IN", "ahmedabad": "IN", "kochi": "IN",
    "jaipur": "IN", "chandigarh": "IN", "indore": "IN", "coimbatore": "IN",
    "thiruvananthapuram": "IN", "trivandrum": "IN", "mysuru": "IN", "mysore": "IN",
    "san francisco": "US", "new york": "US", "new york city": "US", "nyc": "US",
    "seattle": "US", "austin": "US", "boston": "US", "chicago": "US", "los angeles": "US",
    "mountain view": "US", "palo alto": "US", "menlo park": "US", "sunnyvale": "US",
    "san jose": "US", "san diego": "US", "denver": "US", "atlanta": "US", "dallas": "US",
    "houston": "US", "miami": "US", "washington dc": "US", "washington, d.c.": "US",
    "philadelphia": "US", "pittsburgh": "US", "salt lake city": "US", "raleigh": "US",
    "redmond": "US", "bellevue": "US", "cupertino": "US", "santa clara": "US",
    "london": "GB", "manchester": "GB", "edinburgh": "GB", "bristol": "GB",
    "dublin": "IE", "berlin": "DE", "munich": "DE", "münchen": "DE", "hamburg": "DE",
    "frankfurt": "DE", "cologne": "DE", "köln": "DE", "stuttgart": "DE",
    "amsterdam": "NL", "rotterdam": "NL", "eindhoven": "NL", "utrecht": "NL",
    "paris": "FR", "lyon": "FR", "madrid": "ES", "barcelona": "ES", "lisbon": "PT",
    "porto": "PT", "milan": "IT", "rome": "IT", "zurich": "CH", "zürich": "CH",
    "geneva": "CH", "vienna": "AT", "stockholm": "SE", "copenhagen": "DK", "oslo": "NO",
    "helsinki": "FI", "warsaw": "PL", "krakow": "PL", "kraków": "PL", "wroclaw": "PL",
    "prague": "CZ", "budapest": "HU", "bucharest": "RO", "athens": "GR",
    "tallinn": "EE", "riga": "LV", "vilnius": "LT", "brussels": "BE", "luxembourg": "LU",
    "toronto": "CA", "vancouver": "CA", "montreal": "CA", "montréal": "CA",
    "ottawa": "CA", "calgary": "CA", "waterloo": "CA", "singapore": "SG",
    "hong kong": "HK", "tokyo": "JP", "osaka": "JP", "seoul": "KR", "shanghai": "CN",
    "beijing": "CN", "shenzhen": "CN", "taipei": "TW", "sydney": "AU", "melbourne": "AU",
    "brisbane": "AU", "auckland": "NZ", "wellington": "NZ", "dubai": "AE",
    "abu dhabi": "AE", "riyadh": "SA", "doha": "QA", "tel aviv": "IL", "jakarta": "ID",
    "kuala lumpur": "MY", "bangkok": "TH", "manila": "PH", "ho chi minh city": "VN",
    "hanoi": "VN", "karachi": "PK", "lahore": "PK", "islamabad": "PK", "dhaka": "BD",
    "colombo": "LK", "kathmandu": "NP", "são paulo": "BR", "sao paulo": "BR",
    "rio de janeiro": "BR", "mexico city": "MX", "buenos aires": "AR", "bogotá": "CO",
    "bogota": "CO", "santiago": "CL", "lima": "PE", "cape town": "ZA",
    "johannesburg": "ZA", "lagos": "NG", "nairobi": "KE", "cairo": "EG",
    "istanbul": "TR", "kyiv": "UA", "kiev": "UA",
}  # fmt: skip

# US states and Canadian provinces by code, for "Austin, TX" style locations.
US_STATES = set(
    [
        "AL",
        "AK",
        "AZ",
        "AR",
        "CA",
        "CO",
        "CT",
        "DE",
        "FL",
        "GA",
        "HI",
        "ID",
        "IL",
        "IN",
        "IA",
        "KS",
        "KY",
        "LA",
        "ME",
        "MD",
        "MA",
        "MI",
        "MN",
        "MS",
        "MO",
        "MT",
        "NE",
        "NV",
        "NH",
        "NJ",
        "NM",
        "NY",
        "NC",
        "ND",
        "OH",
        "OK",
        "OR",
        "PA",
        "RI",
        "SC",
        "SD",
        "TN",
        "TX",
        "UT",
        "VT",
        "VA",
        "WA",
        "WV",
        "WI",
        "WY",
        "DC",
    ]
)
CA_PROVINCES = set(["AB", "BC", "MB", "NB", "NL", "NS", "NT", "NU", "ON", "PE", "QC", "SK", "YT"])

# US state names, for "Remote - California" style locations (M3.4e). Georgia is left out
# because it is also a country.
US_STATE_NAMES: dict[str, str] = {
    "alabama": "AL", "alaska": "AK", "arizona": "AZ", "arkansas": "AR", "california": "CA",
    "colorado": "CO", "connecticut": "CT", "delaware": "DE", "florida": "FL", "hawaii": "HI",
    "idaho": "ID", "illinois": "IL", "indiana": "IN", "iowa": "IA", "kansas": "KS",
    "kentucky": "KY", "louisiana": "LA", "maine": "ME", "maryland": "MD",
    "massachusetts": "MA", "michigan": "MI", "minnesota": "MN", "mississippi": "MS",
    "missouri": "MO", "montana": "MT", "nebraska": "NE", "nevada": "NV",
    "new hampshire": "NH", "new jersey": "NJ", "new mexico": "NM", "north carolina": "NC",
    "north dakota": "ND", "ohio": "OH", "oklahoma": "OK", "oregon": "OR",
    "pennsylvania": "PA", "rhode island": "RI", "south carolina": "SC", "south dakota": "SD",
    "tennessee": "TN", "texas": "TX", "utah": "UT", "vermont": "VT", "virginia": "VA",
    "washington": "WA", "west virginia": "WV", "wisconsin": "WI", "wyoming": "WY",
    "district of columbia": "DC",
}  # fmt: skip
