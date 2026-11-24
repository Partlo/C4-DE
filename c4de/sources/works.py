import re
from typing import List, Dict, Tuple

from c4de.common import log as _log
from c4de.sources.cleanup import EXTRA, POSSIBLE_WORK_HEADERS
from c4de.sources.domain import Item, ItemId, SectionItemIds, FinishedWorks, SectionComponents, PageComponents
from c4de.sources.extract import extract_item, convert_issue_to_template, swap_parameters

GAMES = ["Kinect Star Wars", "Star Wars Arcade", "Star Wars Battlefront", "Star Wars Battlefront II",
         "Star Wars Battlefront: Elite Squadron", "Star Wars Battlefront: Renegade Squadron", "Star Wars Chess",
         "Star Wars Episode I: The Gungan Frontier", "Star Wars Episode III: Revenge of the Sith Activity Center",
         "Star Wars Galaxies", "Star Wars Jedi: Fallen Order", "Star Wars Jedi: Survivor", "Star Wars Math: Jabba's Game Galaxy",
         "Star Wars Outlaws", "Star Wars Screen Entertainment", "Star Wars Trilogy: Apprentice of the Force",
         "Star Wars Zero Company", "Star Wars: Anakin's Speedway", "Star Wars: Attack on the Death Star",
         "Star Wars: Battlefront", "Star Wars: Battlefront II", "Star Wars: Bounty Hunter", "Star Wars: Demolition",
         "Star Wars: DroidWorks", "Star Wars: Early Learning Activity Center", "Star Wars: Empire at War",
         "Star Wars: Empire at War: Forces of Corruption", "Star Wars: Episode I Jedi Power Battles",
         "Star Wars: Episode I Obi-Wan's Adventures", "Star Wars: Episode I Racer", "Star Wars: Episode I: Battle for Naboo",
         "Star Wars: Flight of the Falcon", "Star Wars: Force Commander", "Star Wars: Galactic Battlegrounds",
         "Star Wars: Galactic Battlegrounds: Clone Campaigns", "Star Wars: Galactic Racer",
         "Star Wars: Jar Jar's Journey Adventure Book", "Star Wars: Jedi Arena", "Star Wars: Jedi Math",
         "Star Wars: Jedi Starfighter", "Star Wars: Jedi Trials", "Star Wars: Knights of the Old Republic",
         "Star Wars: Knights of the Old Republic II: The Sith Lords", "Star Wars: Knights of the Old Republic – Remake",
         "Star Wars: Lethal Alliance", "Star Wars: Masters of Teräs Käsi", "Star Wars: Pit Droids",
         "Star Wars: Racer Revenge", "Star Wars: Rebel Assault", "Star Wars: Rebel Assault II: The Hidden Empire",
         "Star Wars: Republic Commando", "Star Wars: Return of the Jedi: Death Star Battle",
         "Star Wars: Rogue Leaders: Rogue Squadron Wii", "Star Wars: Rogue Squadron II: Rogue Leader",
         "Star Wars: Rogue Squadron III: Rebel Strike", "Star Wars: Squadrons", "Star Wars: The Arcade Game",
         "Star Wars: The Clone Wars: Jedi Alliance", "Star Wars: The Clone Wars: Lightsaber Duels",
         "Star Wars: The Clone Wars: Republic Heroes", "Star Wars: The Force Unleashed", "Star Wars: The Force Unleashed II",
         "Star Wars: The New Droid Army", "Star Wars: The Old Republic", "Star Wars: The Old Republic: Galactic Starfighter",
         "Star Wars: The Old Republic: Galactic Strongholds", "Star Wars: The Old Republic: Knights of the Eternal Throne",
         "Star Wars: The Old Republic: Knights of the Fallen Empire", "Star Wars: The Old Republic: Legacy of the Sith",
         "Star Wars: The Old Republic: Masters of the Force", "Star Wars: The Old Republic: Onslaught",
         "Star Wars: The Old Republic: Rise of the Hutt Cartel", "Star Wars: The Old Republic: Shadow of Revan",
         "Star Wars: Yoda Stories", "Star Wars: Yoda's Challenge Activity Center", "Super Star Wars",
         "Super Star Wars: Return of the Jedi", "Super Star Wars: The Empire Strikes Back",
         "Star Wars Galaxies: Jump to Lightspeed", "Star Wars Galaxies: Rage of the Wookiees",
         "Star Wars Galaxies: Starter Kit", "Star Wars Galaxies: The Complete Online Adventures",
         "Star Wars Galaxies: The Total Experience", "Star Wars Galaxies: Trials of Obi-Wan", "Star Wars: Dark Forces",
         "Star Wars: Dark Forces Remaster", "Star Wars: Jedi Knight II: Jedi Outcast",
         "Star Wars: Jedi Knight II: Jedi Outcast demo", "Star Wars: Jedi Knight III: Brink of Darkness",
         "Star Wars: Jedi Knight: Dark Forces II", "Star Wars: Jedi Knight: Jedi Academy",
         "Star Wars: Jedi Knight: Mysteries of the Sith", "Star Wars: TIE Fighter Collector's CD-ROM",
         "Star Wars: TIE Fighter: Defender of the Empire", "Star Wars: X-Wing Alliance",
         "Star Wars: X-Wing Collector's CD-ROM", "Star Wars: X-Wing Tour of Duty: B-Wing",
         "Star Wars: X-Wing Tour of Duty: Imperial Pursuit", "Star Wars: X-Wing Trilogy",
         "Star Wars: X-Wing vs. TIE Fighter", "Star Wars: X-Wing vs. TIE Fighter: Balance of Power"]


