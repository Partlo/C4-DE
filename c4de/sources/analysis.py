import re
from collections import defaultdict
from datetime import datetime, timedelta

from c4de.sources.works import handle_combined_works
from pywikibot import Page
from typing import List, Tuple, Union, Dict, Optional

from c4de.common import is_redirect, log_time
from c4de.dates import convert_date_str
from c4de.sources.determine import determine_id_for_item
from c4de.sources.domain import Item, ItemId, FullListData, PageComponents, AnalysisResults, SectionItemIds, \
    FinishedSection, NewComponents, UnknownItems, FinishedWorks
from c4de.sources.engine import AUDIOBOOK_MAPPING, LIST_AT_START, LIST_AT_END
from c4de.sources.expansion import handle_expansion
from c4de.sources.external import is_external_link, prepare_basic_url, prepare_official_link, is_official_link, \
    COMMERCIAL_TO_BE_REMOVED, determine_link_order, is_official_product_page
from c4de.sources.extract import swap_parameters
from c4de.sources.parsing import BY_INDEX, BY_DATE, UNCHANGED, build_initial_components, build_page_sections
from c4de.sources.reference import build_card_text


GROUP_IN_APPEARANCES = {
    "DatapadCite": "[[Star Wars: Datapad|''Star Wars'': Datapad]]",
    "GEAttr": "[[Star Wars: Galaxy's Edge|''Star Wars'': Galaxy's Edge]]",
    "GalaxysEdge": "[[Star Wars: Galaxy's Edge|''Star Wars'': Galaxy's Edge]]",
    "GSAttr": "[[Star Wars: Galactic Starcruiser|''Star Wars'': Galactic Starcruiser]]",
    "GalacticStarcruiser": "[[Star Wars: Galactic Starcruiser|''Star Wars'': Galactic Starcruiser]]",
}
VALID_COLLECTIONS = ["MagazineArticle", "ComicStory", "ShortStory", "Adventure"]

FC = "ForceCollection"


def match_audiobook_name(a, b):
    return b == f"{a.split('(')[0].strip()} (audiobook)" or b == f"{a.split('(')[0].strip()} (unabridged audiobook)"


def remove_audiobook_from_1st(param, match, name):
    if param.strip() in ["in book", f"''{name}'' audiobook", f"in book and ''{name}'' audiobook"]:
        return "" if match else None
    elif "audiobook" not in param:
        return None
    elif re.search(r"^'*\[\[[^\n}|\]\[]+ \((unabridged )?audiobook\)(\|[^\n}|\]\[]+)?]]'*$", param):
        return ""

    y = re.search(r"^(.*?)(,|and)? ?'*\[\[[A-z0-9: -]+ \((unabridged )?audiobook\).*?]]'*(,| and)? ?(.*?)$", param)
    if not y:
        if param.count("[[") == 0 and re.search(r"(?<! abridged) audiobook$", param):
            return "" if match else "in book"
        elif not match and "in book" not in param:
            return f"in book, {param}" if " and " in param else f"in book and {param}"
        return None
    y1, y2 = (y.group(2) or '').replace('in book', '').strip(), (y.group(4) or '').replace('in book', '').strip()
    if y2 and y2.strip() == "and":
        y2 = ""
    if y1 and y2:
        if " and" in y2 and match:
            t = f"{y1}, {y2}"
        elif " and" in y2:
            t = f"in book, {y1}, {y2}"
        elif match:
            t = f"{y1} and {y2}"
        else:
            t = f"in book, {y1} and {y2}"
    elif y1 and y1 == "in book" and match:
        t = ""
    elif y1:
        t = f"{y1}" if match else f"in book and {y1}"
    elif y2 and y2 == "in book" and match:
        t = ""
    elif y2:
        t = f"{y2}" if match else f"in book and {y2}"
    elif match:
        t = ""
    else:
        t = "in book"

    z = re.sub(r" and *$", "", re.sub(r"(in book )+", "in book ", re.sub(r"( and)+", "\\1", t)))
    return "" if (z == "and" or (z == "in book" and match)) else z


def handle_ab_first(a: ItemId, audiobook_date):
    if re.search(r"\{\{1stID\|[^\[{|]+\|.*?}}", a.current.extra):
        z = re.search(r"\{\{1stID\|[^\[{|]+(\|(simult=)?(.*?))}}", a.current.extra)
        t = remove_audiobook_from_1st(z.group(3), audiobook_date == a.master.date, a.master.target)
        if t:
            a.current.extra = a.current.extra.replace(z.group(3), t).replace("simult=", "")
        elif t is not None:
            a.current.extra = a.current.extra.replace(z.group(1), "").replace("simult=", "")
    elif re.search(r"\{\{1stID\|[^\[{|]+}}", a.current.extra) and audiobook_date != a.master.date:
        a.current.extra = re.sub(r"(\{\{1stID\|[^\[{|]+)}}", "\\1|in book}}", a.current.extra)

    if any(f"{{{{1st{x}|" in a.current.extra for x in ("", "m", "p", "c", "cm", "r", "mr")):
        z = re.search(r"\{\{1stc?[mp]*\|(.*?)}}", a.current.extra)
        t = remove_audiobook_from_1st(z.group(1), audiobook_date == a.master.date, a.master.target)
        if t:
            a.current.extra = a.current.extra.replace(z.group(1), t)
        elif t is not None:
            a.current.extra = a.current.extra.replace("|" + z.group(1), "")
    elif "{{1st" in a.current.extra and audiobook_date != a.master.date:
        a.current.extra = re.sub(r"(\{\{1stc?[mp]*?)}}", "\\1|in book}}", a.current.extra)

    if a.current.extra and a.current.target and a.current.target.split(' (')[0] in a.current.extra:
        z = a.current.target.split(' (')[0]
        for k in ["abridged audiobook", "novelization", "film novelization"]:
            a.current.extra = a.current.extra.replace(f"|''{z}'' {k}", f"|{k}")


def find_matching_audiobook(a: ItemId, existing: list, appearances: FullListData, abridged: list):
    if not a.master.target:
        return []
    elif f"{a.master.target} (novelization)" in existing or f"{a.master.target} (novel)" in existing:
        return []
    elif any(a.master.target.endswith(f"({z})") for z in ["audio", "short story", "comic"]):
        return []

    z = None
    if a.master.target in appearances.parentheticals:
        z = a.master.target
    elif a.master.target.endswith(")") and not a.master.target.endswith("webcomic)"):
        z = a.master.target.rsplit("(", 1)[0].strip()
    elif a.master.parent in AUDIOBOOK_MAPPING:
        z = a.master.parent

    if not z:
        return []

    results = []
    if z in AUDIOBOOK_MAPPING:
        to_check = [AUDIOBOOK_MAPPING[z]]
    else:
        to_check = [f"{z} (audiobook)", f"{z} (unabridged audiobook)", f"{z} (abridged audiobook)", f"{z} (script)",
                    f" (audio drama)", f" (German audio drama)"]

    for y in to_check:
        if y in appearances.target and y not in abridged:
            if f"{z} (novel)" in appearances.target and f"{z} (novel)" not in existing:
                continue
            elif f"{z} (novelization)" in appearances.target and f"{z} (novelization)" not in existing:
                continue
            elif y.startswith("The Clone Wars Episode"):
                continue
            results.append(appearances.target[y][0])
    return results


def find_matching_parent_audiobook(a: ItemId, existing: list, appearances: FullListData):
    if not a.master.parent or len(appearances.target.get(a.master.target) or []) < 2:
        return []

    z = None
    if a.master.parent in appearances.parentheticals:
        z = a.master.parent
    elif a.master.parent.endswith(")"):
        z = a.master.parent.rsplit("(", 1)[0].strip()
    elif a.master.parent in AUDIOBOOK_MAPPING:
        z = a.master.parent

    if not z:
        return []

    results = []
    audiobook_name = AUDIOBOOK_MAPPING.get(z, f"{z} (audiobook)")
    if z and a.master.target in appearances.target:
        for t in appearances.target[a.master.target]:
            if t.parent == audiobook_name and f"{a.master.target}|{audiobook_name}" not in existing:
                results.append(t)

    return results


