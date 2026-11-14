import re
from re import Match
from typing import Optional

from c4de.common import re_if
from c4de.sources.domain import Item

IGNORE_TEMPLATES = ["BookCite", "=", "Subtitles", "PAGENAME", "WorksNeedsReview", "Planetnamia", "GalaxyMapHyperlanes", "LegendsSystemPlacement", "SliceRegion", "Battlenamia"]
IGNORED_MODES = ["Nav", "Dates", "Logic", "Skip"]


COLLAPSE = {
    "GalaxyMapAppendix": "Star Systems of the Galaxy",
    "GalaxyMapPoster": "Star Wars Galaxy Map (poster)",
    "StarWarsGalaxyMap": "Star Wars Galaxy Map",
    "TMAG-DE": "Star Wars: The Mandalorian and Grogu — The Director's Experience",
    "GalaxiesAED": "Star Wars Galaxies: An Empire Divided",
    "GalaxiesNGE": "Star Wars Galaxies",
}

PROTECTED = {
    "HighRepublicReaderGuide": "Star Wars: The High Republic: Chronological Reader's Guide",
    "FindtheForce": "Find the Force",
    "CSWECite": "The Complete Star Wars Encyclopedia",
    "TFU": "Star Wars: The Force Unleashed",
    "SWMB": "Star Wars Miniatures Battles",
    "Sphero": "Star Wars Droids App by Sphero|2017-08-31",
    "TCWA": "Star Wars: Clone Wars Adventures (video game)",
    "GEStaff": "Star Wars: Galaxy's Edge",
    **{f"CalendarCite|{y}": f"Star Wars Day-at-a-Time Calendar 20{y}" for y in range(15, 30)}
}


PROTECTED_WITH_CARD = {
    "GalaxysEdge": "Star Wars: Galaxy's Edge",
    "GEAttr": "Star Wars: Galaxy's Edge",
    "GalacticStarcruiser": "Star Wars: Galactic Starcruiser",
    "GSAttr": "Star Wars: Galactic Starcruiser",
    "DatapadCite": "Star Wars: Datapad",
}


REFERENCE_MAGAZINES = {
    "BuildFalconCite": ("Star Wars: Build the Millennium Falcon <x>", 0),
    "BuildR2Cite": ("Star Wars: Build Your Own R2-D2 <x>", 0),
    "BuildXWingCite": ("Star Wars: Build Your Own X-Wing <x>", 0),
    "BustCollectionCite": ("Star Wars Bust Collection <x>", 0),
    "DarthVaderCite": ("Star Wars: Darth Vader <x> (magazine)", 50),
    "FalconCite": ("Star Wars: Millennium Falcon <x>", 0),
    "FigurineCite": ("Star Wars: The Official Figurine Collection <x>", 0),
    "HelmetCollectionCite": ("Star Wars Helmet Collection <x>", 0),
    "ShipsandVehiclesCite": ("Star Wars Starships & Vehicles <x>", 0),
    "StarshipsVehiclesCite": ("Star Wars: The Official Starships & Vehicles Collection <x>", 0),
}

TEMPLATE_MAPPING = {
    "KOTORbackups":  {
        "0": "The Taris Holofeed: Prime Edition",
        "13": "The Admiral's List: Jimas Veltraa Memorial Edition",
        "14": "The Adjudicator Special Report: The Outer Rim",
        "15": "The Taris Holofeed: Siege Edition",
        "16": "The Admiral's List: Remember Serroco! Edition",
        "17": "Adascorp Fiscal Period Financial Report and Outlook: Message from the Chief Executive",
        "18": "The Taris Holofeed: Invasion Edition",
        "19": "Adascorp Fiscal Period Financial Report and Outlook: Field Report: Project Black Harvest",
        "20": "The Adjudicator Special Report: Tools of the Trade",
        "21": "The Taris Holofeed Special Proclamation",
        "22": "The Admiral's List: Karath Home Safely",
        "23": "The Adjudicator Special Report: The Colonies",
        "24": "Galactic Republic Defense Ministry Daily Brief KD0092",
    },
    "EpIAdv": {
        "1": "Episode I Adventures 1: Search for the Lost Jedi",
        "2": "Episode I Adventures 2: The Bartokk Assassins",
        "3": "Episode I Adventures 3: The Fury of Darth Maul",
        "4": "Episode I Adventures 4: Jedi Emergency",
        "5": "Episode I Adventures 5: The Ghostling Children",
        "6": "Episode I Adventures 6: The Hunt for Anakin Skywalker",
        "7": "Episode I Adventures 7: Capture Arawynne",
        "8": "Episode I Adventures 8: Trouble on Tatooine",
        "9": "Episode I Adventures 9: Rescue in the Core",
        "10": "Episode I Adventures 10: Festival of Warriors",
        "11": "Episode I Adventures 11: Pirates from Beyond the Sea",
        "12": "Episode I Adventures 12: The Bongo Rally",
        "13": "Episode I Adventures 13: Danger on Naboo",
        "14": "Episode I Adventures 14: Podrace to Freedom",
        "15": "Episode I Adventures 15: The Final Battle"
    },
    "SchAdv": {
        "1": "Star Wars Adventures 1: Hunt the Sun Runner",
        "2": "Star Wars Adventures 2: The Cavern of Screaming Skulls",
        "3": "Star Wars Adventures 3: The Hostage Princess",
        "4": "Star Wars Adventures 4: Jango Fett vs. the Razor Eaters",
        "5": "Star Wars Adventures 5: The Shape-Shifter Strikes",
        "6": "Star Wars Adventures 6: The Warlords of Balmorra",
        "7": "Star Wars Adventures 7: The Ghostling Children",
        "8": "Star Wars Adventures 8: The Hunt for Anakin Skywalker",
        "9": "Star Wars Adventures 9: Capture Arawynne",
        "10": "Star Wars Adventures 10: Trouble on Tatooine",
        "11": "Star Wars Adventures 11: Danger on Naboo",
        "12": "Star Wars Adventures 12: Podrace to Freedom",
        "13": "Star Wars Adventures 13: The Final Battle",
    },
    "Film": {
        "I": "Star Wars: Episode I The Phantom Menace",
        "1": "Star Wars: Episode I The Phantom Menace",
        "II": "Star Wars: Episode II Attack of the Clones",
        "2": "Star Wars: Episode II Attack of the Clones",
        "III": "Star Wars: Episode III Revenge of the Sith",
        "3": "Star Wars: Episode III Revenge of the Sith",
        "IV": "Star Wars: Episode IV A New Hope",
        "4": "Star Wars: Episode IV A New Hope",
        "V": "Star Wars: Episode V The Empire Strikes Back",
        "5": "Star Wars: Episode V The Empire Strikes Back",
        "VI": "Star Wars: Episode VI Return of the Jedi",
        "6": "Star Wars: Episode VI Return of the Jedi",
        "VII": "Star Wars: Episode VII The Force Awakens",
        "7": "Star Wars: Episode VII The Force Awakens",
        "VIII": "Star Wars: Episode VIII The Last Jedi",
        "8": "Star Wars: Episode VIII The Last Jedi",
        "IX": "Star Wars: Episode IX The Rise of Skywalker",
        "9": "Star Wars: Episode IX The Rise of Skywalker"
    }
}