def match_person_header(header: str):
    h = header.lower().strip().replace("'", "").replace("-", " ")
    # if h == "biography":
    #     return "Biography"
    if h == "awards" or h == "awards and nominations":
        return "Awards"

    if h.replace("star wars", "").strip() in POSSIBLE_WORK_HEADERS:
        return "Works"
    elif h == "bibliography":
        return "Bibliography"
    elif h == "discography":
        return "Discography"
    elif h == "filmography":
        return "Filmography"
    elif h == "gameography" or h == "video games":
        return "Gameography"
    elif h == "other works" or h == "other work":
        return "Other works"
    elif h == "sources":
        return "Sources"
    elif h == "external links" or h == "external link":
        return "Links"
    elif h == "references" or h.startswith("notes and ref") or h.startswith("notes an ref"):
        return "References"
    return None


def prepare_columns(s):
    if "Series" in s and "Title" not in s:
        s = s.replace("Series", "Title")
    pieces = []
    for x in re.split(r"[|!]{2}", s.replace("'''", "")):
        cx = x.lower().strip()
        if cx == "year" or cx == "date" or cx.startswith("date ") or cx == "released":
            pieces.append("Year")
        elif cx == "name" or cx == "title" or cx == "production" or cx == "film" or cx == "episode":
            pieces.append("Title")
        elif cx.startswith("contribution"):
            pieces.append("Contribution(s)")
        elif cx.startswith("role"):
            pieces.append("Role(s)")
        elif cx.startswith("note"):
            pieces.append("Notes")
        else:
            pieces.append(x.strip())
    return pieces


def bracket_or_brace_count(s):
    return s.count("[") + s.count("{") - s.count("]") - s.count("}")