def augment_appearances(new_apps: SectionItemIds, appearances: FullListData, collapse_audiobooks: bool, index=False):
    app_targets = [a.master.target for a in new_apps.found if a.master.target]
    app_targets += [f"{a.master.target}|{a.master.parent}" for a in new_apps.found if
                    a.master.target and a.master.parent]
    abridged = []
    new_indexes = []
    for i, a in enumerate(new_apps.found):
        if "abridged" in a.current.extra:
            a.current.extra = re.sub(r"(\{\{Ab\|.*?(abridged audiobook)\|)audiobook}}", "\\1abridged audiobook}}",
                                     a.current.extra)
        if "{{po}}" in (a.current.extra or '').lower():
            handle_ab_first(a, a.master.date)
            continue
        elif a.current.target and "audiobook)" in a.current.target:
            continue
        audiobooks = find_matching_audiobook(a, app_targets, appearances, abridged)
        audiobooks += find_matching_parent_audiobook(a, app_targets, appearances)
        for b in audiobooks:
            if b.is_abridged:
                if b.target not in app_targets:
                    abridged.append(b.target)
            elif "(audio drama)" in b.target or (not collapse_audiobooks and (b.parent if b.parent else b.target) not in app_targets):
                if not index:
                    print(f"Adding missing audiobook: {b.target} at {i}, {a.current.index}, {a.current.canon_index}, {a.current.legends_index}")
                z = ItemId(b, b, False, False, False)
                extra = a.current.extra or ''
                if "1stm" in extra:
                    extra = re.sub(r"\{\{1stm.*?}}", "{{Mo}}", extra)
                z.current.extra = re.sub(r" ?\{\{1st[A-z]*\|.*?}}", "", extra)
                if a.master.index is not None:
                    z.set_index(a.master.index + 0.1)
                    z.current.index = a.master.index + 0.1

                if a.master.canon_index is not None:
                    z.set_canon_index(a.master.canon_index + 0.1)
                elif a.master.legends_index is not None:
                    z.set_legends_index(a.master.legends_index + 0.1)
                new_indexes.append((z, i))
            elif match_audiobook_name(a.master.target, b.target):
                handle_ab_first(a, b.date)
            elif a.master.ab and f"{{{{Ab|{b.target}" in a.master.ab:
                handle_ab_first(a, b.date)
            elif a.master.template == "StoryCite" and "|audiobook=1" in a.master.original:
                handle_ab_first(a, b.date)
            elif "(script)" not in b.target:
                print(f"Unmatched audiobook {b.target} not found in {a.master.original}")
    o = 1
    for z, i in new_indexes:
        new_apps.found.insert(i + o, z)
        o += 1

    return abridged


def handle_non_canon_items(results: PageComponents, new_apps: SectionItemIds, new_nca: SectionItemIds,
                           new_src: SectionItemIds, new_ncs: SectionItemIds, log=False):
    if results.non_canon:
        merge_nc_for_non_canon_page(new_apps, new_nca, new_src, new_ncs)

    # move non-canon items to the appropriate lists, and swap to non-canon only if no canon entries
    swap_non_canon(new_apps, new_nca)
    swap_non_canon(new_nca, new_apps)
    swap_non_canon(new_src, new_ncs)
    swap_non_canon(new_ncs, new_src)

    if new_apps.wrong or new_apps.wrong_group_items or new_nca.wrong or new_nca.wrong_group_items:
        handle_wrong("Appearances", "Sources", new_apps, new_nca, new_src, new_ncs, log)
        if not new_apps.found:
            results.src.preceding += results.apps.preceding
            results.src.trailing += results.apps.trailing
            results.src.after += results.apps.after

    if new_src.wrong or new_src.wrong_group_items or new_ncs.wrong or new_ncs.wrong_group_items:
        handle_wrong("Sources", "Appearances", new_src, new_ncs, new_apps, new_nca, log)
        if not new_src.found:
            results.apps.preceding += results.src.preceding
            results.apps.trailing += results.src.trailing
            results.apps.after += results.src.after

    if results.non_canon:
        merge_nc_for_non_canon_page(new_apps, new_nca, new_src, new_ncs)


def swap_non_canon(target: SectionItemIds, other_canon: SectionItemIds):
    if target.non_canon:
        other_canon.found += target.non_canon
        target.non_canon = []


def merge_nc_for_non_canon_page(new_apps: SectionItemIds, new_nca: SectionItemIds,
                                new_src: SectionItemIds, new_ncs: SectionItemIds):
    new_apps.merge(new_nca)
    new_apps.found += new_apps.non_canon
    new_apps.non_canon = []
    new_src.merge(new_ncs)
    new_src.found += new_src.non_canon
    new_src.non_canon = []


def handle_wrong(from_name, to_name, target: SectionItemIds, nc_target: SectionItemIds, other: SectionItemIds, nc_other: SectionItemIds, log):
    if log:
        print(f"Moving {len(target.wrong) + len(nc_target.wrong)} entries from {from_name} to {to_name}")
    for x in target.wrong:
        if from_name == "Appearances":
            x.current.extra = re.sub(r"\{\{1st([|}])", "{{1stm\\1", x.current.extra)
        (nc_other if x.master.non_canon else other).found.append(x)
    for k, v in target.wrong_group_items.items():
        if k not in other.group_items:
            other.group_items[k] = []
        other.group_items[k] += v
    for k, v in target.wrong_group_ids.items():
        if k not in other.group_ids:
            other.group_ids[k] = v
    for x in nc_target.wrong:
        if from_name == "Appearances":
            x.current.extra = re.sub(r"\{\{1st([|}])", "{{1stm\\1", x.current.extra)
        (nc_other if x.master.non_canon else other).found.append(x)