PREFIXES = {
    "ChessCite": "Star Wars: The Official Chess Collection <x>",
    "Jedi Temple Challenge": "Episode <x> (Star Wars: Jedi Temple Challenge)",
    "JTC": "Episode <x> (Star Wars: Jedi Temple Challenge)",
    "CW": "Chapter <x> (Star Wars: Clone Wars)",
    "CWACite": "Star Wars: Clone Wars Adventures Volume <x>",
    "InQuestCite": "InQuest Gamer <x>",
    "VaderImmortal": "Vader Immortal – Episode <x>",
    "DisneyGallery": "<x> (Disney Gallery: The Mandalorian)",
    "GroguCutest": "Episode <x> (Grogu Cutest In The Galaxy)",
    "RebuildTheGalaxy": "<x> (Rebuild the Galaxy)",
    "PiecesOfThePast": "<x> (Pieces of the Past)",
    "Tales": "Star Wars Tales <x>",
    "IDWAdventuresCite-2017": "Star Wars Adventures (2017) <x>",
    "IDWAdventuresCite-2020": "Star Wars Adventures (2020) <x>",
    "MandoAdventures": "Star Wars: The Mandalorian Adventures - <x>",
    "VisionsFocus": "Star Wars Visions: Filmmaker Focus#<y>",
}

GAME_TEMPLATES = {
    "SWOR": "Star Wars: Outer Rim",
    "SWR": "Star Wars: Rebellion (board game)"
}

CORE_SETS = {
    "Armada": "Star Wars: Armada Core Set",
    "FFGTCG": "Star Wars: The Card Game Core Set",
    "FFGXW": "Star Wars: X-Wing Miniatures Game Core Set",
    "FFGXW2": "X-Wing Second Edition Core Set",
    "Legion": "Star Wars: Legion Core Set",
    "Shatterpoint": "Star Wars: Shatterpoint Core Set",
    "SWIA": "Star Wars: Imperial Assault Core Set",
    "PocketModel": "Star Wars PocketModel TCG: Base Set",
}


SIMPLE_REPLACEMENTS = [
    (" ", " "), ("|1=", "|"), ("|s=y", ""), ("{{'s}}", "'s"), ("{{'}}", "'"), ("{{!}}", "|"),
    ("…", "&hellip;"), ("{{=}}", "="), ("|}}", "}}"), ("|simple=1", "")
]


def is_nav_or_date_template(template, types: dict):
    return types.get(template.lower().replace("_", " ")) in IGNORED_MODES


def is_nav_template(template, types: dict):
    return types.get(template.lower().replace("_", " ")) == "Nav"