def handle_table(lines, columns: list, types, data: List[Item], name="Target"):
    replacements = {}
    sx = f"{lines}"
    while "||||" in sx:
        sx = sx.replace("||||", "|| ||")
    sx = re.sub(r" ?align=\"?(center|left|right)\"?", "", sx)
    for i, x in enumerate(re.findall(r"(-? ?(data-sort|class|style)[a-z-]*=([-0-9]+|\".*?\"))", sx)):
        replacements[f"[tab{i}]"] = x[0]
    for x in re.findall("(<ref( name=[^\n/>]+?)?(>.*?</ref>|/>))", sx):
        replacements[f"[ref{len(replacements)}]"] = x[0]
    for k, v in sorted(replacements.items(), key=lambda a: -1 * len(a[1])):
        sx = sx.replace(v, k)
    sx = re.sub(r"(\[(tab|ref)[0-9]+]) ?\|(?!\|)", "\\1 ", sx)
    sx = re.sub(r"\n\|(?![ -])", "\n<SPLIT>", sx)
    sx = re.sub(r"\|?\|((row|col)span=\"?[0-9]+\"? ?)(( ?\[(tab|ref)[0-9]+])*) *?\|?(?!\|)", "||\\3 \\1 ", sx)
    sx = re.sub(r"(ROWSTART=)?((row|col)span=\"?[0-9]+\"? ?)(( ?\[(tab|ref)[0-9]+])*) *?\|?(?!\|)", "\\1\\4 \\2 ", sx)
    sx = re.sub(r"(\|\||ROWSTART=) ?((\[tab[0-9]+] ?)+?)\|(?!\|)", "\\1\\2", sx)
    sx = re.sub(r"(?<!\|)\|\|\|(?!\|)", "||", re.sub(r"  +", " ", sx))
    sx = sx.replace("||", "<SPLIT>")

    results = []
    needs_matrix = False
    for line in sx.splitlines():
        if line.strip().startswith("|}") or line.strip().startswith("|-"):
            continue
        needs_matrix = needs_matrix or "rowspan=" in line or "colspan=" in line

        pieces = re.split(r"(\||<SPLIT>)", line.replace("ROWSTART=|", "").replace("ROWSTART=", "").replace("||", "<SPLIT>"))
        corrected, current = [], ""
        for p in pieces:
            if p == "<SPLIT>":
                continue
            current = f"{current}{p}"
            if current and current.replace("<newline>", "").strip() != "|" and bracket_or_brace_count(current) <= 0:
                corrected.append(current)
                current = ""

        if bracket_or_brace_count(current) > 0 and current not in corrected:
            corrected.append(current)
        results.append((line, corrected))

    if needs_matrix:
        results = build_matrix(results)

    for original, row in results:
        handle_table_row(original, row, replacements, columns, types, data, name)
    return data


def get_span(v, a):
    if f"{a}=" in v:
        x = re.search(a + r"=\"?([0-9]+)\"? ?", v)
        return int(x.group(1))
    return 1


def build_matrix(parsed: list):
    matrix = {}
    for row_i, (original, row) in enumerate(parsed):
        for col_i, cell in enumerate(row):
            col_span = get_span(cell, "colspan")
            row_span = get_span(cell, "rowspan")
            cell = re.sub(" ?(rowspan|colspan)=\"?[0-9]+\"?", "", cell)
            while row_i in matrix and col_i in matrix[row_i]:
                col_i += 1
            for i in range(row_i, row_i + row_span):
                if i >= len(parsed):
                    print(f"Unexpected state: row {i} requested on {len(parsed)}-row table: {cell}")
                    continue
                if i not in matrix:
                    matrix[i] = {}
                for j in range(col_i, col_i + col_span):
                    matrix[i][j] = cell
            print(matrix[row_i], original)

    results = []
    for row_i, row_data in sorted(matrix.items()):
        new_row = [row_data[k] for k in sorted(row_data.keys())]
        original = parsed[row_i][0] if (row_i - 1) < len(parsed) else ""
        results.append((original, new_row))
    return results


def split_issue_range(s):
    x = re.search(r"\[\[(Star Wars: )?(?P<s>.*?)(\|.*?)?]]'* (-|&.dash;)? ?\[\[\2 (?P<i>[0-9]+)\|\5]] ?(-|&.dash;) ?\[\[\2 (?P<e>[0-9]+)\|\7]]", s)
    if not x:
        x = re.search(r"\[\[(?P<s>.*?) (?P<i>[0-9]+)(\|.*?)?]] ?(-|&.dash;) ?\[\[\\1 (?P<e>[0-9]+)(\|.*?)?]]", s)
    if x:
        return [f"[[{x.group('s')} {i}]]" for i in range(int(x.group('i')), int(x.group('e')) + 1)]
    return [s]