def analyze_section_results(target: Page, results: PageComponents, appearances: FullListData,
                            sources: FullListData, remap: dict, use_index: bool, include_date: bool,
                            collapse_audiobooks: bool, log, index=False) \
        -> Tuple[NewComponents, UnknownItems, AnalysisResults]:
    both_continuities = appearances.both_continuities.union(sources.both_continuities)
    # dates = []
    unknown_apps, unknown_src = [], []
    now = datetime.now()
    new_src = build_item_ids_for_section(
        target, results, "Sources", results.src.items, sources, appearances, remap,
        unknown_src, results.infobox, collapse_audiobooks, False, log)
    new_ncs = build_item_ids_for_section(
        target, results, "Non-canon sources", results.ncs.items, sources, appearances, remap,
        unknown_src, results.infobox, collapse_audiobooks, False, log)
    new_apps = build_item_ids_for_section(
        target, results, "Appearances", results.apps.items, appearances, sources, remap,
        unknown_apps, results.infobox, collapse_audiobooks, False, log)
    new_nca = build_item_ids_for_section(
        target, results, "Non-canon appearances", results.nca.items, appearances, sources, remap,
        unknown_apps, results.infobox, collapse_audiobooks, False, log)
    new_col = build_item_ids_for_section(
        target, results, "Collections", results.collections.items, sources, appearances, remap,
        unknown_src, results.infobox, collapse_audiobooks, False, log)
    works = build_item_ids_for_works(target, results, appearances, sources, remap, log)
    log_time("item IDs", now)

    handle_combined_works(works)
    if results.person and not (results.original and "{{MissingWorks}}" in results.original):
        if works and works.num_items() > 0 and not new_src.found and not results.links.items:
            for sx in [works.top_level, works.biblio, works.disco, works.films, works.games, works.other]:
                for o in sx.found:
                    if not any("uncredited" in v.lower() for k, (_, v, _) in o.current.columns.items()):
                        nx = ItemId(o.current.copy(), o.master, o.use_original_text)
                        nx.current.extra = ""
                        new_src.found.append(nx)

    handle_non_canon_items(results, new_apps, new_nca, new_src, new_ncs, log)

    results.links.items = [*new_apps.links, *new_nca.links, *new_src.links, *new_ncs.links, *results.links.items]
    finished_links, unknown_links, wrong = build_new_external_links(
        target, results, results.links.items, sources, appearances, remap, results.canon, log)
    if wrong:
        if log:
            print(f"Moving {len(wrong)} misclassified sources from External Links to Sources")
        new_src.found += wrong

    if new_nca.found and not (new_apps.found or new_apps.group_ids or new_apps.group_items):
        new_apps.keep_empty = True
    if new_ncs.found and not (new_src.found or new_src.group_ids or new_src.group_items):
        new_src.keep_empty = True

    now = datetime.now()
    abridged = augment_appearances(new_apps, appearances, collapse_audiobooks, index=index)
    log_time("prep", now)

    mismatch = []
    unknown_final = []
    now = datetime.now()
    targets = [t.current.target for t in [
        *new_apps.found, *new_src.found, *(new_nca.found if new_nca else []), *(new_ncs.found if new_ncs else [])
    ] if t.current.target and not t.master.is_reprint]
    finished_apps, final_apps = build_new_section(
        "==Appearances==", new_apps, results, results.app_mode, include_date, log,
        use_index, mismatch, both_continuities, unknown_final, targets, collapse_audiobooks)
    finished_nca, final_nca = build_new_section(
        "===Non-canon appearances===", new_nca, results, BY_DATE, True, log,
        use_index, mismatch, both_continuities, unknown_final, targets, collapse_audiobooks)
    finished_src, final_sources = build_new_section(
        "==Sources==", new_src, results, BY_DATE, True, log,
        use_index, mismatch, both_continuities, unknown_final, targets, collapse_audiobooks)
    finished_ncs, final_ncs = build_new_section(
        "===Non-canon sources===", new_ncs, results, BY_DATE, True, log,
        use_index, mismatch, both_continuities, unknown_final, targets, collapse_audiobooks)
    finished_col, final_col = build_new_section(
        "===Collected in===", new_col, results, BY_DATE, True, log,
        use_index, mismatch, both_continuities, unknown_final, targets, collapse_audiobooks)

    reprints = prepare_reprints(appearances, sources, [*final_apps, *final_ncs, *final_ncs, *final_sources])
    analysis = AnalysisResults(final_apps, final_nca, final_sources, final_ncs, results.canon, abridged, mismatch, reprints)
    components = NewComponents(finished_apps, finished_nca, finished_src, finished_ncs, finished_links, finished_col, results.get_navs(), works)
    unknown = UnknownItems(unknown_apps, unknown_src, unknown_final, unknown_links)
    log_time("build", now)
    return components, unknown, analysis


def build_item_ids_for_works(target: Page, results: PageComponents, appearances: FullListData,
                             sources: FullListData, remap: dict, log):
    if not results.person:
        return None

    top_level = build_item_ids_for_section(
        target, results, "Works", results.top_works.items, sources, appearances, remap,
        [], results.infobox, False, True, log)
    biblio = build_item_ids_for_section(
        target, results, "Bibliography", results.biblio.items, sources, appearances, remap,
        [], results.infobox, False, True, log)
    disco = build_item_ids_for_section(
        target, results, "Discography", results.disco.items, sources, appearances, remap,
        [], results.infobox, False, True, log)
    films = build_item_ids_for_section(
        target, results, "Filmography", results.films.items, sources, appearances, remap,
        [], results.infobox, False, True, log)
    games = build_item_ids_for_section(
        target, results, "Gameography", results.games.items, sources, appearances, remap,
        [], results.infobox, False, True, log)
    other = build_item_ids_for_section(
        target, results, "Other works", results.other.items, sources, appearances, remap,
        [], results.infobox, False, True, log)

    return FinishedWorks(top_level, biblio, disco, films, games, other)


def prepare_reprints(appearances: FullListData, sources: FullListData, items: List[ItemId]):
    reprints = {}
    for i in items:
        if i.master.target:
            if i.master.target in appearances.reprints:
                reprints[i.master.target] = appearances.reprints[i.master.target]
            elif i.master.target in sources.reprints:
                reprints[i.master.target] = sources.reprints[i.master.target]
            elif i.master.issue:
                z = f"{i.master.target.replace(' (department)', '')}|{i.master.issue}"
                if z in sources.reprints:
                    reprints[z] = sources.reprints[z]

    return reprints


def _cards() -> Dict[str, List[ItemId]]:
    return defaultdict(list)


def handle_group_item(d: ItemId, o: Item, is_sources):
    if d and d.current.template in GROUP_IN_APPEARANCES:
        return not is_sources, d.master.target or d.master.parent
    elif d and d.current.template and d.current.template.startswith("FactFile") and d.master.target:
        return is_sources, d.master.target
    elif d and d.current.ref_magazine and d.master.parent and not o.override_date:
        return is_sources, d.master.parent
    elif d and d.current.template == "HomeVideoCite" and d.master.parent:
        return is_sources, d.master.parent
    return None, None


def handle_item_result(d: ItemId, o: Item, name, is_appearances, is_sources, is_nc_section, infobox, page: Page,
                       results: PageComponents, data: FullListData, other: FullListData, unknown, collapse_audiobooks):
    if o.template == "SW" and o.url and o.url.startswith("films/") and not results.real:
        return ""
    elif o.mode != "Toys" and (is_official_product_page(o, results.real) or is_external_link(d, o, unknown, results.person)):
        if d:
            o.master_text = d.master.original
        return "links"
    elif results.media and o.is_hyperspace_reprint():
        return "links"
    elif not d:
        if o.template == "WebCite" or o.template == "WP" or "{{WP" in o.original:
            return "links"
        else:
            return "unknown"

    if name == "Collections":
        if not (d.master.collection_type or d.master.master_page == "Appearances/Collections") or d.current.unknown:
            px = data.by_parent.get(d.master.target, []) + other.by_parent.get(d.master.target, [])
            if infobox == "MagazineDepartment" and not px:
                pass
            elif infobox not in VALID_COLLECTIONS and not any(page.title() == i.target for i in px) and not page.title().startswith(d.master.target):
                print(infobox, d.current.unknown, d.master.master_page, d.master.target, d.current.original)
                d.current.unknown = True
                unknown.append(o)
        return "found"
    elif name == "Appearances" and d.master.master_page == "Appearances/Collections" and d.master.has_content:
        return "wrong"
    elif results.person and d.master.is_audiobook:
        return "found"
    elif d.master.master_page == "Web/Repost":
        return "links" if results.media else ""
    elif d.master.master_page in ["Web/Target", "Web/Publisher"] or d.master.external:
        return "links"

    if not results.real:
        if d.master.is_audiobook and not d.master.is_abridged and not d.master.german_ad and collapse_audiobooks:
            return ""  # ignore audiobooks

        elif d.master.unlicensed:
            if d.master.is_appearance == is_appearances:
                return "found" if is_nc_section == d.master.non_canon else "non_canon"
            return "wrong"

        elif d.from_other_data and "databank" not in (o.extra or '').lower() and (d.master.is_reprint or not d.master.from_extra):
            return "wrong"

        elif d.master.non_canon != is_nc_section and not o.canon_override:
            if "cameo" in d.current.extra or "{{C|" in d.current.extra or d.current.template == "TFU" or \
                    d.master.target == "Star Wars: The Force Unleashed II" or \
                    d.master.target == "Star Tours: The Adventures Continue" or page.title().endswith("/LEGO"):
                pass
            else:
                # move listings out of NCA/NCS and tag them with the Nc/Ncm templates
                if d.master.template not in ["JTC", "Tales", "TFU"] and not is_sources:
                    if "{{Nc" not in d.current.extra:
                        if "{{Mo}}" in d.current.extra:
                            d.current.extra = d.current.extra.replace("{{Mo}}", "{{Ncm}}")
                        elif "{{1stm" in d.current.extra:
                            d.current.extra += " {{Ncm}}"
                        else:
                            d.current.extra += " {{Nc}}"
                return "non_canon"

    if d.by_parent:
        unknown.append(f"Parent: {o.original}")
    elif d.current.unknown:
        unknown.append(o)
    return "found"