def extract_item(z: str, a: bool, page, types, master=False) -> Optional[Item]:
    """ Extracts an Item object from the given source/appearance line, parsing out the target article and all other
    relevant information.

    :rtype: Item
    """
    for x, y in SIMPLE_REPLACEMENTS:
        z = z.replace(x, y)
    if "SeriesListing" in z or "UnknownListing" in z or "SeriesRef" in z:
        z = re.sub(r"\{\{(Series|Unknown)(Listing|Ref).*?}} ?", "", z)
    z = re.sub(r"{{([A-z]+)]]", "{{\\1}}", re.sub(r"\|[a-z ]+=\|", "|", z))
    while re.search(r"\[\[([^]|\n]+)_", z):
        z = re.sub(r"\[\[([^]|\n]+)_", "[[\\1 ", z)
    while "  " in z:
        z = z.replace("  ", " ")

    s = re.sub(r"\|volume=([0-9])\|([0-9]+)\|", "|\\1.\\2|", z)
    s = re.sub(r"<!--.*?-->", "", s)
    s = re.sub(r"^(.*?\[\[.*?[^ ])#(.*?)(\|.*?]].*?)$", "\\1\\3", s)
    s = re.sub(r" ?\{\{(Ab|[Rr]eprint)\|.*?}}", "", s)
    s = re.sub(r"^(Parent: )*", "", s)
    s = re.sub(r" +(\|[a-z _]+=)", "\\1", s)
    s = s.replace("|d=y", "")
    if s.count("{") == 2 and s.count("}") == 1:
        s += "}"
    for i, j in COLLAPSE.items():
        if "{{" + i + "|" in s or "{{" + i + "}}" in s:
            return Item(z, types.get(i, "General"), a, target=j, template=i)
    for i, j in PROTECTED.items():
        if "{{" + i + "|" in s or "{{" + i + "}}" in s:
            d = None
            if "|" in j:
                j, d = j.split("|", 1)
            return Item(z, types.get(i, "General"), a, target=j, template=i, protected_format=True, date=d)
    if "ProductionBrief" in s:
        y = re.search(r"\{\{ProductionBrief/(.*?)(\|.*?)?}}", s)
        if y:
            return Item(z, "General", a, target=f"Production Brief: {y.group(1)}")

    s = re.sub(r"''(\[[^\[].*?[^]]])''", "\\1", s)
    # Plaintext links not wrapped in WebCite or OfficialSite
    if s.count("[") == 1 and s.count("]") == 1 and "WebCite" not in s:
        x = re.search(r"\[(https?://)(w?w?w?\.?web\.archive.org/web/([0-9]+)/)?(.*?\.[a-z]+/(.*?)) (.*?)]", s)
        if x:
            return Item(z, "Basic", a, url=x.group(5), full_url=x.group(1) + x.group(4), text=x.group(6), archivedate=x.group(3))
        x = re.search(r"\[(https?://)(w?w?w?\.?web\.archive.org/web/([0-9]+)/)?(.*?) (.*?)]", s)
        if x:
            return Item(z, "Basic", a, url=x.group(4), full_url=x.group(1) + x.group(4), text=x.group(5), archivedate=x.group(3))

    if s.count("{{") > s.count("}}"):
        print(f"Cannot parse invalid line on {page}: {s}")
        return Item(z, "General", a, invalid=True)
    elif s.count("{{") == 0 and s.count("[[") == 0:
        print(f"Cannot parse invalid line on {page}: {s}")
        return Item(z, "General", a, invalid=True)

    # Parent/child items not listed in StoryCite or appropriate template
    m = re.search(r"[\"']*?\[\[(?P<t>.*?)(\|.*?)?]],?[\"']*?,? ?([A-z]*? ?(published )?in |via|,[\"']*|-|–|—|&mdash;|&ndash;|:| \() ?(the )?['\"]*\[\[(?P<p>.*?)(\|.*?)?]]['\"]*?\)?", s)
    if m:
        return Item(z, "General", a, target=m.groupdict()['t'], parent=m.groupdict()['p'], check_both=True)
    m = re.search(r"\[\[.*?]]['\"]*?[:,].*?\[\[(.*?)(\|.*?)?]]", s)
    if m:
        return Item(z, "General", a, target=m.group(1))

    # Simple wikilinks with no templates (also catches broken links)
    if s.count("[[") == 1 and s.count("{{") == 0:
        if s.count("]") == 0:
            x = re.search(r"\[\[(.*?)(\|(.*?))?$", s)
        else:
            x = re.search(r"\[\[(.*?)(\|(.*?))?]+", s)
        if x:
            return Item(z, "External" if x.group(1).startswith(":File") else "General", a, target=x.group(1), format_text=x.group(3))

    if "FactFile" in s:
        x = extract_fact_file(s, z, a)
        if x:
            return x

    for i, (k, ix) in REFERENCE_MAGAZINES.items():
        if i.split('\\', 1)[0].lower() in s.lower():
            m = re.search(r"\{\{" + i + r"\|([0-9]+)(\|(.*?))?(\|(.*?))?}}", s)
            mode = "Magazine"
            zx = re.sub(r"'*?(\{\{(?!FactFile)[A-z0-9]+\|[0-9]+\|.*?)(\|.*?(\{\{'s?}})?.*?)?}}'*?", "\\1}}", s)
            if m:
                target = k.replace("<x>", m.group(1))
                if 0 < ix < int(m.group(1)) and m.group(1).isnumeric():
                    target = target.replace(" (magazine)", "")
                if m.group(3) and "|parent=" in m.group(0):
                    return Item(zx, mode, a, target=target, template=i, issue=m.group(1), ref_magazine=True)
                elif m.group(3):
                    return Item(zx, mode, a, parent=target, template=i, issue=m.group(1), target=m.group(3), text=m.group(5), ref_magazine=True)
                else:
                    return Item(zx, mode, a, parent=target, template=i, issue=m.group(1), text=m.group(2), protected_format=True, ref_magazine=True)

    template = re_if(re.search(r'\{\{([^|\[}\n]+)[|}]', s), 1, '')
    if template and template[0].islower():
        template = template[0].upper() + template[1:]
    tx = template.replace("_", " ").lower()
    mode = types.get(tx, "General")
    if mode == "Interwiki" or (mode == "External" and "url=" not in s):
        return Item(z, mode, a, template=template)
    elif mode in IGNORED_MODES:
        if mode != "Skip" and page != "reference":
            print(f"Skipping {mode.lower()} template in {page}: {template}: {z}")
        return None
    elif template in IGNORE_TEMPLATES:
        print(f"Skipping ignored {mode} template: {template}: {z}")
        return None
    elif template in types["Magazine"]:
        mode = "Magazine"

    # # # Template-specific logic
    result = handle_special_template(template, s, z, mode, a, types)
    if result:
        return result

    elif mode == "Social":
        if "|url=" not in s:
            m = re.search(r"\{\{[A-z]+\|([^|\n}]+)\|\|(.*?)(\|.*?)?}}", s)
            if m:
                return Item(z, "Profile", a, template=template, url=m.group(1), text=m.group(2))
            m = re.search(r"\{\{[A-z]+\|(.*?\|)?username=([^|\n}]+)\|(.*?\|)?name=(.*?)(\|.*?)?}}", s)
            if m:
                return Item(z, "Profile", a, template=template, url=m.group(2), text=m.group(4))
            m = re.search(r"\{\{[A-z]+\|(.*?\|)?subdomain=([^|\n}]+)\|(.*?\|)?name=(.*?)(\|.*?)?}}", s)
            if m:
                return Item(z, "Profile", a, template=template, url=m.group(2), text=m.group(4))
            m = re.search(r"\{\{[A-z]+\|(.*?\|)?channel=([^|\n}]+)\|(.*?\|)?name=(.*?)(\|.*?)?}}", s)
            if m:
                return Item(z, "Profile", a, template=template, url=m.group(2), text=m.group(4))
        m = re.search(r"\|url=(.*?)(\|.*?)?}}", s)
        if m:
            return Item(z, "Social", a, template=template, url=m.group(1))
        if "|url=" not in s.replace("|url=|", "|").replace("|url=}}", "}}"):
            m = re.search(r"\{\{[A-z]+\|(.*?\|)?(name|author|blogspotname|tumblrname)=(?P<t>[^|\n}]+)\|.*?(profile|profilelink|tumblrurl|blogspoturl)=(?P<u>[^|\n}]+)(\|.*?)?}}", s)
            if not m:
                m = re.search(r"\{\{[A-z]+\|(.*?\|)?(profile|profilelink|tumblrurl|blogspoturl)=(?P<u>[^|\n}]+)\|(.*?\|)?(name|author|blogspotname|tumblrname)=(?P<t>[^|\n}]+)(\|.*?)?}}", s)
            if m:
                return Item(z, "Profile", a, template=template, url=m.groupdict()['u'], text=m.groupdict()['t'])
        m = re.search(r"\{\{(Instagram|Twitter|Bluesky)\|([^|\n}]+)\|(.*?)(\|.*?)?}}", s)
        if m:
            return Item(z, "Social", a, template=template, url=m.group(3))
    # YouTube templates
    elif mode == "YT":
        if "|url=" not in s and "|video=" not in s:
            m = re.search(r"\{\{[A-z]+\|(.*?\|)?channel=(?P<c>[^|\n}]+)\|(.*?\|)?name=(?P<n>.*?)(\|.*?)?}}", s)
            if not m:
                m = re.search(r"\{\{[A-z]+\|(.*?\|)?name=(?P<n>.*?)\|(.*?\|)?channel=(?P<c>[^|\n}]+)(\|.*?)?}}", s)
            if m:
                return Item(z, "Profile", a, template=template, url=m.group('c'), text=m.group('n'))

        m = re.search(r"{{[^|\[}\n]+\|(.*?\|)?(url|video)=(?P<video>.*?)(&.*?)?(\|.*?)?}}", s)
        if not m:
            m = re.search(r"{{[^|\[}\n]+\|(([a-z_]+)=.*?\|)?(?P<video>.*?)(&.*?)?\|(text=)?(?P<text>.*?)(\|.*?)?}}", s)
        if m:
            u = re.search(r"\|((sw|site|dub)_url|livestream|original)=(.*?)(\|.*?)?}}", s)
            alt = u.group(3) if u and u.group(1) in ["livestream", "original", "dub_url"] else None
            t = m.groupdict().get('text')
            if 'text' not in m.groupdict():
                txt = re.search(r"\|text=(.*?)(\|.*?)?}}", s)
                t = txt.group(1) if txt else ''
                if t and "series=" in s:
                    zx = re.search(r"series=(.*?)(\|.*?)?$", s)
                    if zx:
                        t = zx.group(1) + " " + t
            i = re.search(r"\|int=(.*?)(\|.*?)?}}", s)
            return Item(z, mode, a, target=i.group(1) if i else None, template=template, url=m.group('video'), text=t,
                        special_url=u.group(3) if u else None, alternate_url=alt)

    elif mode == "Cards" or mode == "Minis" or mode == "Toys" or "|card" in s:
        x = parse_card_line(s, z, template, mode, a)
        if x:
            return x
    elif mode == "Magazine":
        m = re.search(r"\{\{([^A-z0-9 _]+)\|([0-9]+)}}", s)
        if m:
            return Item(z, mode, a, target=f"{types['Magazine'][template]} {m.group(1)}", template=template)

    # InsiderCite and similar templates - link= parameter
    m = re.search(r"{{[^|\[}\n]+\|link=(.*?)\|.*?\|(.*?)(\|(.*?))?}}", s)
    if m:
        return Item(z, mode, a, target=fix_insider_departments(m.group(2), template, types), template=template, parent=m.group(1), issue=m.group(1), format_text=m.group(4))

    # Miniatures, toys or cards with set= parameter
    m = re.search(r"\{\{[^|\[}\n]+\|(.*?\|)?set=(?P<set>.*?)\|(.*?\|)?((scenario|unit|pack)=(?P<scenario>.*?)\|?)?(.*?)}}", s)
    if m:
        return Item(z, mode, a, target=m.group('set'), template=template, text=m.group('scenario'))

    # Magazine articles with issue as second parameter
    m = re.search(r"{{[^|\[}\n]+\|(issue[0-9]?=)?(?P<issue>(Special |Special Edition |Digital Sampler Edition|Interview Special|Souvenir Special|Premiere Issue)?H?S? ?[0-9.]*)(\|issue[0-9]=.*?)?\|(story=|article=)?\[*(?P<article>.*?)(#.*?)?(\|(?P<text>.*?))?]*(\|.*?)?}}", s.replace("&#61;", "="))
    if not m:
        m = re.search(r"{{[^|\[}\n]+\|(story=|article=)?\[*(?P<article>.*?)(#.*?)?(\|(?P<text>.*?))?]*\|(issue[0-9]?=)?(?P<issue>(Special Edition |Souvenir Special|Premiere Issue)?H?S? ?[0-9.]*)(\|issue[0-9]=.*?)?(\|.*?)?}}", s.replace("&#61;", "="))
    if m and template != "StoryCite" and template != "SimpleCite":
        p = determine_parent_magazine(m, template, types)
        article = fix_insider_departments(m.group('article'), template, types)
        parent = p.replace("<x>", m.group('issue')) if p and m.group('issue') else None
        if parent == article and m.group('text'):
            article = f"{parent}#{m.group('text')}"
        format_text = (m.group('text') or '').split("|reprint=1")[0]
        if "nolink=1" in format_text or "reprint=" in format_text:
            format_text = ""
        return Item(z, mode, a, target=article, template=template, issue=m.group('issue'), format_text=format_text,
                    no_issue=m.group('issue') is None, parent=parent)

    # Second parameter is formatted version of the target article
    m = re.search(r"\{\{[^|\]\n]+\|([^|\n=}\]]+)\|([^|\n=}\]]+)}}", s)
    if m:
        i = m.group(1).strip()
        if template == "Microfighters":
            return Item(z, mode, a, target=i, template=template, text=m.group(2))
        simple = re.sub(r"''", "", m.group(2))
        if i == simple or i.startswith(f"{simple} (") or i.endswith(simple):
            return Item(z, mode, a, target=i, template=template)
        if template in PREFIXES:
            return Item(z, mode, a, target=PREFIXES[template].replace("<x>", i).replace("<y>", i.split(" (")[0]), template=template)

    # Template-based use cases: collapse down to single value, or convert to identifiable target
    m = re.search(r"\{\{[^|\]\n]+\|(\[\[.*?\|)?([^|\n}\]]+)]*?}}", s)
    if m:
        i = m.group(2).strip()
        if template and template in PREFIXES:
            if " (" in i and " (" in PREFIXES[template]:
                i = i.split(" (")[0]
            return Item(z, mode, a, target=PREFIXES[template].replace("<x>", i).replace("<y>", i.split(" (")[0]), template=template)
        elif template and template in TEMPLATE_MAPPING and i in TEMPLATE_MAPPING[template]:
            return Item(z, mode, a, target=TEMPLATE_MAPPING[template][i], template=template)
        elif template and i:
            return Item(z, mode, a, target=i, template=template)

    # series, issue1 and story/adventure - only for Outlander. is there a better way?
    m = re.search(r"{{(?P<template>.*?)\|(.*?\|)?series=(?P<series>.*?)\|(.*?\|)?issue1=(?P<issue>[0-9]+)\|(.*?\|)?(adventure|story)=(?P<story>.*?)(\|.*?)?}", s)
    if not m:
        m = re.search(r"{{(?P<template>.*?)\|(.*?\|)?(adventure|story)=(?P<story>.*?)\|(.*?\|)?issue1=(?P<issue>[0-9]+)\|(.*?\|)?series=(?P<series>.*?)(\|.*?)?}", s)
    if m:
        issue2 = re_if(re.search(r"\|issue2=([0-9]+)", s), 1)
        format_text = re_if(re.search(r"\|stext=(.*?)(\|.*?)}}", s), 1)
        return Item(z, mode, a, target=m.group('story'), template=template, parent=f"{m.group('series')} {m.group('issue')}",
                    issue=m.group('issue'), issue2=issue2, format_text=format_text)

    # Extract book & adventure or story
    m = re.search(r"{{(?P<template>.*?)\|(.*?\|)?book[0-9]?=(?P<book>.*?)\|(.*?\|)?(adventure|story)=(?P<story>.*?)(\|.*?)?}", s)
    if not m:
        m = re.search(r"{{(?P<template>.*?)\|(.*?\|)?(adventure|story)=(?P<story>.*?)\|(.*?\|)?book[0-9]?=(?P<book>.*?)(\|.*?)?}", s)
    if not m and "book=" in s:
        m = re.search(r"{{(?P<template>.*?)\|(.*?\|)?(adventure|story)=(?P<story>.*?)\|(.*?)?book[0-9]?=(?P<book>.*?)(\|.*?)?}", s)
    if m:
        return Item(z, mode, a, target=m.group('story'), template=template, parent=m.group('book'))

    # Web article with int= parameter
    m = re.search(r"{{[^|\[}\n]+\|(.*?\|)?url=(?P<url>.*?)(\|.*?)?(\|text=(?P<t1>.*?))?(\|.*?)?\|int=(?P<int>.*?)(\|.*?text=(?P<t2>.*?))?(\|.*?)?}}", s)
    if m:
        text = m.group('t1') or m.group('t2')
        yt = re.search(r"\|yt_video=(.*?)(\|.*?)?}}", s) if "yt_video" in s else None
        return Item(z, mode, a, target=m.group('int'), template=template, url=m.group('url'), text=(text or "").strip(), special_url=yt.group(1) if yt else None)

    # Web articles without int= parameter
    m = re.search(r"{{[^|\[}\n]+\|(.*?\|)?(full_url|url|video)=(?P<url>.*?)\|(.*?\|)?(text|postname|thread)=(?P<text>.*?)(\|.*?)?}}", s)
    if not m:
        m = re.search(r"{{[^|\[}\n]+\|(.*?\|)?(full_url|url|video)=(?P<url>.*?)\|(blogspotname=.*?\|)?(?P<text>.*?)(\|.*?)?}}", s)
    if not m:
        m = re.search(r"{{[^|\[}\n]+\|(.*?\|)?(full_url|url|video)=(?P<url>.*?)\|(.*?\|)?(text|postname|thread)=(?P<text>.*?)(\|.*?)?}}", s)
    if m:
        text = m.group('text') or ''
        if text and "series=" in s:
            text += " " + re_if(re.search(r"series=(.*?)(\|.*?)?$", s), 1, "")
        yt = re.search(r"\|yt_video=(.*?)(\|.*?)?}}", s) if "yt_video" in s else None
        return Item(z, mode, a, template=template, url=m.group('url'), text=text.strip(), special_url=yt.group(1) if yt else None)

    # Web templates without named parameters
    if mode == "Web" or mode == "External" or mode == "Publisher" or mode == "Commercial":
        m = re.search(r"{{[^|\[}\n]+\|(date=.*?\|)?(subdomain=.*?\|)?(.*?)\|(.*?)(\|.*?)?}}", s)
        if m:
            y = re_if(re.search(r"\|int=(.*?)[|}]", s), 1)
            return Item(z, mode, a, template=template, url=m.group(3), text=m.group(4), target=y)

    m = re.search(r"['\"]*\[\[(.*?)(\|.*?)?]]['\"]* ?[-—] ?['\"]*\[\[(.*?) ?([0-9]*?)(\|.*?)?]]", s)
    if m and m.group(4):
        return Item(z, mode, a, target=m.group(1), template="", parent=m.group(3), issue=m.group(4))
    elif m:
        return Item(z, mode, a, target=m.group(3), template="", parent=m.group(1))

    # Second parameter is formatted version of the target article (retry)
    m = re.search(r"\{\{[^|\]\n]+\|([A-Z][^|\n=}\]]+)\|([^|\n=}\]]+)}}", s)
    if m:
        return Item(z, mode, a, target=m.group(1), template=template)

    if template not in ["WP", "BookCite", "DMCite", "EmailCite"] and not template.endswith("Wiki"):
        print(f"Unknown on {page}: {mode}, {template}, {z}")
    return None