def handle_table_row(original, corrected, replacements, columns: list, types, data: List[Item], name="Target"):
    values = {}
    for i, v in enumerate(corrected):
        css = ""
        for x in re.findall(r"(\[tab[0-9]+])", v):
            v = v.replace(x, "")
            css += replacements[x]
        for k, r in sorted(replacements.items(), key=lambda a: -1 * len(a[1])):
            v = v.replace(k, r)
        while v.endswith("<newline>"):
            v = v[:-9]
        if v.replace(" ", "").replace("<newline>", "").strip().replace("||", "|") == "|":
            v = ""
        if v.startswith("|"):
            v = v[1:]
        if i < len(columns):
            values[columns[i]] = (i, v, css)
        else:
            values[f"col{i}"] = (i, v, css)

    t = []
    x2 = re.search("<!-- Override: (.*?) -->", original)
    override = x2.group(1) if x2 else ''
    notes = ""
    for c in sorted(values, key=lambda a: a != "Title"):
        i, v, css = values[c]
        x1 = re.search(r'( ?(<ref.*?>)?(<small>)? ?' + EXTRA + '.*?$)', v)
        extra = x1.group(1) if x1 else ''
        if extra:
            v = v.replace(extra, '').strip()

        vx = re.sub(r"'*\[\[(.*?)(\|.*?)?]]'* ?(-|&.dash;) ?\"\[\[(.*?)(\|.*?)?]]\"?", "{{StoryCite|book=\\1|story=\\4}}", v)
        y = re.search(r"('*\[\[.*?]]'*)( \(?with \(?(.*?)\))", vx)
        if y:
            notes = "with " + y.group(3)
            vx = vx.replace(y.group(2), "")
        refs = []
        if "<ref" in vx:
            refs = [x[0] for x in re.findall("(<ref( name=[^\n/>]+?)?(>.*?</ref>|/>))", vx)]
            for r in refs:
                vx = vx.replace(r, "")
        for z in split_issue_range(vx):
            tx = extract_item(convert_issue_to_template(z), False, name, types)
            if tx and not tx.invalid:
                tx.extra += "".join(refs)
                t.append(tx)
        if t:
            break
    if not t:
        original = re.sub(r"((\[tab[0-9]+]) ?)+", "\\1| ", original)
        tx = Item(original, "General", False, invalid=True)
        tx.unknown_row = True
        tx.date = (values["Year"][1] if "Year" in values else "").replace("[", "").replace("]", "").strip()
        t.append(tx)

    for tx in t:
        tx.override_date = override
        tx.columns = values
        tx.notes = notes
        data.append(tx)
    return t


BIBLIO = ["audiobook)", "Topps", "Card Trader"]


def handle_combined_works(results: FinishedWorks):
    if not results or not results.top_level.found:
        return results

    biblio, disco, films, games, other = [], [], [], [], []
    for o in results.top_level.found:
        if o.master.tv or o.master.template == "Film" or o.master.target in ["Rogue One: A Star Wars Story", "Solo: A Star Wars Story", "Star Wars: The Mandalorian and Grogu", "Ewoks: The Battle for Endor", "Star Wars: The Clone Wars (film)"]:
            films.append(o)
        elif o.master.master_page == "Soundtracks":
            disco.append(o)
        elif o.master.magazine or o.master.ab or o.master.collection_type == "anthology":
            biblio.append(o)
        elif o.master.target and "audiobook)" in o.master.target:
            biblio.append(o)
        elif o.master.template in ["StoryCite", "CWACite", "Tales", "Template:IDWAdventures-2017", "Template:IDWAdventures-2020"]:
            biblio.append(o)
        elif o.master.target and "video game" in o.master.target or o.master.target in GAMES:
            games.append(o)
        elif (not o.master.template and (o.master.master_page == "Appearances/Canon" or o.master.master_page == "Appearances/Legends")
              and re.search(r"^\[\[(.*?) ((\([0-9]+\) )?[0-9]+)\|''\1'' \2]]$", o.master.original)):
            biblio.append(o)
        else:
            other.append(o)

    for x in biblio:
        results.top_level.found.remove(x)
        results.biblio.found.append(x)
    for x in disco:
        results.top_level.found.remove(x)
        results.disco.found.append(x)
    for x in films:
        results.top_level.found.remove(x)
        results.films.found.append(x)
    for x in games:
        results.top_level.found.remove(x)
        results.games.found.append(x)
    for x in other:
        results.top_level.found.remove(x)
        results.other.found.append(x)

    results.flag_other = bool(other)
    results.converted = True
    return results