def build_item_ids_for_section(page: Page, results: PageComponents, name, original: List[Item], data: FullListData,
                               other: FullListData, remap: dict, unknown: List[Union[str, Item]],
                               infobox: str, collapse_audiobooks=True, works=False, log=True) -> SectionItemIds:

    found, wrong, links, non_canon = [], [], [], []
    group_items, wrong_group_items = _cards(), _cards()
    extra = {}
    page_links = []
    any_expanded = []
    unexpanded = 0
    other_extra = 0
    is_sources = name and "appearance" not in name.lower()
    is_appearances = name and "appearance" in name.lower()
    is_nc_section = (name and name.startswith("Non-canon")) or results.non_canon
    already = set(o.target for o in original if o.target)
    for i, o in enumerate(original):
        o.index = i
        if o.template == "OfficialSite":
            links.append(o)
            continue

        d = determine_id_for_item(o, page, data.unique, data.urls, data.target, other.unique, other.urls, other.target, remap, results.canon, log)
        if not d and o.parent:
            p = Page(page.site, o.parent)
            if "[[w:c:" in o.original.lower() or "[[:w:c:" in o.original.lower():
                continue
            if is_redirect(p, o.parent):
                if log:
                    print(f"Followed redirect {o.parent} to {p.getRedirectTarget().title()}")
                o.parent = p.getRedirectTarget().title().split('#', 1)[0]
                d = determine_id_for_item(o, page, data.unique, data.urls, data.target, other.unique, other.urls, other.target, remap, results.canon, log)

        if d and name == "Appearances" and o.template == "SWIA":
            d.from_other_data = True
        elif d and name == "Appearances" and d.master.has_content:
            wrong.append(d)
            continue

        expanded, should_skip, unexpanded, other_extra = handle_expansion(d, o, page, page_links, data, other, already, unexpanded, other_extra)
        if expanded:
            any_expanded += expanded
        if should_skip:
            continue

        if d:
            d.fix_fc_date(results.canon)
        if d and (o.is_card_or_mini() or o.template == FC):
            if is_sources or (is_appearances and "scenario" in o.original):
                handle_card_item(d, o, group_items, found, extra)
            else:
                handle_card_item(d, o, wrong_group_items, wrong, extra)
            continue

        if not works:
            correct, key = handle_group_item(d, o, is_sources)
            if correct is not None:
                if correct:
                    group_items[key].append(d)
                else:
                    wrong_group_items[key].append(d)
                continue

        decision = handle_item_result(d, o, name, is_appearances, is_sources, is_nc_section, infobox, page, results,
                                      data, other, unknown, collapse_audiobooks)
        if decision == "found":
            found.append(d)
        elif decision == "wrong":
            if log:
                print(f"({name}) Listed in wrong section: {o.original} -> {d.master.is_appearance} {d.master.full_id()}")
            wrong.append(d)
        elif decision == "non_canon":
            non_canon.append(d)
        elif decision == "links":
            links.append(o)
        elif decision == "unknown":
            if log:
                print(f"Cannot find {o.unique_id()}: {o.original}")
            save = True
            if o.is_appearance and o.target:
                p = Page(page.site, o.target)
                if not o.target.lower().startswith("w:c:") and p.exists() and not p.isRedirectPage():
                    cats = [c.title() for c in p.categories()]
                    if "Category:Media that should be listed in Appearances" not in cats:
                        if log:
                            print(f"Removing non-Appearance entry on {page.title()}: {o.original}")
                        save = False

            unknown.append(o)
            o.unknown = True
            if save and not results.real and not is_nc_section and "star wars: visions" in o.original.lower():
                non_canon.append(ItemId(o, o, False))
            elif save:
                found.append(ItemId(o, o, False))
            elif results.real:
                found.append(ItemId(o, o, False))

    group_ids, wrong_group_ids = {}, {}
    if not name.startswith("File:"):
        handle_groups(group_items, data, other, found, group_ids, extra, unknown, results.canon)
        handle_groups(wrong_group_items, data, other, wrong, wrong_group_ids, extra, unknown, results.canon)

    found += list(extra.values())
    if any_expanded:
        targets = set(x.current.target for x in found if x.current.target)
        for x in any_expanded:
            if x.current.target not in targets:
                found.append(x)
    return SectionItemIds(name, found, wrong, non_canon, links, len(any_expanded) > 0 or other_extra, group_items, group_ids, wrong_group_items, wrong_group_ids)


def handle_groups(groups: Dict[str, List[ItemId]], data: FullListData, other: FullListData, found: List[ItemId],
                  group_ids: dict, extra: dict, unknown, canon: bool):
    unknown_sets = {}
    already_found = {}
    for x in found:
        if x.master.target not in already_found and (x.master.template or x.current.ref_magazine):
            already_found[x.master.target] = x

    for s, c in groups.items():
        if not c:
            continue
        if s in already_found:
            group_ids[already_found[s].current.unique_id()] = s
            if already_found[s].current.target in extra:
                extra.pop(already_found[s].current.target)
            continue

        t = data.target.get(s)
        if not t and other.target:
            t = other.target.get(s)
        if not t and c[0].master.parenthetical:
            t = data.target.get(s.replace(f"({c[0].master.parenthetical})", "").strip())
            if not t and other.target:
                t = other.target.get(s.replace(f"({c[0].master.parenthetical})", "").strip())
        if not t and c[0].current.template == "SWCT" and " - " in s:
            t = data.target.get(s.split(" - ", 1)[-1])
            if not t and other.target:
                t = other.target.get(s.split(" - ", 1)[-1])
        if not t and c[0].current.template == "Topps":
            if s not in unknown_sets:
                unknown_sets[s] = Item(f"{{{{Topps|set={s}|parent=1}}}}", "Cards", False, template="Topps", target=s, date=c[0].current.date)
                unknown_sets[s].unknown = True
            t = [unknown_sets[s]]

        if t:
            if len(t) > 1 and c[0].master.template != "SWCT":   # preventing collision between SWCT sets and others
                t = [x for x in t if x.template != "SWCT"]
            t[0].index = c[0].current.index
            if c[0].current.subset:
                t[0].subset = c[0].current.subset
            d = ItemId(t[0], t[0], False)
            d.fix_fc_date(canon)
            found.append(d)
            group_ids[t[0].unique_id()] = s
            if t[0].target in extra:
                extra.pop(t[0].target)
        else:
            print(f"ERROR: Cannot find item for parent/target set: [{s}]: {c[0].current.full_id()}")
            for i in c:
                i.current.unknown = True
            found += c

        for i in c:
            if i.current.unknown:
                unknown.append(i.current)