def determine_parent_magazine(m: Match, template, types: dict):
    p = PREFIXES.get(template)
    if m.group('issue'):
        if template == "InQuestCite" and m.group('issue').isnumeric() and int(m.group('issue')) <= 46:
            p = "InQuest <x>"
    if not p and types["Magazine"].get(template):
        p = types["Magazine"].get(template) + " <x>"
    if not p:
        p = template.replace('Cite', '') + " <x>"
    return p


def handle_special_template(template, s, z, mode, a, types):
    if template.startswith("IDWAdventures") and "annual=" in s:
        m = re.search(r"\|annual=(.*?)\|(.*?\|)?story=\[*?(.*?)[|}]", s)
        return Item(z, mode, a, target=m.group(3), template=template, parent=f"Star Wars Adventures Annual {m.group(1)}")
    elif template == "Rebels" and "Spark of Rebellion" in s:
        return Item(z, mode, a, target="Star Wars Rebels: Spark of Rebellion", template=template)
    # elif template == "OST":
    #     m = re.search(r"\{\{OST\|(.*?)(\|.*?)?}}", s)
    #     return Item(z, mode, a, target=m.group(1), template=template)
    elif template in PROTECTED_WITH_CARD:
        m = re.search(r"\{\{([A-z]+)\|(gs=.*?\|)?(.*?)(\|.*?)?}}", s)
        return Item(z, mode, a, parent=PROTECTED_WITH_CARD[template], template=template, card=m.group(3), protected_format="|nolink" in s)
    elif template == "FilmVideo":
        m = re.search(r"\{\{FilmVideo\|(.*?)(\|.*?)?}}", s)
        return Item(z, mode, a, target=f"FilmVideo|{m.group(1)}", template=template)
    elif template == "ExclusiveTrailerCite" or template == "CelebrationTrailer":
        m = re.search(r"\{\{[A-z]+\|['\[]*(?P<m>.*?)(\|.*?)?['\]]*\|(?P<c>.*?)}}", s)
        if m:
            return Item(z, mode, a, template=template, parent=m.groupdict()['c'], issue=m.groupdict()['m'])
    # HoloNet News
    elif template == "Hnn" or template == "HoloNetNewsWeb":
        m = re.search(r"\{\{" + template + r"\|(issue=)?([0-9]+)(\|(url=)?(.*?)\|(text=)?(.*?))?}", s)
        if m:
            return Item(z, mode, a, template="HoloNetNewsWeb", parent=f"HoloNet News Vol. 531 {m.group(2)}",
                        issue=m.group(2), url=m.group(5), text=m.group(7))
    elif template == "HnnAd" or template == "HoloNetNewsAd":
        m = re.search(r"\{\{" + template + r"\|url=(.*?)(\|.*?)?}}", s)
        if m:
            i = 56 if "off.jpg" in s else 45
            return Item(z, mode, a, template="HoloNetNewsAd", parent=f"HoloNet News Vol. 531 {i}", url=m.group(1))
    elif template == "HBCite":
        m = re.search(r"\{\{HBCite\|([0-9]+)", s)
        if m:
            return Item(z, mode, a, template=template, parent="Homing Beacon (newsletter)", issue=m.group(1))
    elif template == "Holonet" or template == "HolonetOld":
        m = re.search(r"\{\{Holonet(Old)?\|(.*?\|.*?)\|(.*?)(\|.*?)?}}", s)
        if m:
            ux = "info/holonet" if template == "HolonetOld" else "holonet/"
            return Item(z, mode, a, template=template, parent="Holonet", url=ux + m.group(2).replace("|", "/"),
                        text=m.group(3))
    elif template == "EncyclopediaCite":
        m = re.search(r"\{\{EncyclopediaCite\|(.*?)( \(reference book\))?(\|.*?)?}}", s)
        if m and m.group(1) in types.get("Suffix:Encyclopedia", []):
            return Item(z, mode, a, target=f"{m.group(1)} (reference book)", template=template)
        elif m:
            return Item(z, mode, a, target=m.group(1), template=template)
    elif template == "ForceCollection":
        m = re.search(r"{{[^|\[}\n]+\|(.*?)(\|star=([0-9S]))?(\|.*?)?}}", s)
        if m and m.group(1) != "parent=1":
            return Item(z, mode, a, template=template, parent="Star Wars: Force Collection",
                        card=m.group(1), special=m.group(3))
        return Item(z, mode, a, target="Star Wars: Force Collection", template=template)
    elif template == "Blog":  # Blog template - first two parameters combined are the URL
        if "listing=" in s:
            m = re.search(r"\{\{Blog\|(listing=true\|)(.*?)(\|.*?)?}}", s)
        else:
            m = re.search(r"{{[^|\[}\n]+\|(official=true\|)?(.*?\|.*?)\|(.*?)(\|.*?)?}}", s)
        if m:
            return Item(z, mode, a, template=template, url=m.group(2).replace("|", "/"), text=m.group(2))
    elif template == "LEGOCite":
        m = re.search(r"\{\{LEGOCite\|.*?num=(.*?)\|name=(.*?)(\|.*?)?}}", s)
        if m:
            return Item(z, mode, a, template=template, text=f"{m.group(1)} {m.group(2)}", special=m.group(1), card=m.group(2))
        m = re.search(r"\{\{LEGOCite\|(theme=)?(.*?)\|(num=)?(.*?)\|(name=)?(.*?)(\|.*?)?}}", s)
        if m:
            return Item(z, mode, a, template=template, parent=m.group(2), text=f"{m.group(4)} {m.group(6)}", special=m.group(4), card=m.group(6))
        m = re.search(r"\{\{LEGOCite.*?\|name=(.*?)(\|.*?)?}}", s)
        if m:
            return Item(z, mode, a, template=template, text=f"{m.group(1)}", card=m.group(1))
    elif template == "LegoMagazineCite":
        m = re.search(r"\{\{LegoMagazineCite\|.*?story=(.*?)(\|.*?)?}}", s)
        if not m:
            m = re.search(r"\{\{LegoMagazineCite\|.*?issue=(.*?)(\|.*?)?}}", s)
        if m:
            return Item(z, mode, a, target=m.group(1), template=template)
    elif template == "HomeVideoCite":
        m = re.search(r"\{+HomeVideoCite.*?\|(set=|film=)?(.*?)(\|.*?)?\|(episode|featurette|scene)=\[*?(.*?)]*?(\|.*?)?}+", s)
        if m:
            parent = f"FilmVideo|{m.group(2)}" if m.group(1) == "film=" else m.group(2)
            if "featurette=" in s and "nolink=1" not in s:
                return Item(z, mode, a, template=template, parent=parent, target=m.group(5))
            else:
                return Item(z, mode, a, template=template, parent=parent, issue=m.group(5), protected_format=True)
    elif template == "OfficialSite":
        m = re.search(r"\|url=(.*?)(\|.*?)?}}", s)
        if m:
            return Item(z, "Official", a, template=template, url=m.group(1))
    elif template == "Databank":
        m = re.search(r"{{Databank\|(url=|entry=)?(.*?)\|(title=|text=)?(.*?)(\|.*?)?}}", s)
        if m and m.group(1):
            return Item(z, mode, a, template=template, url=m.group(2), text=m.group(4))
        elif m:
            return Item(z, mode, a, template=template, url=f"databank/{m.group(2)}", text=m.group(4))
    elif mode == "DB" or template == "SWE":
        m = re.search(r"{{[^|\[}\n]+\|(.*?)\|(.*?)\|(.*?)(\|.*?)?}}", s)
        if m:
            return Item(z, mode, a, template=template, url=m.group(1) + "/" + m.group(2), text=m.group(3))
    elif template == "SimpleToyCite":
        m = re.search(r"\{\{SimpleToyCite\|.*?parent=(?P<p>.*?)(\|.*?)?\|(item|pack|nolink)=(?P<i>.*?)(\|.*?)?}}", s)
        if not m:
            m = re.search(r"\{\{SimpleToyCite\|.*?(item|pack|nolink)=(?P<i>.*?)(\|.*?)?\|parent=(?P<p>.*?)(\|.*?)?}}", s)
        if m:
            u = re_if(re.search(r"\|(url|link|altlink)=(.*?)(\|.*?)?}}", s), 2)
            return Item(z, mode, a, template=template, parent=m.groupdict()['p'], card=m.groupdict()['i'], url=u)
    elif template == "SimpleTVCite":
        m = re.search(r"\{\{SimpleTVCite.*?\|series=(?P<series>.*?)(\|.*?)?\|episode=(?P<episode>.*?)(\|.*?)?}}", s)
        if not m:
            m = re.search(r"\{\{SimpleTVCite.*?\|episode=(?P<episode>.*?)(\|.*?)?\|series=(?P<series>.*?)(\|.*?)?}}", s)
        if m:
            tx = re.search(r"\|text=(.*?)(\|.*?)?}}", s)
            return Item(z, mode, a, target=m.group('episode'), parent=m.group('series'), template=template, format_text=tx.group(1) if tx else None)

    return None


