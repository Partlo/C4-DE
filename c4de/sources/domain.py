from typing import List, Dict, Tuple
import re
import copy


SORT_MODES = {
    "General": 0,
    "Web": 1,
    "YT": 1,
    "DB": 2,
    "Toys": 3,
    "Cards": 4,
    "Minis": 4
}


class Item:
    """
    :type date: str
    :type master_page: str
    :type template: str
    :type target: str
    :type text: str
    :type alternate_url: str
    :type alternate_urls: list[str]
    :type original_printing: Item
    """

    def __init__(self, original: str, mode: str, is_app: bool, *, invalid=False, target: str = None, text: str = None,
                 parent: str = None, template: str = None, url: str = None, issue: str = None, subset: str = None,
                 card: str = None, special=None, protected_format=False, format_text: str = None, no_issue=False,
                 ref_magazine=False, issue2=None, publisher_listing=False, date="", archivedate="",
                 check_both=False, full_url: str = None, alternate_url=None, special_url=None):
        self.master_page = None
        self.mode = "General" if (mode == "TV" or mode == "Magazine") else mode
        self.sort_mode = SORT_MODES.get(self.mode, 5)
        self.invalid = invalid
        self.original = self.strip(original)
        self.target = self.strip(target)
        if self.target:
            self.target = self.target.replace("&ndash;", '–').replace('&mdash;', '—')
        if self.target and self.target[0].islower():
            self.target = f"{self.target[0].upper()}{self.target[1:]}"
        self.text = self.strip(text)
        self.parent = self.strip(parent)
        self.issue = self.strip(issue)
        self.issue2 = self.strip(issue2)
        self.card = self.strip(card)
        self.template = self.strip(template)
        self.url = self.strip(url)
        self.full_url = self.strip(full_url)
        self.special_url = self.strip(special_url)
        self.alternate_url = self.strip(alternate_url)
        self.alternate_urls = []
        self.special = self.strip(special)
        self.subset = self.strip(subset)
        self.protected_format = protected_format
        self.ff_data = {}

        # media-type flags
        self.is_appearance = is_app
        self.ref_magazine = ref_magazine
        self.magazine = mode == "Magazine"
        self.tv = mode == "TV"
        self.is_abridged = False
        self.is_audiobook = False
        self.german_ad = False
        self.is_reprint = False
        self.external = False
        self.unlicensed = False
        self.has_content = False
        self.publisher_listing = publisher_listing
        self.collection_type = None

        if self.card:
            # noinspection PyTypeChecker
            self.text = None

        self.format_text = format_text
        self.set_format_text = None
        self.no_issue = no_issue
        self.old_version = self.original and ("oldversion" in self.original or "|old=true" in self.original)

        # Overrides, flags and continuity
        self.is_exception = False
        self.unknown = False
        self.from_extra = None
        self.canon = None
        self.non_canon = False
        self.both_continuities = False
        self.original_printing = None

        # Works
        self.columns = {}
        self.notes = ""
        self.unknown_row = False

        # Timeline and indexing
        self.index = None
        self.link_index = None
        self.canon_index = None
        self.legends_index = None
        self.timeline = None

        self.date = date
        self.override = None
        self.override_date = None
        self.original_date = None
        self.canon_override = False
        self.future = False
        self.archivedate = archivedate

        self.parenthetical = ''
        self.department = ''    # used for updates sort-key
        self.check_both = check_both
        self.self_cite = False
        self.followed_redirect = False
        self.original_target = None
        self.extra_date = None

        # Templates/text for appending after the listing
        self.ab = ''
        self.repr = ''
        self.crp = False
        self.extra = ''
        self.bold = False
        self.master_text = ''   # used for debugging ExL text mismatch

    def copy(self):
        return copy.copy(self)

    def title_format_text(self):
        return self.set_format_text or self.format_text

    def timeline_index(self, canon):
        return self.canon_index if canon else self.legends_index

    def sort_index(self, canon):
        return ((self.canon_index if canon else self.legends_index) or self.index) or 100000

    def card_sort_text(self):
        if self.card and ("-" in self.card or "#" in self.card):
            cx = self.card.replace("''", "").replace('"', '')
            for x in re.findall(r"((^[A-Z][A-Z]?[A-Z]?-)([0-9]+)): ", cx):
                cx = cx.replace(x[0], x[1] + str.zfill(x[2], 3))
            for x in re.findall(r"(#([0-9])([):]))", cx):
                cx = cx.replace(x[0], "#" + str.zfill(x[1], 3) + x[2])
            return cx
        elif self.card:
            return self.card.replace("''", "").replace('"', '')
        else:
            print(f"no card? {self.card}, {self.original}")
            return self.original.replace("''", "").replace('"', '')

    def is_true_appearance(self):
        return self.master_page and (self.master_page == "Appearances/Legends" or self.master_page == "Appearances/Canon")

    def is_appearance(self):
        return self.master_page and self.master_page.startswith("Appearances/")

    def is_internal_mode(self):
        return self.mode == "Web" or self.mode == "YT" or self.mode == "Toys" or self.mode == "Cards"

    def is_card_or_mini(self):
        return self.mode == "Cards" or self.mode == "Minis"

    def is_card_or_toy(self):
        return self.is_card_or_mini() or self.mode == "Toys"

    def is_lego_or_crossover(self):
        return self.master_page and ("LEGO" in self.master_page or "Crossover" in self.master_page)

    def is_collection(self):
        return self.master_page == "Appearances/Collections" or self.collection_type

    def is_web_source(self):
        return self.master_page and (self.master_page.startswith("Web/1") or self.master_page.startswith("Web/2"))

    def __str__(self):
        return f"Item[{self.full_id()}]"

    def __repr__(self):
        return f"Item[{self.full_id()}]"

    @staticmethod
    def strip(s: str) -> str:
        return s.strip() if s is not None else None

    def has_date(self):
        return self.date is not None and (self.date.startswith("1") or self.date.startswith("2") or self.date == "Current" or self.date.startswith("Cancel") or self.date == "OfficialSite")

    def is_future(self, x):
        return self.date and ((self.date.startswith("2") and self.date >= x) or self.date.startswith("Future"))

    def match_expected(self):
        return (not self.non_canon and not self.unlicensed and not self.from_extra and not self.is_reprint
                and self.has_date() and not self.future and "Jedi Temple Challenge" not in self.original and "{{JTC|" not in self.original)

    def full_id(self):
        x = self.unique_id()
        return x if self.canon is None else f"{self.canon}|{x}"

    def unique_id(self):
        s = ((self.card or '') + (self.special or '')) if (self.card or self.special) else None
        t = (self.format_text or self.text) if (self.target == "Database" or self.target == "Puzzle") else self.text
        t = (t or '').lower()
        x = f"i-{self.issue}" if "issue1" in self.original else self.issue
        i = f"{self.mode}|{self.template}|{self.target}|{self.url}|{self.parent}|{x}|{s}|{t}"
        return f"{i}|True" if self.old_version else i

    def can_self_cite(self):
        return self.mode == "YT" or self.template == "Web" or self.self_cite

    def mark_as_publisher(self):
        self.mode = "Publisher"
        self.publisher_listing = True

    def is_hyperspace_reprint(self):
        return self.template == "Hyperspace" and ("hyperspace/member/fiction/" in self.url or "hyperspace/member/webstrips" in self.url)