def handle_card_item(d: ItemId, o: Item, cards: Dict[str, List[ItemId]], found: List[ItemId], extra: Dict[str, ItemId]):
    if d.current.card and d.current.card == d.master.card and d.master.has_date() and not d.master.is_card_or_mini():
        found.append(d)
        return

    parent_set = d.master.parent if d.master.parent else d.master.target
    if d.current.template == "Topps" and not d.master.has_date() and parent_set.startswith("20"):
        d.master.date = f"{parent_set[:4]}-XX-XX"
    if o.template == "SWCT" and (not parent_set or parent_set == "Star Wars: Card Trader"):
        parent_set = d.master.card or parent_set
    if parent_set == "Topps Star Wars Living Set" or o.template == "ToppsLivingSet":
        d.current.unknown = True
        n = None
        if o.special and o.special.isnumeric():
            n = int(o.special)
        elif o.card and o.card.strip().startswith('#'):
            num = re.sub(r"^#([0-9]+):? .*?$", "\\1", o.card.strip())
            if num.isnumeric():
                n = int(num)
        if n:
            date = datetime(2019, 6, 4) + timedelta(days=(n - (n % 2)) / 2 * 7)
            d.current.override_date = date.strftime("%Y-%m-%d")
            d.current.unknown = False
        found.append(d)
        return
    if parent_set not in cards:
        cards[parent_set] = []

    if parent_set and "|stext=" in d.master.original and "|stext=" not in d.current.original:
        x = re.search(r"(\|stext=.*?)[|}]", d.master.original)
        if x:
            d.current.original = d.current.original.replace(f"|set={parent_set}", f"|set={parent_set}{x.group(1)}")
            d.current.original = re.sub(r"\|stext=('*(.*?)'*)\|(stext|sformatt?e?d?)?'*\3'*\|", "|stext=\\2|", d.current.original)
    elif parent_set and "|stext=" not in d.master.original:
        d.current.original = re.sub(r"\|s(formatt?e?d?|text)=('*(.*?)'*)\|", "|", d.current.original)

    if o.card:
        cards[parent_set].append(d)
    # elif o.special and d.from_other_data:
    #     if log:
    #         print(f"Card: ({name}) Listed in wrong section: {o.original}")
    #     wrong.append(d)
    elif o.special:
        found.append(d)
    elif o.subset:
        found.append(d)
    elif "|parent=" in o.original:
        found.append(d)
    else:
        print(f"No cards found for {parent_set}: {o.original}")
        # if "appearance" in name.lower():
        #     wrong.append(d)
        # else:
        extra[d.master.target] = d


# ***
#
# Sorting and Rebuilding Sections
#
# ***

def flat(x):
    return x.replace('&ndash;', '-').replace('&mdash;', '-').replace('–', "-").replace("—", '-')


def is_target_external_link(d: ItemId, page: Page):
    if d.master.mode == "Web" and "news/" not in d.master.url:
        if d.master.template == "DarkHorse" and d.master.url.lower().startswith("blog/"):
            return False
        return "|int=" not in d.master.original and f"|text={flat(page.title()).split(' (')[0]}" in flat(d.master.original).replace('"', "").replace("''", "")
    elif d.master.master_page == "Web/Unknown" and d.master.publisher_listing:
        return True
    return False


PUBLISHER_OR_TARGET = "Publisher/Target"
HAS_PUBLISHER = "Publisher"
WRONG = "Wrong"


def determine_if_wrong(page: Page, o: Item, d: ItemId, real: bool, media: bool):
    if d and d.master.external:
        return None

    if media:
        if d:
            if d.master.master_page in ["Web/Target", "Web/Publisher", "Web/Repost"]:
                return PUBLISHER_OR_TARGET
            elif d.master.target and (d.master.target == page.title() or d.master.master_page in ["Appearances/Legends", "Appearances/Canon"]):
                return PUBLISHER_OR_TARGET
            elif is_target_external_link(d, page):
                return None
        elif o.template in ["Lucasfilm", "ILM", "ILMxLAB"]:
            return PUBLISHER_OR_TARGET
        if o.is_hyperspace_reprint() or o.target == page.title():
            return PUBLISHER_OR_TARGET

    if d:
        if d.master.is_internal_mode() or d.master.is_web_source():
            return WRONG
        elif d.master.mode == "General" and "Web" not in d.master.master_page:
            return WRONG

    if o.template == "ToppsDigital" or (o.template == "ToppsWeb" and o.url.startswith("blog")):
        return WRONG
    elif is_official_product_page(o, real) or o.mode == "Publisher":
        return HAS_PUBLISHER
    elif o.mode == "Web" and o.url and not o.external:
        o.unknown = True
        return WRONG
    return False


def remove_web_parameters(z):
    for x in ["author", "date", "quote"]:
        if f"|{x}=" in z:
            z = re.sub(r"\|" + x + r"=.*?(\|[a-z -]+=.*?)?}}", "\\1}}", z)
    return z


def build_new_external_links(page: Page, results: PageComponents, original: List[Item], data: FullListData,
                             other: FullListData, remap: dict, canon: bool, log: bool) \
        -> Tuple[FinishedSection, list, List[ItemId]]:
    found = []
    commercial = []
    done = []
    unknown = []
    wrong = []
    has_publisher = False
    for i, o in enumerate(original):
        if "|date=" in o.original and not o.date:
            dx = re.search("\|date=(.*?)(\|.*?)?}}", o.original)
            o.date = dx.group(1) if dx else o.date
        if o.mode == "Basic":
            t, zx = prepare_basic_url(o, results.real)
            unknown.append(zx.replace("*", ""))
            found.append((t, o, zx if zx.startswith("*") else f"*{zx}"))
            continue
        elif results.real and is_official_link(o):
            o.mode, o.original = prepare_official_link(o)
            if o.template == "WebCite":
                o.original = o.original.replace("WebCite", "OfficialSite")

        o.link_index = i
        d = determine_id_for_item(o, page, data.unique, data.urls, data.target, other.unique, other.urls, other.target, remap, canon, log)
        if not d and o.parent:
            p = Page(page.site, o.parent)
            if "[[w:c:" in o.original.lower():
                continue
            if is_redirect(p, o.parent):
                if log:
                    print(f"Followed redirect {o.parent} to {p.getRedirectTarget().title()}")
                o.parent = p.getRedirectTarget().title().split('#', 1)[0]
                d = determine_id_for_item(o, page, data.unique, data.urls, data.target, other.unique, other.urls, other.target, remap, canon, log)
        o.index = d.master.index if d else o.index

        if not d and "|date=" in o.original:
            x = re.search(r"\|date=([0-9]+-[0-9]+-[0-9]+)", o.original)
            if x:
                o.date = x.group(1)
                o.original_date = x.group(1)
                o.original = o.original.replace(x.group(0), "")
        elif d and not o.date:
            o.date = d.master.date
        elif not d and o.original_date:
            o.date = o.original_date
        elif not d and o.template not in ["Amazon", "PenguinRandomHouse", "Flickr", "IMDb", "Simon&Schuster"]:
            x = re.search(r"(20[0-9][0-9])[/-]?([0-9][0-9]?)([/-]?([0-9][0-9]?))?", re.sub(r"\|archivedate=[0-9]+(?=(\||}}))", "", o.original))
            if x:
                o.date = x.group(1) + "-" + str.zfill(x.group(2), 2) + "-" + str.zfill(x.group(4) or "XX", 2)

        is_external_link(d, o, [], results.person)
        wrong_or_publisher = determine_if_wrong(page, o, d, results.real, results.media)
        if wrong_or_publisher == WRONG:
            wrong.append(d if d else ItemId(o, o, True, False))
            continue
        elif wrong_or_publisher:
            o.publisher_listing = True
            has_publisher = wrong_or_publisher == HAS_PUBLISHER

        if d:
            # if o.template not in ["WP"] and o.mode not in ["Interwiki", "Social", "Profile"]:
            #     unknown.append(f"Tracked-{o.mode}: {o.original}")
            zn = d.current.original if d.use_original_text else d.master.original
            zn = re.sub(r"<!--( ?Unknown ?|[ 0-9/X-]+)-->", "", f"*{zn}")
            if d.current.bold:
                zn = f"'''{zn}'''"
            if d.master.date and d.master.date.startswith("Cancel") and "{{c|cancel" not in zn.lower():
                zn += " {{C|canceled}}"
            if zn.startswith("**"):
                zn = zn[1:]
            zn = swap_parameters(zn).replace("–", "&ndash;").replace("—", "&mdash;")
            zn = remove_web_parameters(zn)
            z = f"{zn} {d.current.extra}"
            if d.master.mode == "Minis" and d.master.card:
                z = re.sub(r"\|link=.*?(\|.*?)?}}", "\\1}}", re.sub(r" ?\{\{[Cc]\|[Rr]eissued.*?}}", "", z))
            if "|int=" in z and d.master.target == page.title():
                z = re.sub(r"\|int=.*?(\|.*?)?}}", "\\1}}", z)
            z = z if z.startswith("*") else f"*{z}"
            if z not in done:
                found.append((o.mode, d.master, z))
                done.append(z)
        else:
            if o.mode != "Interwiki":
                print("External Link:", o.mode, o.template, o.original)
            if o.template not in ["WP"] and o.mode not in ["Interwiki", "Social", "Profile"]:
                unknown.append(f"{o.mode}: {o.original}")
            zn = re.sub(r"\{\{[Ss]eriesListing.*?}} ?", "", o.original).replace("–", "&ndash;").replace("—", "&mdash;")
            zn = remove_web_parameters(zn)
            u = "{{UnknownListing|ex=1}} " if "{{PAGENAME}}" in zn else ""
            dx = o.override_date if o.override_date else o.date
            d = f"<!-- {dx} -->" if dx else ""
            z = f"*{d}{u}{zn} {o.extra}".strip()
            if z not in done:
                if o.template in COMMERCIAL_TO_BE_REMOVED:
                    commercial.append(z)
                found.append((o.mode, o, z))
                done.append(z)

    if commercial and should_remove_commercial(page, results, data, other, has_publisher):
        found = [(a, b, c) for a, b, c in found if c not in commercial]

    finished = sorted(found, key=lambda a: determine_link_order(a[0], a[1], prep_external_link_for_sorting(a[2]), results.media))
    for a in finished:
        print(determine_link_order(a[0], a[1], prep_external_link_for_sorting(a[2]), results.media), results.person, a[1].template, a[1].url, a[1].original)

    return FinishedSection("==External links==", len(finished), "\n".join(f[2].strip() for f in finished)), unknown, wrong