def parse_card_line(s: str, z: str, template: str, mode: str, a: bool):
    num = None
    if template == "ToppsNow":
        m = re.search(r"\|series=(.*?)\|episode=(.*?)(\|.*?)?}}", s)
        card_set = (m.group(1) + ' ' + m.group(2)) if m else None
    elif template == "ToppsLivingSet":
        card_set = "Topps Star Wars Living Set"
        num = re_if(re.search(r"num=#?([0-9]+)", s), 1)
    else:
        card_set = re_if(re.search(r"{[^|\[}\n]+\|(set=)?(?P<set>.*?)[|}]", s), 2)

    if template in GAME_TEMPLATES and "cardname=" not in s and "mission=" not in s and "set=" not in s:
        return Item(z, mode, a, target=GAME_TEMPLATES[template], template=None)
    elif template in GAME_TEMPLATES and "cardname=" in s and "set=" not in s:
        c = re.search(r"\|cardname=(.*?)(\|.*?)?}}", s)
        return Item(z, mode, a, parent=GAME_TEMPLATES[template], template=template, card=c.group(1))

    if (card_set == "Core Set" or card_set == "Base Set") and CORE_SETS.get(template):
        card_set = CORE_SETS[template]
    elif card_set and template == "TopTrumps":
        card_set = f"Top Trumps: {card_set}"

    if card_set and "cardname=" in card_set:
        card = card_set.replace("cardname=", "")
        card_set = None
    else:
        m = re.search(r"{[^|\[}\n]+\|.*?(cardname|pack|card|mission|unit|scenario)=(?P<card>.*?)?[|}]", s)
        card = m.group(2) if m else None
        if not card and "rulebook=" in s:
            card = "Rulebook"
        if not card and "parent=2" in s:
            card = "Parent"
    u = re_if(re.search(r"(url|link)=(.*?)[|}]", s), 2)
    t = re_if(re.search(r"{[^|\[}\n]+\|.*?text=(?P<text>.*?)[|}]", s), 'text')
    ship = re_if(re.search(r"\|ship=(.*?)[|}]", s), 1)
    subset = re_if(re.search(r"subset=(.*?)(\|.*?)?}}", s), 1)
    if template == "SWIA" and "mission=" in s:
        mode = "Minis"

    if not t:
        t = re_if(re.search(r"{[^|\[}\n]+\|.*?\|(?P<text>.*?)(\|.*?)?}}", s), 'text')
        if t and re.search(r"^[a-z]+=", t):
            t = None
    if card and "|scenario=" in s:
        return Item(z, mode, a, template=template, parent=card_set, special=card, url=u, text=t)
    elif card:
        return Item(z, mode, a, template=template, parent=card_set, card=card, subset=subset,
                    url=u, text=t, special=num if num else ship)
    elif card_set:
        return Item(z, mode, a, target=card_set, template=template, parent=None, subset=subset, text=t, special=ship)
    else:
        print(s)
    return None