REF_MAGAZINE_ORDERING = {
    "BuildFalconCite": ["Starship Fact File", "Secrets of Spaceflight", "Guide to the Galaxy", "Build the Falcon"],
    "BuildR2Cite": ["Building the Galaxy", "Droid Directory", "Understanding Robotics", "Build R2-D2"],
    "BuildXWingCite": ["Creating a Starship Fleet", "Starfighter Aces", "Rocket Science", "Build the X-Wing"],
    "BustCollectionCite": ["Character", "Star Wars Universe", "Behind the Cameras"],
    "DarthVaderCite": ["The Dark Side", "Galactic Villains", "Planets (department)", "Starships and Equipment"],
    "FalconCite": ["Starship Fact File", "Secrets of Spaceflight", "Build the Falcon"],
    "FigurineCite": ["Heroes and Villains", "A Galaxy Far, Far Away", "Concepts", "Spaceships and Vehicles", "Droids",
                     "Species and Beings", "The Phenomenon"],
    "HelmetCollectionCite": ["Databank A-Z", "Helmets", "Weapons & Uniforms", "Highlights of the Saga"],
    "ShipsandVehiclesCite": ["History of the Ship", "Pilots and Crew Members", "Starships and Vehicles"],
    "StarshipsVehiclesCite": ["Legendary Craft", "Action Stations", "Welcome On Board", "Starship & Vehicle Directory",
                              "In Command", "Droids, Aliens & Creatures", "In A Galaxy Far, Far Away",
                              "A Revolution In Film", "Movie Magic", "Did You Know?", "Star Wars A&ndash;Z",
                              "Star Wars Planet Index"]
}