def prep_external_link_for_sorting(x):
    if x:
        return x.replace("}}", "").replace("|", " |").replace("OfficialYou", "You").lower().replace("www.", "").replace("https:", "http:")
    return x


def should_remove_commercial(page: Page, results: PageComponents, data: FullListData, other: FullListData, has_publisher):
    if results.media and has_publisher:
        x = data.target.get(page.title(), other.target.get(page.title()))
        return x and not x[0].future
    return False


def prepare_date_string(s):
    _, parsed = convert_date_str(s, set(), False)
    if parsed:
        if "-XX-XX" in s:
            return f"{parsed.year}"
        elif "-XX" in s:
            return parsed.strftime("%B %Y")
        return parsed.strftime("%B %d, %Y").replace(" 0", " ")
    return None


def build_new_section(name, section: SectionItemIds, results: PageComponents, mode: str, include_date: bool,
                      log: bool, use_index: bool, mismatch: list, both_continuities: set,
                      unknown_final: list, targets: list, collapse_audiobooks: bool) \
        -> Tuple[FinishedSection, List[ItemId]]:
    if section is None:
        return FinishedSection(name, 0, ""), []

    new_found, group, missing, source_names = compile_found(section, mode, results.canon)
    found = handle_sorting(mode, new_found, missing, results.canon, use_index=use_index, log=log)

    new_text = []
    final_without_extra = []
    final_items = []
    rows = 0
    sl = "|r=1" if results.real else ""
    for o in found:
        if mode == BY_DATE and o.current.index is None and o.master.index is None:
            if not (o.current.target and "(audio drama)" not in o.current.target):
                print(f"No index? {o.current.original}, {o.master.original}")
        elif mode == BY_DATE and not o.master.has_date() and not o.current.override_date:
            print(f"No date: {o.current.mode} {o.current.original}, {o.master.original} : {o.current.target} -> {o.current.full_id() in section.group_ids}, {o.current.full_id()}")
            o.unknown = True
            unknown_final.append(o)
        elif "Collect" in section.name:
            if o.master.target == "Classic Star Wars Box Set":
                continue
            # TODO: handle multi-issue reprints
            flag = build_flags(o, sl, section.name, person=results.person)
            d = build_date_text(o, include_date).replace("E -->", " -->").replace("M -->", " -->").replace("S -->", " -->")
            zt = o.current.original if o.use_original_text else o.master.original
            if o.master.issue2:
                p2 = o.master.parent.replace(f" {o.master.issue}", f" {o.master.issue2}")
                zt = f"&mdash;[[{p2}|{o.master.issue2}]]"
            if f"{d}{zt}" in final_without_extra:
                continue
            final_without_extra.append(f"{d}{zt}")
            zn = f"{d}{flag}{zt} {o.current.extra}".replace("  ", " ").strip()
            zn = zn.replace("{{C|unlicensed}}", "").strip()
            zn = re.sub(r" ?\((Jan|Feb|Mar|Apr|May|June|July|Aug|Sept|Oct|Nov|Dec)[a-z]* ([0-9]+, )?([0-9]{4})\)", "", zn)
            final_items.append(o)
            new_text.append(f"*{zn}")
            rows += 1
            continue

        t = o.current.target.split("(")[0] if o.current.target else None
        if t and t in source_names and len(source_names[t]) > 1:
            if o.current.target.count("(") > 0 and o.current.original.count("[[") == 1:
                if log:
                    print(f"Switching text for {o.current.target} to ''{o.current.target}'' ({o.master.date[:4]})")
                o.current.original = f"[[{o.current.target}|''{o.current.target}'' ({o.master.date[:4]}]]"

        d = build_date_text(o, include_date).replace("E -->", " -->")
        itext = None
        if o.current.unique_id() in section.group_ids:
            rows += build_card_block(o, d, section, sl, final_without_extra, final_items, new_text)
        elif not results.real and o.master.is_reprint and not o.master.has_content and o.master.target in targets:
            print(f"Skipping duplicate {o.master.target} reprint with template {o.master.template} and parent {o.master.parent}")
        elif not results.real and o.master.master_page == "Web/Repost":
            print(f"Skipping reposted video: {o.master.original}")
            continue
        # elif o.master.is_reprint and not o.master.has_content and o.master.original_printing:
        #     print(f"Replacing reprint of {o.master.target} with original version")
        #     itext = build_item_text(ItemId(o.current, o.master.original_printing, False),
        #                             d, sl, final_without_extra, final_items, section.name,
        #                             collapse_audiobooks, section.mark_as_non_canon, results.real, results.person, results.unlicensed, log)
        else:
            if o.master.is_reprint and not results.real:
                print(f"Unexpected state: {o.master.target} reprint with template {o.master.template} and parent {o.master.parent} but no original-printing")
            itext = build_item_text(o, d, sl, final_without_extra, final_items, section.name,
                                    collapse_audiobooks, section.mark_as_non_canon, results.real, results.person, results.unlicensed, log)
        if itext:
            if results.media and o.master.collection_type == "individual" and "{{SeriesListing" in itext:
                itext = re.sub(r"\{\{SeriesListing.*?}} ?", "", itext)
            new_text.append(itext)
            rows += 1

        if not results.real and not o.master.is_lego_or_crossover() and o.master.canon is not None \
                and o.master.canon != results.canon and o.master.target not in both_continuities \
                and "{{BtsOnly}}" not in o.current.extra:
            mismatch.append(o)

    return FinishedSection(name, rows, "\n".join(new_text), section.keep_empty), final_items