def build_date(o: ItemId, years):
    if o.current.override_date:
        full_date = o.current.override_date
    elif o.current.original_date and (o.current.unknown or not o.master.has_date()):
        full_date = o.current.original_date
    elif o.current.unknown_row or o.current.unknown:
        full_date = "Unknown"
        if o.current.date:
            full_date = o.current.date
        elif len(o.current.columns.get("Year", ())) == 3:
            _, v, _ = o.current.columns["Year"]
            full_date = v or "Unknown"
    else:
        full_date = o.master.date or "Unknown"
    full_date = full_date.replace("[", "").replace("]", "")
    d = re.sub(r"^([12][0-9]{3})-.*?$", "\\1", full_date)
    if full_date.startswith("19") or d.startswith("20"):
        if d not in years:
            years.append(d)
            d = f"[[{d}]]"
        dxs = full_date.replace('-', '').replace("X", "9")
        if dxs.isnumeric():
            d = f"data-sort-value={dxs} | {d}"
    return f" {d}" if "|" not in d and not d.startswith(" ") else d


def build_item_text(o: ItemId, notes, final_without_extra, log):
    zt = o.current.original if o.use_original_text else o.master.original
    if o.master.is_card_or_toy():
        set_name = o.master.parent if o.master.parent else o.master.target
        if set_name:
            if o.current.template == "SWCT" or o.master.template in ["SWGTCG", "YJCCG", "CCG", "JKTCG", "TCG"]:
                zt = o.master.original if o.master.original else o.current.original
                if "|parent=1" not in zt:
                    zt = zt.replace("}}", "|parent=1}}")
            elif o.master.set_format_text and o.master.set_format_text != o.master.target:
                zt = f"[[{set_name}|{o.master.set_format_text}]]"
            elif " (" in set_name:
                a, _, _ = set_name.partition(" (")
                zt = f"[[{set_name}|''{a}'']]"
            else:
                zt = f"''[[{set_name}]]''"

    if not zt.strip():
        return None
    if o.master.ref_magazine:
        zt = re.sub(r"(\{\{(?!FactFile)[A-z0-9]+\|[0-9]+\|.*?)(\|.*?(\{\{'s?}})?.*?)?}}", "\\1}}", zt)
    if o.current.subset:
        zt = re.sub(r"({{[^|}]*?\|(set=)?[^|}]*?\|)(stext=.*?\|)?", f"\\1subset={o.current.subset}|", zt)
    while zt.count("|subset=") > 1:
        zt = re.sub(r"(\|subset=.*?)\1", "\\1", zt)
    if o.current.extra:
        zt = f"{zt} {o.current.extra}".strip()

    zn = swap_parameters(zt).replace("–", "&ndash;").replace("—", "&mdash;").replace("  ", " ")
    zn = re.sub(r" \{\{(Ab|Reprint|Crp|Un)(\|.*?)?}}", "", zn)
    zn = re.sub(r"\|(audiobook|reprint)=.*?(\|.*?)?}}", "\\2}}", zn)
    zn = re.sub(r"(\|int=.*?)}}", "\\1|simple=1}}", zn)
    if f"{zn}{notes}" in final_without_extra:
        if log:
            print(f"Skipping duplicate {zn}")
        return None

    final_without_extra.append(zn)
    return zn