def swap_parameters(s: str):
    return re.sub(r"(\|book=.*?)(\|story=.*?)(\|.*?)?}}", "\\2\\1\\3}}", s)


def convert_issue_to_template(s):
    m = re.search(r"(\[\[(.*?) ([0-9]+)(\|.*?)?]]'* ?{{C\|(.*?)}})", s)
    if m:
        for template, v in REFERENCE_MAGAZINES.items():
            if m.group(2) == v[0]:
                t = f"{{{{{template}|{m.group(3)}|{m.group(5)}}}}}"
                return s.replace(m.group(1), t.replace("\\|", "|"))
    return re.sub(r"<!--.*?-->", "", s)


def decide_ff_issue(y, i):
    if y and i in ["1", "2", "3", "4", "5"]:
        return f"Part {i} ({y})"
    elif y == "2014":
        return f"Part {i}"
    else:
        return i


def extract_fact_file(z: str, s: str, a: bool):
    s = s.replace("|y=2013", "2013").replace("|y=2014", "2014")
    x = re.search(r"\{\{(FactFile(201[34])?)\|([0-9]+)\|?}}", s)
    if x:
        issue = decide_ff_issue(x.group(2), x.group(3))
        return Item(z, "Magazine", a, template=x.group(1), target=f"The Official Star Wars Fact File {issue}")

    x = re.search(r"(FactFile(201[34])?)\|(?P<i>[0-9]+)\|(German Edition - )?(?P<p>(?P<a>[0-9]* ?[A-Z]+)[ -]?(?P<n>[0-9]+) ?(-|–|—|&mdash;|&ndash;)? ?\7?(?P<m>[0-9]*)?)(?P<s>[|,])? ?(?P<t>.*?)$", s)
    if x:
        issue = decide_ff_issue(x.group(2), x.group('i'))
        page = x.group('p')
        abbr = x.group('a').upper()
        num1 = x.group('n')
        num2 = x.group('m')
        text = x.group('t') or ''
        num3, num4 = None, None
        y = re.search(r"<[A-Z]+ ([0-9]+)-([0-9]+)>", text or "")
        if y:
            num3, num4 = y.group(1), y.group(2)
            text = text.replace(y.group(0), "")
        item = Item(z, "Magazine", a, target=f"The Official Star Wars Fact File {issue}", template=x.group(1),
                    issue=issue, text=f"{abbr} {num1} {text.split('}')[0]}")
        item.ff_data = {"page": page, "abbr": abbr, "num1": num1, "num2": num2, "num3": num3, "num4": num4, "text": text, "legacy": x.group('s') == ","}
        return item

    x = re.search(r"(FactFile(201[34])?)\|([0-9]+)\|'*(.*?)'*}}", s)
    if x:
        issue = decide_ff_issue(x.group(2), x.group(3))
        item = Item(z, "Magazine", a, target=f"The Official Star Wars Fact File {issue}", template=x.group(1),
                    issue=issue, text=x.group(4))
        item.ff_data = {"page": None, "abbr": None, "num1": None, "num2": None, "num3": None, "num4": None, "text": x.group(4), "legacy": True}
        return item
    return None


def fix_insider_departments(name, template, types):
    name = name.replace("''", "") if name else None
    if template == "InsiderCite" and name in types.get("Suffix:Departments", []):
        return f"{name} (department)"
    return name


def build_magazine_target(template, issue: str, types):
    if template in types["Magazine"]:
        target = f"{types['Magazine']} {issue}"
        if issue.isnumeric():
            if template in types["Suffix"]:
                threshold, suffix = types["Suffix"][template]
                if int(issue) <= threshold:
                    return f"{target} {suffix}"
            elif template in types["Suffix2"]:
                threshold, suffix = types["Suffix2"][template]
                if int(issue) > threshold:
                    return f"{target} {suffix}"
        return target