def build_card_block(o: ItemId, d: str, section: SectionItemIds, sl: str, final_without_extra: list,
                     final_items: List[ItemId], new_text: list):
    set_items = section.group_items[section.group_ids[o.current.unique_id()]]
    ct = 0
    rx = 1
    block = []
    if o.master.template == FC or o.master.template in GROUP_IN_APPEARANCES:
        set_items = sorted(set_items, key=lambda a: a.current.original)
    elif o.master.is_card_or_mini():
        set_items = sorted(set_items, key=lambda a: ("rulebook" not in a.current.original and "rulebook" not in a.master.original,
                                                     "mission" not in a.current.original and "mission" not in a.master.original,
                                                     a.master.index, a.current.card_sort_text()))

    if o.master.template in GROUP_IN_APPEARANCES:
        master = GROUP_IN_APPEARANCES[o.master.template]
        parent = f"{master} {o.current.extra}".strip()
    elif o.master.template == FC or o.master.target == "Star Wars: Force Collection":
        master = "{{ForceCollection|parent=1}}"
        parent = f"{master} {o.current.extra}".strip()
    elif any(i.master.ref_magazine for i in set_items):
        master = f"{{{{{set_items[0].current.template}|{set_items[0].master.issue}"
        parent = f"{master}|parent=1}}}} {o.current.extra}".strip()
    elif o.master.template:
        master = f"{o.current.original}".replace("}}", "")
        parent = f"{master}}}}} {o.current.extra}".strip()
        if "|parent=1" not in parent and o.master.template != "FilmVideo" and (o.master.mode != "Minis" or o.master.template == "SWIA"):
            parent = parent.replace("}}", "|parent=1}}")
    else:
        master = f"{o.current.original}"
        parent = f"{master} {o.current.extra}".strip()
    items = []
    for c in set_items:
        if c.current.card and c.current.card.startswith("parent="):
            continue
        elif c.current.card:
            ot = build_card_text(o, c).replace("|parent=1", "")
        elif c.current.template == "DatapadCite":
            ot = c.current.original
        else:
            ot = c.master.original
        if (o.master.mode == "Minis" or "mission=" in o.master.original) and o.master.card:
            ot = re.sub(r"\|link=.*?(\|.*?)?}}", "\\1}}", ot)
        elif c.master.ref_magazine:
            ot = re.sub(r"(\{\{(?!FactFile)[A-z0-9]+\|[0-9]+\|.*?)(\|.*?(\{\{'s?}})?.*?)?}}", "\\1}}", ot)
        if ot not in final_without_extra:
            items.append((c, ot))
            final_without_extra.append(ot)

    if o.current.unknown and len(items) < 2 and not o.current.override:
        d += f"{{{{UnknownListing{sl}}}}} "

    to_add = []
    for c, ot in items:
        ex = c.current.extra.strip()
        if len(items) > 1 and "{{1st" in ex:    # move 1stX templates up to the parent
            xid = re.search(r"(\{\{1stc?(ID\|.*?|m|p|r)?)(\|.*?)?}}}?}?", ex)
            if xid:
                if xid.group(1) not in parent:
                    to_add.append(xid.group(0))
                ex = ex.replace(xid.group(0), "").replace("  ", " ")
        zt = "*" + d + re.sub(r"<!--( ?Unknown ?|[ 0-9/X-]+)-->", "", f"{ot} {ex}").strip()
        ct += (zt.count("{") - zt.count("}"))
        if c.master.mode == "Minis" and c.master.card:
            zt = re.sub(r" ?\{\{[Cc]\|[Rr]eissued.*?}}", "", zt)
        final_items.append(c)
        final_without_extra.append(ot)
        block.append(zt)

    if len(items) > 1:
        up = f"{{{{UnknownListing{sl}}}}} " if (o.current.unknown and not o.current.override) else ""
        for x in to_add:
            if o.master.template and f"{{{{{o.master.template}" in x:
                x = re.sub(r"\{\{" + o.master.template + "\|.*?}}", "", x)
            x = x.replace("|}}", "}}")
            parent = f"{parent} {x}"

        if "{{1stID" in parent:
            while parent.count("{{1stID") > 2:
                parent = re.sub(r"^(.*?)\{\{1stID\|(.*)}}(.*?) \{\{1stID\|(.*?)}}", "\\1{{1stID|\\2, \\4}}\\3", parent)
            if parent.count("{{1stID") > 1:
                parent = re.sub(r"\{\{1stID\|(.*)}}(.*) \{\{1stID\|(.*?)}}", "{{1stID|\\1 and \\3}}\\2", parent)

        block.insert(0, f"{d}{{{{SourceContents-start|{up}{parent}}}}}")
        block.append("{{SourceContents-end}}")

    new_text += block
    if ct:
        new_text.append("".join("}" for _ in range(ct)))
    return rx


def is_extra(o: ItemId, ex):
    return o.master.from_extra and "{{co}}" not in ex.lower() and "{{vco}}" not in ex.lower() and \
           "cover only" not in ex.lower() and "{{ad}}" not in ex.lower() and o.current.template != "HomeVideoCite"


def build_flags(o: ItemId, sl, section_name, is_file=False, person=False):
    if is_file and "[[File:" in o.current.original:
        return ""
    elif o.current.is_exception or o.current.override:
        return ""
    elif is_extra(o, o.current.extra or ''):
        if o.master.future or is_file or o.master.has_content or "Collect" in section_name:
            return ""
        elif "{{c|cut}}" in (o.current.extra or "").lower():
            return ""
        elif o.master.is_collection() and (person or "{{crawl" in (o.current.extra or "").lower()):
            return ""
        elif "Weekly" in o.master.target and re.search("(Wars|Back|Jedi) Weekly [0-9]+", o.master.target):
            return ""
        elif person and o.master.template in ("YJA", "All-Stars") and " / " in o.master.original:
            return ""
        elif person and o.master.is_reprint:
            return ""
        elif person and o.master.is_audiobook and o.master.from_extra:
            return ""
        else:
            return f"{{{{SeriesListing{sl}}}}} "
    elif o.current.unknown or o.master.unknown:
        if not (is_file and o.current.template == "Databank" and o.current.url and "gallery" in o.current.url):
            return f"{{{{UnknownListing{sl}}}}} "
    return ""


def build_item_text(o: ItemId, d: str, sl: str, final_without_extra: list, final_items: List[ItemId],
                    section_name, collapse_audiobooks: bool, nc: str, real: bool, person: bool, unlicensed: bool,
                    log: bool, is_file=False, skip_parent=False):
    zt = o.current.original if o.use_original_text else o.master.original
    if not zt.strip():
        return None
    if o.master.ref_magazine:
        zt = re.sub(r"(\{\{(?!FactFile)[A-z0-9]+\|[0-9]+\|.*?)(\|.*?(\{\{'s?}})?.*?)?}}", "\\1}}", zt)

    if o.current.subset:
        zt = re.sub(r"({{[^|}]*?\|(set=)?[^|}]*?\|)(stext=.*?\|)?", f"\\1subset={o.current.subset}|", zt)
    while zt.count("|subset=") > 1:
        zt = re.sub(r"(\|subset=.*?)\1", "\\1", zt)
    zt = re.sub(r"<!--( ?Unknown ?|[ 0-9/X-]+)-->", "", zt)
    while zt.strip().startswith("*"):
        zt = zt[1:].strip()
    if o.current.bold and not (zt.startswith("'''") and zt.endswith("'''")):
        zt = f"'''{zt}'''"
    elif not person and "audiobook" in o.master.original and is_extra(o, o.current.extra or ''):
        return None
    elif d == "<!-- Unknown -->" and "{{Hyperspace" in zt and "/member/fiction" in zt:
        d = ""
    else:
        d += build_flags(o, sl, section_name, is_file=is_file, person=person)
    zn = f"{d}{zt}" if is_file else f"*{d}{zt}"
    if zn.startswith("**"):
        zn = zn[1:]
    zn = swap_parameters(zn).replace("–", "&ndash;").replace("—", "&mdash;")
    if o.current.template == "TCW" and "|d=y" in o.current.original and "|d=y" not in zn:
        zn = re.sub(r"(\{\{TCW\|.*?)}}", "\\1|d=y}}", zn)

    if nc == "{{Nc}}" and ("{{mo}}" in o.current.extra.lower() or "{{1stm" in o.current.extra.lower()):
        nc = "{{Ncm}}"

    if zn in final_without_extra and "{{crp}}" not in o.current.extra.lower():
        if log:
            print(f"Skipping duplicate {zn}")
        return None
    else:
        e = " " + re.sub(r"<!--( ?Unknown ?|[ 0-9/X-]+)-->", "", o.current.extra).strip()
        if not real:
            e = build_iu_extra(zn, e, o, section_name, nc, unlicensed)
        z = f"{zn} {e}".strip()
        if person or not collapse_audiobooks:
            z = z.replace("|audiobook=1", "")
        if not is_file and o.master.date and o.master.date.startswith("Cancel") and "{{c|cancel" not in z.lower():
            z += " {{C|canceled}}"
        if (o.master.mode == "Minis" or o.master.template == "SWIA") and o.master.card:
            z = re.sub(r"\|link=.*?(\|.*?)?}}", "\\1}}", re.sub(r" ?\{\{[Cc]\|[Rr]eissued.*?}}", "", z))
        z = z.replace("–", "&ndash;").replace("—", "&mdash;").replace("  ", " ")
        if not skip_parent:
            z = z.replace("|parent=1", "")
        # z = re.sub(r"\|stext=(.*?)\|\1\|", "|stext=\\1|", z)
        final_items.append(o)
        final_without_extra.append(zn)
        return z