def build_works_section(pieces: list, results: PageComponents, works: FinishedWorks, log, full_text, media_cat):
    total = works.num_items() if works else 0
    if not results.person:
        return media_cat
    elif not works or not total:
        pieces.append("{{MissingWorks}}")
        add_awards_if_necessary(pieces, results)
        return media_cat
    elif log:
        _log(f"Creating Works section with {works.num_items()} total items")

    section = results.top_works
    new_pieces = ["==Works=="]
    new_pieces += section.preceding
    added_media_cat = any("{{mediacat" in i.lower() for i in pieces)
    if not added_media_cat and media_cat and section.items:
        new_pieces.append(media_cat)
        added_media_cat = True

    if works.flag_other:
        new_pieces.append("{{WorksNeedsReview}}")
    years = []
    for sx, items in works.sections():
        px = results.works_sections().get(sx)
        table = build_works_table(sx, items, full_text, years, log, bool(results.infobox))
        if table:
            new_pieces.append(f"==={sx}===")
            if px:
                new_pieces += px.preceding
            new_pieces.append(table)
            if px:
                new_pieces += px.after
                new_pieces.append("")
                new_pieces.append(px.after)

    if section.trailing:
        new_pieces.append("")
        new_pieces += section.trailing
    new_pieces.append("")
    new_pieces.append(section.after)

    combined = "\n".join(new_pieces)
    if "{{incomplete" in combined.lower():
        combined = re.sub(r"\{\{[Ii]ncomplete[ _]?List.*?}}", "{{IncompleteWorks}}", combined)
    pieces.append(combined)

    add_awards_if_necessary(pieces, results)
    return None if added_media_cat else media_cat


def add_awards_if_necessary(pieces, results: PageComponents):
    if results.awards:
        pieces.append("")
        pieces.append("==Awards and nominations==")
        pieces.append(results.awards)
        pieces.append("")


EXPECTED_ORDER = ["Year", "Title", "Format", "Role(s)", "Contribution(s)"]


def check_for_contribution(extra):
    if extra:
        if "{{C|" in extra:
            x = re.search(r"\{\{C\|(.*?)}}", extra)
            if x:
                return x.group(1)
    return None


def build_flags(o: ItemId):
    if o.current.is_exception or o.current.override:
        return ""
    elif o.master.from_extra and not o.master.future:
        if "Weekly" in o.master.target and re.search("(Wars|Back|Jedi) Weekly [0-9]+", o.master.target):
            return ""
        elif o.master.template in ("YJA", "All-Stars") and " / " in o.master.original:
            return ""
        elif o.master.is_audiobook or o.master.german_ad:
            return ""
        elif o.master.collection_type == "anthology":
            return ""
        else:
            return "{{SeriesListing|r=1}} "
    elif o.current.unknown or o.master.unknown:
        if not (o.current.template == "Databank" and o.current.url and "gallery" in o.current.url):
            return "{{UnknownListing|r=1}} "
    return ""


def capitalize(s):
    return (s[0].upper() + s[1:]) if s else ""