class ItemId:
    def __init__(self, current: Item, master: Item, use_original_text: bool,
                 from_other_data=False, wrong_continuity=False, by_parent=False):
        self.current = current
        self.master = master
        self.use_original_text = use_original_text or current.old_version
        if " edition" in self.current.original:
            if re.search(r"''Star Wars: (Complete Locations|The Complete Visual Dictionary|Complete Vehicles)'', [0-9]+ edition", self.current.original):
                self.use_original_text = True
        elif "Starlog" in self.current.original:
            self.use_original_text = True
        self.from_other_data = from_other_data
        self.wrong_continuity = wrong_continuity
        self.by_parent = by_parent

        self.replace_references = master.original and "]]'' ([[" not in master.original
        if master.template == "Film" and "[[" in current.original and "]]" in current.original:
            if "|" not in current.original:
                self.replace_references = True
            else:
                z = current.original.split("|", 1)[-1].replace("]]", "").replace("''", "")
                if z.replace(":", "") == master.target.replace(":", ""):
                    self.replace_references = True
        elif master.template == "SWArchive" or master.template == "SW":
            if current.url and "_picview" in current.url:
                self.replace_references = False

    def set_index(self, i):
        self.master.index = i
        self.current.index = i

    def set_canon_index(self, i):
        self.master.canon_index = i
        self.current.canon_index = i

    def set_legends_index(self, i):
        self.master.legends_index = i
        self.current.legends_index = i

    def fix_fc_date(self, canon):
        if any(x.template == "ForceCollection" or x.target == "Star Wars: Force Collection" for x in [self.master, self.current]):
            self.master.date = "2018-04-23" if canon else "2014-04-22"
            self.current.date = self.master.date

    def sort_date(self):
        if self.current.override_date:
            return self.current.override_date
        elif self.current.original_date and (self.current.unknown or not self.master.date):
            return self.current.original_date
        if not self.master.date and self.current.columns.get("Year"):
            _, vx, _ = self.current.columns["Year"]
            if vx:
                return vx.replace("[", "").replace("]", "").strip()
        return self.master.date

    def sort_text(self):
        if self.current.template == "ForceCollection":
            return self.current.original

        if self.current.ref_magazine or self.current.template in REF_MAGAZINE_ORDERING:
            z = REF_MAGAZINE_ORDERING.get(self.current.template) or []
            x = z.index(self.current.target) if self.current.target in z else 9
            return f"{self.current.index} {x} {self.current.original}"
        return (self.current.text if self.current.mode == "DB" else self.current.original).replace("''", "")\
            .replace('"', '').replace("|", " |").replace("]]", "").replace("}}", " }}").lower().split(" (novel")[0]


class AnalysisConfig:
    def __init__(self):
        pass


class FullListData:
    def __init__(self, unique: Dict[str, Item], full: Dict[str, Item], urls: Dict[str, List[Item]],
                 target: Dict[str, List[Item]], by_parent: Dict[str, List[Item]], parentheticals: set,
                 both_continuities: set, reprints: Dict[str, List[Item]], no_canon_index: List[Item] = None,
                 no_legends_index: List[Item] = None):
        self.unique = unique
        self.full = full
        self.urls = urls
        self.target = target
        self.by_parent = by_parent
        self.parentheticals = parentheticals
        self.reprints = reprints
        self.both_continuities = both_continuities
        self.no_canon_index = no_canon_index
        self.no_legends_index = no_legends_index
        self.archive_data = {}


class PageComponents:
    """
    :type collections: SectionComponents
    :type sections: dict[str, SectionLeaf]
    :type links: SectionComponents
    """
    def __init__(self, original: str, canon: bool, non_canon: bool, unlicensed: bool, real: bool, mode, media, person,
                 infobox, original_infobox, flag: list, page_name, media_cat, stub=None, has_sources_subpage=False):
        self.before = ""
        self.final = ""
        self.original = original
        self.canon = canon
        self.non_canon = non_canon
        self.unlicensed = unlicensed
        self.real = real
        self.app_mode = mode
        self.media = media
        self.person = person
        self.infobox = infobox
        self.original_infobox = original_infobox
        self.flag = flag
        self.page_name = page_name
        self.media_cat = media_cat
        self.stub = stub
        self.has_sources_subpage = has_sources_subpage

        self.ncs = SectionComponents([], [], [], '')
        self.src = SectionComponents([], [], [], '')
        self.nca = SectionComponents([], [], [], '')
        self.apps = SectionComponents([], [], [], '')
        self.links = SectionComponents([], [], [], '')

        self.top_works = SectionComponents([], [], [], '')
        self.biblio = SectionComponents([], [], [], '')
        self.disco = SectionComponents([], [], [], '')
        self.films = SectionComponents([], [], [], '')
        self.games = SectionComponents([], [], [], '')
        self.other = SectionComponents([], [], [], '')
        self.awards = ""

        self.collections = SectionComponents([], [], [], '')
        self.sections = {}
        self.nav_templates = []
        self.cover_images = []
        self.redirects_fixed = set()

    def is_iu(self):
        return not self.real and not self.media and not self.person

    def get_navs(self):
        return [*self.nav_templates, *self.apps.nav, *self.nca.nav, *self.src.nav, *self.ncs.nav, *self.links.nav]

    def sections_have_media_cat(self):
        return self.apps.has_media_cat() or self.src.has_media_cat() or self.nca.has_media_cat() or self.ncs.has_media_cat() or self.links.has_media_cat()

    def works_sections(self):
        return {"Bibliography": self.biblio, "Discography": self.disco, "Filmography": self.films, "Gameography": self.games, "Other works": self.other}