def build_iu_extra(zn, e, o: ItemId, section_name, nc, unlicensed):
    if o.master.repr and o.master.repr not in e:
        e = e.replace(" " + o.master.repr, "")
        e = f"{o.master.repr} {e}".strip()
    if o.master.ab and o.master.ab not in e:
        e = e.replace(" " + o.master.ab, "")
        e = f"{o.master.ab} {e}".strip()
    if "{{Reprint|" in e and "{{Ab|" in e:
        e = re.sub(r"(\{\{Reprint\|.*?}}) (\{\{Ab\|.*?}})$", "\\2 \\1", e)
    if e.count("{{Reprint|") > 1 or e.count("{{Ab|") > 1:
        e = re.sub(r"( \{\{(Reprint|Ab)\|.*?}})\1+", "\\1", e)
    if o.master.crp and "{{crp}}" not in e.lower() and "{{crp}}" not in zn.lower():
        e = "{{Crp}} " + e
    if section_name.startswith("Non-canon"):
        e = re.sub(r"\{\{[Nn]cm}}", "{{Mo}}", re.sub(r"\{\{[Nn]cs?(\|.*?)?}}", "", e))
    elif nc and nc.lower() not in e.lower():
        e = f"{e} {nc}"
        if nc == "{{Ncm}}":
            e = e.replace("{{Mo}}", "")
    if o.master.unlicensed and not unlicensed and "{{Un}}" not in e and "{{un}}" not in e:
        e += " {{Un}}"
    return e


def build_date_text(o: ItemId, include_date):
    if o.current.override_date:
        d = o.current.override_date
    elif o.current.original_date and (o.current.unknown or not o.master.has_date()):
        d = f"{o.current.original_date}?"
    elif not o.master.has_date():
        d = "Unknown"
    elif include_date and o.master.date != "Current":
        d = o.master.date
    elif o.master.has_date() or o.master.date == 'Future' or o.master.date == 'Canceled':
        d = ''
    else:
        d = "Unknown"
    return _build_date_text(o.current.canon_override, o.current.override, d)


def _build_date_text(*d):
    x = ': '.join(i for i in d if i and isinstance(i, str))
    return f"<!-- {x} -->" if x else ""


def compile_found(section: SectionItemIds, mode, canon):
    source_names = defaultdict(list)
    urls = {}
    missing = []
    previous = None
    group = []
    new_found = []

    for o in section.found:
        if o.current.target:
            t = o.current.target.split("(")[0].strip() if o.current.target else None
            if t:
                source_names[t].append(o)

        if o.current.url:
            u = f"{o.current.template}|{o.current.url}"
            if "|oldversion=" in o.current.original:
                u += re.search(r"(\|oldversion=.*?)(\||}|$)", o.current.original).group(1)
            elif "|oldversion=" in o.master.original:
                u += re.search(r"(\|oldversion=.*?)(\||}|$)", o.master.original).group(1)

            if u == "TORweb|holonet/galactic-history":
                pass
            elif u in urls and "|oldversion=" in u:
                print(f"Flagging duplicate old-version entry: {u}")
                o.current.unknown = True
                group.append(o)
                continue
            elif u in urls:
                print(f"Skipping duplicate entry: {u}")
            else:
                urls[u] = o

        if should_group(section.is_appearances, mode, o, canon):
            group.append(o)
        elif o.master.is_reprint and not o.master.has_content and o.master.original_printing:
            new_found.append(ItemId(o.current, o.master.original_printing, False))
        else:
            new_found.append(o)
            if group:
                missing.append((previous, group))
                group = []
            previous = o
    if group:
        missing.append((previous, group))

    return new_found, group, missing, source_names


def should_group(is_appearances, mode, o, canon):
    if mode == BY_INDEX and is_appearances:
        return (o.master.timeline_index(canon) if is_appearances else o.master.index) is None
    elif o.current.old_version or (o.current.override and not o.current.override_date):
        return True
    elif o.master.has_date():
        if o.current.index is None and "audiobook" not in o.master.original and "(audio drama)" not in o.master.original:
            print(f"No index? {o.current.original}, {o.master.original}")
        return False
    return not o.current.original_date


def sort_found(a: ItemId, mode, canon, use_index):
    if mode == BY_INDEX:
        return a.master.sort_index(canon), a.current.index or 0
    elif use_index:
        return a.sort_date(), a.master.sort_mode, not a.master.is_appearance, a.master.sort_index(canon) or 100000, a.sort_text()
    else:
        return a.sort_date(), a.master.sort_mode, a.sort_text(), a.master.sort_index(canon)


def handle_sorting(mode, new_found: List[ItemId], missing: List[Tuple[ItemId, List[ItemId]]], canon: bool, use_index: bool, log: bool):
    if mode == UNCHANGED:
        found = new_found
    else:
        found = sorted(new_found, key=lambda a: sort_found(a, mode, canon, use_index))

    if not found:
        results = []
        for previous, items in missing:
            results += items
        return results

    start, special, end = [], [], []
    for previous, items in missing:
        try:
            index = found.index(previous)
        except ValueError:
            index = None

        z = 0
        for m in items:
            if m.master.date == "Canceled" or m.current.target in LIST_AT_END:
                end.append(m)
            elif m.current.target in LIST_AT_START:
                special.append(m)
            elif previous is None:
                start.append(m)
            elif index is None:
                end.append(m)
            else:
                z += 1
                if mode == BY_INDEX and not m.master.unlicensed:
                    print(f"Missing master index for current index {m.current.index} -> {index + 1}: {m.current.original}")
                found.insert(index + z, m)
    if special:
        start = sorted(special, key=lambda a: a.master.original) + start

    return start + found + end


def get_analysis_from_page(target: Page, infoboxes: dict, types, disambigs, appearances: FullListData,
                           sources: FullListData, bad_cats: list, remap: dict, log=True, collapse_audiobooks=True,
                           index=False):
    text, redirects, results = build_initial_components(target, disambigs, infoboxes, bad_cats, None, log=log)
    build_page_sections(target, text, results, redirects, disambigs, types, appearances, sources, remap, log)
    if results.real and collapse_audiobooks:
        collapse_audiobooks = False

    _, _, analysis = analyze_section_results(target, results, appearances, sources, remap, True,
                                             False, collapse_audiobooks, log, index=index)
    return analysis