def build_works_table(name, section: SectionItemIds, full_text, years, log: bool, has_infobox: bool):
    if section is None or not section.found:
        return None

    found = sorted(section.found, key=lambda a: (a.sort_date(), a.master.sort_mode, not a.master.is_appearance, 10000 if a.current.override_date else (a.master.index or 100000), a.sort_text()))
    # for a in found:
    #     print(a.sort_date(), a.master.sort_mode, not a.master.is_appearance, 10000 if a.current.override_date else (a.master.index or 100000), a.sort_text(), a.current.original, a.master.original)

    final_without_extra = []
    rows = []
    columns = ["Year", "Title"]
    row_data = []
    targets = []
    has_notes = False
    for o in found:
        row_pieces = {}
        for k, (i, v, css) in o.current.columns.items():
            if k not in columns:
                columns.append(k)
            vx = f"{css} " + v.replace("<newline>", "\n").strip()
            if vx.count("\n") >= 1:
                vx += "\n"
            row_pieces[k] = vx

        if (len(columns) == 2 and "Contribution(s)" not in columns) or len(columns) > len(row_pieces):
            cvx = check_for_contribution(o.current.extra)
            if cvx and re.match(r"^\[*[12][0-9]{3}]*$", cvx):
                o.current.extra = ""
            elif cvx:
                if "Contribution(s)" not in columns:
                    columns.append("Contribution(s)")
                row_pieces["Contribution(s)"] = cvx
                o.current.extra = ""

        if o.current.notes:
            has_notes = True
            row_pieces["Notes"] = row_pieces.get("Notes", "") + " " + o.current.notes
        notes = row_pieces.get("Notes", o.current.notes)

        dx = build_date(o, years)
        if dx and o.current.override_date:
            dx += f"<!-- Override: {o.current.override_date} -->"
        if "<ref" in row_pieces.get("Year", ()):
            ref = re.search("(<ref name.*?(/>|</ref>))", row_pieces["Year"])
            if ref:
                dx += ref.group(1)
        row_pieces["Year"] = dx

        if o.current.unknown_row or o.current.unknown:
            if "Title" not in row_pieces:
                row_pieces["Title"] = o.current.original
            if "{{UnknownListing" not in row_pieces["Title"]:
                row_pieces["Title"] = "{{UnknownListing|r=1}} " + row_pieces["Title"]
            row_data.append(row_pieces)
            targets.append(None)
        else:
            new_text = build_item_text(o, notes, final_without_extra, log)
            if not new_text:
                continue
            flag = build_flags(o)
            row_pieces["Title"] = f"{flag}{new_text}"
            row_data.append(row_pieces)
            targets.append(o.master.target)
    if not has_infobox and len(columns) == 2:
        x = re.search("(was credited|worked) (with|as) (an? )?\"?(?P<r>.*?)\"? (on|for)", full_text.split("==")[0])
        if not x:
            x = re.search("(voiced|portrayed|played) (an? )?\"?(?P<r>.*?)\"? (on|for)", full_text.split("==")[0])
        if x:
            rx = x.group('r')
            for i in range(0, len(row_data)):
                row_data[i]["Contribution(s)"] = capitalize(rx)
            columns.append("Contribution(s)")
    # if not has_infobox and len(columns) > 2 and row_data[0].get("Contribution(s)"):
    #     if not any("<ref" in v for k, v in row_data[0].items()):
    #         for i in range(0, len(row_data)):
    #             if not any("uncredited" in r.lower() for k, r in row_data[i].items()):
    #                 rx = (targets[i] or f"Work-{i + 1}").split(" (")[0]
    #                 if "Contribution(s)" not in row_data[i]:
    #                     row_data[i]["Contribution(s)"] = ""
    #                 row_data[i]["Contribution(s)"] += f"<ref name=\"{rx}\">{row_data[i]['Title']}</ref>"

    if has_notes and "Notes" not in columns:
        columns.append("Notes")

    sorted_cols = sorted(columns, key=lambda a: EXPECTED_ORDER.index(a) if a in EXPECTED_ORDER else (20 + columns.index(a)))
    if "Series" in sorted_cols and "Title" in sorted_cols:
        sorted_cols.remove("Series")

    for px in row_data:
        if px.get("Unknown"):
            row = px["Unknown"]
        else:
            row_values = [capitalize(px.get(k, "")) if k == "Contribution(s)" else px.get(k, "") for k in sorted_cols]
            row = " || ".join(row_values)
            has_values = [r for r in row_values if r.strip()]
            if "<ref" in row and has_values and "<ref" not in has_values[-1]:
                row = re.sub(r"^(.*)(<ref.*?(/>|</ref>))(.*?)( ?(\|\| *?)+)?$", "\\1\\4\\2\\5", row)
        row = row.rstrip().replace("  ", " ")
        row = row.replace("\n ||", "\n||")
        row = row.replace("|| *", "||\n*").replace(" <ref", "<ref")
        row = re.sub(r"(YouTube|ThisWeek|StarWarsShow|HighRepublicShow)\| -", "\\1|-", row)
        rows.append("|-\n|" + row)

    new_text = [
        "{| {{WorksTable}}",
        "! " + " !! ".join(sorted_cols),
        *rows,
        "|}",
        ""
    ]
    _log(f"Creating {name} table with {len(rows)} rows")
    return "\n".join(new_text)


def build_normal_table(name, found: List[Item]):
    if not found:
        return ""

    rows = []
    columns = []
    row_data = []
    for o in found:
        row_pieces = {}
        for k, (i, v, css) in o.columns.items():
            if k not in columns:
                columns.append(k)
            row_pieces[k] = f"{css} {v}".strip()
        row_data.append(row_pieces)

    for px in row_data:
        row = " || ".join([px.get(k, "") for k in columns])
        rows.append("|-\n|" + row.rstrip())

    new_text = [
        "{| {{Prettytable}}",
        "! " + " !! ".join(columns),
        *rows,
        "|}",
        ""
    ]
    _log(f"Creating {name} table with {len(rows)} rows")
    return "\n".join(new_text)