class AnalysisResults:
    def __init__(self, apps: List[ItemId], nca: List[ItemId], src: List[ItemId], ncs: List[ItemId], canon: bool, abridged: list, mismatch: List[ItemId], reprints: Dict[str, List[Item]]):
        self.apps = apps
        self.nca = nca
        self.src = src
        self.ncs = ncs
        self.canon = canon
        self.abridged = abridged
        self.mismatch = mismatch
        self.reprints = reprints


class SectionItemIds:
    def __init__(self, name, found: List[ItemId], wrong: List[ItemId], non_canon: List[ItemId], links: List[Item],
                 expanded, group_items: Dict[str, List[ItemId]], group_ids: Dict[str, str],
                 wrong_group_items: Dict[str, List[ItemId]], wrong_group_ids: Dict[str, str]):
        self.name = name
        self.found = found
        self.non_canon = non_canon
        self.group_items = group_items
        self.group_ids = group_ids
        self.wrong = wrong
        self.wrong_group_items = wrong_group_items
        self.wrong_group_ids = wrong_group_ids
        self.links = links
        self.is_appearances = name and "appearances" in name.lower()
        self.expanded = expanded
        self.mark_as_non_canon = ""
        self.keep_empty = False

    def merge(self, other):
        """:type other: SectionItemIds """
        self.found += other.found
        other.found = []
        self.wrong += other.wrong
        other.wrong = []
        self.found += other.non_canon
        other.non_canon = []
        self.links += other.links
        other.links = []

        for k, v in other.group_items.items():
            if k in self.group_items:
                self.group_items[k] += v
            else:
                self.group_items[k] = v
        other.group_items = {}
        for k, v in other.group_ids.items():
            if k not in self.group_ids:
                self.group_ids[k] = v
        other.group_ids = {}

        for k, v in other.wrong_group_items.items():
            if k in self.wrong_group_items:
                self.wrong_group_items[k] += v
            else:
                self.wrong_group_items[k] = v
        other.wrong_group_items = {}
        for k, v in other.wrong_group_ids.items():
            if k not in self.wrong_group_ids:
                self.wrong_group_ids[k] = v
        other.wrong_group_ids = {}


class SectionLeaf:
    """
    :type lines: list[str]
    :type subsections: dict[str, SectionLeaf]
    :type other: list[SectionLeaf]
    """
    def __init__(self, name, header: str, num: int, level: int, *, lines=None, duplicate=False, master_num=100):
        self.name = name
        self.header_line = header
        self.num = num
        self.master_num = master_num
        self.level = level
        self.lines = lines or []
        self.subsections = {}
        self.invalid = False
        self.remove = False
        self.duplicate = duplicate
        self.other = []

    def has_subsections(self, *terms):
        return any(s in self.subsections for s in terms)

    def is_empty_section(self):
        return len(self.lines) == 0 and not self.subsections

    def build_text(self, header=None, media_cat=None, add_subsections=True, above_header=False):
        header_line = header or self.name
        added_media_cat = False
        has_lines = any(ln.strip() for ln in self.lines)
        if "=" not in header_line:
            header_line = f"{'='*self.level}{header_line}{'='*self.level}"
        if self.invalid:
            f = "{{SectionFlag|bts}}" if 'Behind the scenes' in header_line else "{{SectionFlag}}"
            header_line = re.sub(r"(===?.*?)(===?)", f"\\1 {f}\\2", header_line)
        if any("{{mediacat" in ln.lower() for ln in self.lines):
            lines = [header_line]
            added_media_cat = True
        elif media_cat and (has_lines or self.subsections):
            lines = [media_cat, header_line] if above_header else [header_line, media_cat]
            added_media_cat = True
        else:
            lines = [header_line]

        if has_lines:
            if "cover gallery" in header_line.lower():
                lines += self.build_gallery()
            else:
                skip = True
                for ln in self.lines:
                    if skip and ln.strip():
                        skip = False
                    elif skip:
                        continue
                    lines.append(ln)
        if add_subsections:
            for sx, sv in self.subsections.items():
                has_lines = True
                txt, _ = sv.build_text()
                lines += txt
            for x in self.other:
                txt, _ = x.build_text()
                if any(ln.strip() for ln in txt):
                    has_lines = True
                    lines += txt
        if has_lines:
            lines.append("")

        return lines, added_media_cat

    def build_gallery(self):
        sections = [[]]
        for ln in self.lines:
            if ln.startswith("=="):
                sections.append([])
            sections[-1].append(ln)

        results = []
        for section in sections:
            if section:
                rx = self.build_gallery_for_section(section)
                results += rx
        return results

    @staticmethod
    def build_gallery_for_section(lines):
        before, images, filenames, after = [], [], [], []
        gallery_start, ended = False, False
        for ln in lines:
            x = re.search(r"^(([Ff]ile:)?.*?\.(png|jpe?g))(\|.*?)?$", ln)
            if "<gallery" in ln:
                before.append(ln.replace(" widths=\"150\"", ""))
                gallery_start = True
            elif x:
                fx = x.group(1).replace(" ", "_")
                if not fx.lower().startswith("file:"):
                    fx = f"File:{fx}"
                    ln = f"File:{ln}"
                if fx in filenames:
                    continue
                filenames.append(fx)
                images.append(ln)
            elif "</gallery>" in ln:
                ended = True
                after.append(ln)
            elif gallery_start:
                after.append(ln)
            else:
                before.append(ln)
        if not ended:
            after.insert(0, "</gallery>")
        return [*before, *images, *after]


class SectionComponents:
    """
    :type items: list[Item]
    """
    def __init__(self, items: list[Item], pre: list[str], suf: list[str], after: str, nav=None, columns=None):
        self.items = items
        self.preceding = pre
        self.trailing = suf
        self.after = after
        self.nav = nav or []
        self.columns = columns or []

    def has_text(self):
        return self.preceding or self.trailing or self.after

    def has_media_cat(self):
        return any(any(y and "{{mediacat" in y.lower() for y in x) for x in [self.preceding, self.trailing, self.after])


class FinishedSection:
    def __init__(self, name, rows: int, text: str, keep_empty=False):
        self.name = name
        self.rows = rows
        self.text = text
        self.keep_empty = keep_empty


class FinishedWorks:
    def __init__(self, top_level: SectionItemIds, biblio: SectionItemIds, disco: SectionItemIds, films: SectionItemIds, games: SectionItemIds, other: SectionItemIds):
        self.top_level = top_level
        self.biblio = biblio
        self.disco = disco
        self.films = films
        self.games = games
        self.other = other
        self.flag_other = False
        self.converted = False

    def num_items(self):
        return sum(len(x.found) for x in (self.biblio, self.disco, self.films, self.games, self.other))

    def sections(self) -> List[Tuple[str, SectionItemIds]]:
        section_dates = {}
        data = {"Bibliography": self.biblio, "Discography": self.disco, "Filmography": self.films,
                "Gameography": self.games, "Other works": self.other}
        for k, v in data.items():
            if not v.found:
                continue
            dates = sorted([x.sort_date() for x in v.found if x.sort_date()])
            section_dates[k] = dates[0] if dates else "Unknown"
        return [(k, data[k]) for k in sorted(section_dates.keys(), key=lambda a: section_dates[a])]


class NewComponents:
    def __init__(self, apps: FinishedSection, nca: FinishedSection, src: FinishedSection, ncs: FinishedSection,
                 links: FinishedSection, collections: FinishedSection, navs: list, works: FinishedWorks):
        self.apps = apps
        self.nca = nca
        self.src = src
        self.ncs = ncs
        self.links = links
        self.collections = collections
        self.navs = navs
        self.works = works


class UnknownItems:
    def __init__(self, apps: list, src: list, final_items: list, links: list):
        self.apps = apps
        self.src = src
        self.final_items = final_items
        self.links = links

    def found(self):
        return len(self.apps) + len(self.src) + len(self.final_items) + len(self.links)