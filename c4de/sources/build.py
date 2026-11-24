import codecs
import re
from datetime import datetime

from pywikibot import Page, Category, showDiff

from c4de.common import error_log, fix_redirects, report_duration, MULTIPLE_ISSUE_CONVERSION, log as _log
from c4de.data.filenames import PROJECT_DIR
from c4de.sources.archive import clean_archive_usages
from c4de.sources.analysis import analyze_section_results
from c4de.sources.cleanup import do_final_replacements, sort_top_template, WORK_HEADERS
from c4de.sources.determine import determine_id_for_item
from c4de.sources.domain import Item, ItemId, FullListData, PageComponents, SectionComponents, FinishedSection, \
    NewComponents, UnknownItems
from c4de.sources.extract import extract_item
from c4de.sources.index import create_index
from c4de.sources.media import MEDIA_STRUCTURE, prepare_media_infobox_and_intro
from c4de.sources.parsing import build_initial_components, build_page_sections, MASTER_STRUCTURE
from c4de.sources.reference import build_card_text
from c4de.sources.works import build_works_section

STATUS = ["Category:Wookieepedia Featured articles", "Category:Wookieepedia Good articles", "Category:Wookieepedia Comprehensive articles"]


def build_section_from_pieces(section: SectionComponents, items: FinishedSection, log, media_cat, start=False):
    if log and items.text:
        _log(f"Creating {items.name} section with {items.rows} / {len(items.text.splitlines())} items")

    pieces = [items.name] if (items.text or items.keep_empty) else []
    if items.rows >= 20 and not any("{{scroll" in i.lower() for i in section.preceding):
        pieces.append("{{ScrollBox|content=")

    pieces += section.preceding
    added_media_cat = any("{{mediacat" in i.lower() for i in pieces)
    if not added_media_cat and media_cat and items.text:
        if start:
            pieces.insert(0, media_cat)
        else:
            pieces.append(media_cat)
        added_media_cat = True

    remove_scroll = False
    if items.rows <= 20 and any("{{scroll" in i.lower() for i in pieces):
        pieces = [ln for ln in pieces if "{{scroll" not in ln.lower()]
        remove_scroll = True

    if items.text:
        pieces.append(items.text)
    if section.trailing:
        pieces.append("")
        pieces += section.trailing
    diff = 0
    for i in range(len(pieces)):
        diff += (pieces[i].count("{{") - pieces[i].count("}}"))
        if diff == -2 and remove_scroll:
            pieces[i] = re.sub(r"^(.*?)}}([^}]*?)$", "\\1\\2", pieces[i])
    if diff > 0:
        pieces.append("}}")
    pieces.append("")
    pieces.append(section.after)
    return "\n".join(pieces).strip() + "\n\n", added_media_cat


def build_subpage_and_section(section: SectionComponents, items: FinishedSection, log, media_cat, start=False):
    if log and items.text:
        _log(f"Creating {items.name} section with {items.rows} / {len(items.text.splitlines())} items")
    elif not items.text:
        return "", "", False

    subpage_pieces = [items.name, items.text]
    important_items = []
    for ln in items.text.splitlines():
        if "{{1st" in ln:
            important_items.append(ln)

    if "===" in items.name and not important_items:
        pieces = []
    else:
        pieces = [items.name, "{{SourcesPage}}"]
        if len(important_items) >= 25 and not any("{{scroll" in i.lower() for i in section.preceding):
            pieces.append("{{ScrollBox|content=")

    pieces += section.preceding
    added_media_cat = any("{{mediacat" in i.lower() for i in pieces)
    if not added_media_cat and media_cat and important_items:
        if start:
            pieces.insert(0, media_cat)
        else:
            pieces.append(media_cat)
        added_media_cat = True

    remove_scroll = False
    if len(important_items) <= 20 and any("{{scroll" in i.lower() for i in pieces):
        pieces = [ln for ln in pieces if "{{scroll" not in ln.lower()]
        remove_scroll = True

    if len(important_items):
        pieces += important_items
    if section.trailing:
        pieces.append("")
        pieces += section.trailing
    diff = 0
    for i in range(len(pieces)):
        diff += (pieces[i].count("{{") - pieces[i].count("}}"))
        if diff == -2 and remove_scroll:
            pieces[i] = re.sub(r"^(.*?)}}([^}]*?)$", "\\1\\2", pieces[i])
    if diff > 0:
        pieces.append("}}")
    pieces.append("")
    pieces.append(section.after)
    return "\n".join(subpage_pieces).strip(), "\n".join(pieces).strip() + "\n\n", added_media_cat


def check_for_media_cat(section: SectionComponents):
    return any("{{mediacat" in i.lower() for i in section.preceding) or "{{mediacat" in section.after.lower()


def find_media_categories(page: Page, media, check_audio):
    cc = page.title().replace("/Legends", "")
    lc = f"{page.title()[0].lower()}{cc[1:]}"
    image_cat = ""
    audio_cat = ""
    for t in (["from", "from the"] if media else ["of", "of the"]):
        if not image_cat:
            if Category(page.site, f"Category:Images {t} {cc}").exists():
                image_cat = f"|imagecat=Images {t} {cc}"
            elif Category(page.site, f"Category:Images {t} {lc}").exists():
                image_cat = f"|imagecat=Images {t} {lc}"
            elif Category(page.site, f"Category:Images {t} {cc}s").exists():
                image_cat = f"|imagecat=Images {t} {cc}s"
            elif Category(page.site, f"Category:Images {t} {lc}s").exists():
                image_cat = f"|imagecat=Images {t} {lc}s"
        if check_audio and not audio_cat:
            if Category(page.site, f"Category:Audio files {t} {cc}").exists():
                audio_cat = f"|soundcat=Audio files {t} {cc}"
            elif Category(page.site, f"Category:Audio files {t} {lc}").exists():
                audio_cat = f"|soundcat=Audio files {t} {lc}"
            elif Category(page.site, f"Category:Audio files {t} {cc}s").exists():
                audio_cat = f"|soundcat=Audio files {t} {cc}s"
            elif Category(page.site, f"Category:Audio files {t} {lc}s").exists():
                audio_cat = f"|soundcat=Audio files {t} {lc}s"
    params = f"{image_cat}{audio_cat}"
    # if params and media:
    #     params = f"|from=1{params}"
    return f"{{{{MediaCat{params}}}}}" if params else None


def matches_category(ln, categories):
    return any(f"[[{c.lower()}|" in ln or f"[[{c.lower()}]]" in ln for c in categories)


def sort_categories(pieces, namespace_id, bad_categories) -> str:
    pieces = "\n".join(pieces)
    if namespace_id == 6:
        return pieces
    final, categories, related_cats, old_rc = [], [], [], []
    rcb_count, regular = 0, 0
    has_bad = False
    pieces = re.sub(r"\|\n+\[\[Category:", "|[[Category:", pieces)

    for line in pieces.splitlines():
        if "{{relatedcategories" in line.lower() or rcb_count > 0 or line.strip().lower().startswith("|[[category"):
            rcb_count += (line.count("{") - line.count("}"))
            if "category:" in line.lower():
                related_cats.append(line)
        elif line.strip().lower().startswith("[[category:"):
            if bad_categories and matches_category(line.strip().lower(), bad_categories) and "Pages without categories" not in line:
                categories.append(f"{line}{{{{InvalidCategory}}}}")
                has_bad = True
            else:
                x = re.search(r"^(\[\[[Cc]ategory:.*?)\| ]]", line)
                if x:
                    related_cats.append("|" + x.group(1) + "]]")
                    old_rc.append(line)
                else:
                    if "category:" in line.lower():
                        regular += 1
                    categories.append(line)
        else:
            final.append(line)

    if regular == 0 and not has_bad:
        categories.append("[[Category:Pages without categories]]")

    if related_cats:
        if len(related_cats) > len(set(related_cats)):
            new_rc = []
            for r in related_cats:
                if r not in new_rc:
                    new_rc.append(r)
            related_cats = [*new_rc]
        if not any("{{RelatedCategories" in r for r in related_cats):
            related_cats.insert(0, "{{RelatedCategories")
        rx = sum(r.count("{") - r.count("}") for r in related_cats)
        if rx > 0:
            related_cats.append("}"*rx)

    categories = set(categories)
    if has_bad and len(categories) == 1:
        categories = [c.replace("{{InvalidCategory}}", "") for c in categories]

    final += sorted(categories, key=lambda a: a.lower().replace("]", "").replace("_", " ").split("|")[0])
    if related_cats:
        final.append("")
        final += related_cats
    x = "\n".join(final).replace("|\n[[Category:", "|[[Category:")
    x = re.sub(r"(\[\[Category:.*?)(\|.*?]])\n\1]]", "\\1\\2", x)
    x = re.sub(r"(\[\[Category:.*?)]]\n\1(\|.*?]])", "\\1\\2", x)
    x = re.sub(r"\n\n+", "\n\n", x)
    return x


def add_parsed_section(pieces: list, component: SectionComponents, finished: FinishedSection, log, mcs_name, real,
                       has_sources_subpage: bool, subpage_pieces, media_cat):
    if has_sources_subpage:
        subpage_text, t, added = build_subpage_and_section(component, finished, log, None)
        if subpage_text:
            subpage_pieces.append("")
            subpage_pieces.append(subpage_text.strip())
    else:
        t, added = build_section_from_pieces(component, finished, log, media_cat if (mcs_name == finished.name or real) else None)
    pieces.append(t)
    return None if added else media_cat


def format_update_contents(ln, page: Page, results: PageComponents, appearances: FullListData, sources: FullListData, types):
    ln = ln.replace("|hide=1", "").replace("{{Update|", "").replace("{{update|", "")
    if ln.count("[") == 0 and ln.count("{") == 0:
        return ln[:-2] if ln.endswith("}}") else ln

    new_items = []
    params = {}
    to_check = list(enumerate(re.findall(r"(\|[a-z]+=\[\[.*?]])", ln)))
    for i, x in to_check:
        params[i] = x
        ln = ln.replace(x, f"<param{i}>")

    for i in re.findall(r",? ?('*(\[\[|\{\{)+[^\n\[\]}{]+(}}|]])'*)}?}?", ln):
        if f"={i[0]}" in ln:
            continue
        if "{{" in i[0]:
            x = extract_item(i[0], False, page.title(), types)
            if x:
                d = determine_id_for_item(x, page, appearances.unique, appearances.urls, appearances.target,
                                          sources.unique, sources.urls, sources.target, {}, results.canon, False)
                if d and x.is_card_or_mini() and d.current.card:
                    new_items.append(build_card_text(d, d).replace("|parent=1", "").replace("|reprint=1", ""))
                    continue
                elif d:
                    new_items.append(d.master.original.replace("|reprint=1", ""))
                    continue
        new_items.append(i[0])
    results = ", ".join(new_items)
    for i, x in params.items():
        results = results.replace(f"<param{i}>", x)
    return results


def build_normal_intro(page: Page, results: PageComponents, appearances: FullListData, sources: FullListData, types: dict):
    pieces = []
    expected_title = page.title().split(" (")[0]
    title_found, section_found = False, False
    needs_stub = bool(results.stub)
    for ln in results.before.strip().splitlines():
        if ln.startswith("==") and not section_found:
            section_found = True
            if results.stub:
                pieces.append("")
                pieces.append(results.stub)
                needs_stub = False

        if "{{top|" in ln.lower() or "{{top}}" in ln.lower():
            pieces.append(sort_top_template(page.title(), ln))
        elif "{{update|" in ln.lower():
            lx = format_update_contents(ln, page, results, appearances, sources, types)
            pieces.append("{{Update|" + lx + "}}")
        elif "|updatecontent=" in ln.lower():
            x = re.search(r"updatecontent=(.*?)(\|[a-z0-9=|]*)?}}$", ln)
            if x:
                lx = format_update_contents(x.group(1), page, results, appearances, sources, types)
                pieces.append(ln.replace(x.group(1), lx))
            else:
                pieces.append(ln)
        else:
            if results.person and not title_found:
                if f"'''{expected_title}'''" in ln:
                    title_found = True
                elif f"{expected_title}'''" in ln.replace('"', '') or f"'''{expected_title}" in ln.replace('"', ''):
                    title_found = True
                elif ln.startswith(expected_title):
                    ln = f"'''{expected_title}'''" + ln[len(expected_title):]
                    title_found = True
                else:
                    a, b, c = expected_title.partition(" ")
                    title_found = f"'''{a} " in ln and f" {c}'''" in ln
            pieces.append(ln)

    if results.person and not title_found:
        z = pieces.index("<INFOBOX-END>") if "<INFOBOX-END>" in pieces else 0
        for i in range(z, len(pieces)):
            if not pieces[i].startswith("{{") and not pieces[i].startswith("|") and not pieces[i].startswith("<"):
                pieces[i] = "{{IntroMissingTitle}} " + pieces[i]
                break

    if needs_stub:
        pieces.append("")
        pieces.append(results.stub)

    return [p for p in pieces if p != "<INFOBOX-END>"]


NO_AUDIO = ["ComicBook", "ComicCollection", "ComicStory", "ComicSeries", "GraphicNovel"]
NO_MEDIA = ["MagazineArticle", "ShortStory"]


def build_final_text(pieces, otx, page: Page, results: PageComponents, disambigs: list, remap: dict,
                     redirects: dict, sources: FullListData, components: NewComponents, log: bool, redo=False):

    subpage_pieces = []
    pieces.append("")
    starting_text = "\n".join(pieces)
    if results.media_cat:
        media_cat = None if results.media_cat == "Ignore" else results.media_cat
    elif results.infobox in NO_MEDIA or "{{MediaCat" in otx:
        media_cat = None
    elif not results.real and not results.media:
        media_cat = None
    else:
        media_cat = find_media_categories(page, media=results.media, check_audio=results.infobox not in NO_AUDIO)

    mc_section_name = None
    if media_cat and not results.sections_have_media_cat():
        sections = sorted([components.links, components.nca, components.apps, components.ncs, components.src], key=lambda a: a.rows)
        sections = [s for s in sections if s.rows > 3 and not (s.rows < 6 and "{{Indexpage" in s.text)]
        mc_section_name = sections[-1].name if sections else None
        if "References" in results.sections and any("{{mediacat" in s.lower() for s in results.sections["References"].lines):
            mc_section_name = None

    structure = MEDIA_STRUCTURE if results.media else MASTER_STRUCTURE
    for key, header_line in structure.items():
        if key == "References":
            if key in results.sections:
                txt, _ = results.sections[key].build_text(media_cat=media_cat)
                pieces.append("\n".join(txt))
                if "{{mediacat" in pieces[-1].lower():
                    media_cat = None
            elif ("<ref" in otx or any("<ref" in p for p in pieces)) and "{{reflist}}" not in otx:
                if media_cat:
                    pieces.append("==Notes and references==\n" + media_cat + "\n{{Reflist}}\n\n")
                    media_cat = None
                else:
                    pieces.append("==Notes and references==\n{{Reflist}}\n\n")
        elif key == "Appearances" and not results.real:
            media_cat = add_parsed_section(pieces, results.apps, components.apps, log, mc_section_name, results.real, False, None, media_cat)
        elif key == "Non-Canon Appearances":
            media_cat = add_parsed_section(pieces, results.nca, components.nca, log, mc_section_name, results.real, False, None, media_cat)
        elif key == "Sources":
            media_cat = add_parsed_section(pieces, results.src, components.src, log, mc_section_name, results.real, results.has_sources_subpage, subpage_pieces, media_cat)
        elif key == "Non-Canon Sources":
            media_cat = add_parsed_section(pieces, results.ncs, components.ncs, log, mc_section_name, results.real, results.has_sources_subpage, subpage_pieces, media_cat)
        elif key == "Links":
            media_cat = add_parsed_section(pieces, results.links, components.links, log, mc_section_name, results.real, False, None, media_cat)
        elif key == "Works":
            media_cat = build_works_section(pieces, results, components.works, log, starting_text, media_cat)
        elif key in results.sections:
            media_cat = build_other_section(pieces, results, components, key, header_line, media_cat, disambigs, remap, redirects, log)

    subpage_text = "\n".join(subpage_pieces).strip()
    if subpage_pieces:
        subpage_text = "{{SourcesPageHeader}}" + subpage_text.replace("==Sources==", "")
        replace = True
        subpage_text = do_final_replacements(subpage_text, replace, False, results.person)

    return final_steps(page, results, components, pieces, disambigs, remap, redirects, media_cat, sources, redo=redo), subpage_text


def build_other_section(pieces, results: PageComponents, components: NewComponents, key, header_line, media_cat,
                        disambigs: list, remap: dict, redirects: dict,  log):
    section = results.sections[key]
    if log:
        _log(f"Creating {key} section with {len(section.lines)} lines and {len(section.subsections)} / {len(section.other)} subsections")

    add_cat = key == "Appearances" or (key == "Contents" and results.infobox == "ExpansionPack") or (results.media and key == "Media")
    lines, added_cat = section.build_text(header_line, media_cat=media_cat if add_cat else None, add_subsections=False)
    if added_cat:
        media_cat = None
    subsections = sorted([(k, v) for k, v in section.subsections.items()], key=lambda a: (a[1].master_num, a[1].num))
    for subheader, subsection in subsections:
        if subheader == "Collections" or subheader == "Collected in":
            tx, added_cat = build_section_from_pieces(results.collections, components.collections, log, None)
            txt = [tx]
        else:
            txt, added_cat = subsection.build_text(subheader)
        lines += txt
        if added_cat:
            media_cat = None
    for other in section.other:
        txt, _ = other.build_text()
        lines += txt

    if not (lines and not lines[-1].strip()):
        lines.append("")

    text = "\n".join(lines)
    if key == "Appearances" and "{{incomplete" in text.lower():
        text = re.sub(r"\{\{[Ii]ncomplete[ _]?List.*?}}", "{{IncompleteApp}}", text)
    elif key == "Credits" and "{{incomplete" in text.lower():
        text = re.sub(r"\{\{[Ii]ncomplete[ _]?List.*?}}", "{{IncompleteCredits}}", text)
    elif key in WORK_HEADERS and "{{incomplete" in text.lower():
        text = re.sub(r"\{\{[Ii]ncomplete[ _]?List.*?}}", "{{IncompleteWorks}}", text)

    if "onlyinclude" in text:
        text = re.sub(r"}}\n\n+</onlyinclude>\n+", "}}\n</onlyinclude>\n\n", text)
    if key not in results.redirects_fixed:
        text = fix_redirects(redirects, text, f"Final-{key}", disambigs, remap, canon=results.canon)

    pieces.append(text)
    pieces.append("")

    return media_cat


def strip_page_number(t):
    return re.sub(r"\{\{PageNumber}} ('*\[+.*?]+'*),? \(?[pagechtr.]+ ?[0-9- ]+[.,)]?(.*?</ref>.*?(\n.*?)*?\r?\n\*.*?\1)", "\\1\\2", t)


def final_steps(page: Page, results: PageComponents, components: NewComponents, pieces: list, disambigs: list,
                remap: dict, redirects: dict, media_cat, sources: FullListData, redo=False):
    if components.navs:
        pieces.append("")
        pieces.append("")
        for i in components.navs:
            if i not in pieces:
                pieces.append(i)
        pieces.append("")

    if media_cat and not any("{{mediacat" in p.lower() for p in pieces):
        for i in range(len(pieces)):
            z = re.search(r"==.*?==+", pieces[-(i + 1)])
            if z:
                pieces[-(i + 1)] = pieces[-(i + 1)].replace(z.group(0), z.group(0) + "\n" + media_cat)
                media_cat = None
                break

    if results.final:
        pieces.append(build_final(results.final, media_cat, redirects, results.canon))

    # now = datetime.now()
    new_txt = sort_categories(pieces, page.namespace().id, results.flag)
    if results.canon and not results.real and "/Legends" in new_txt:
        new_txt = handle_legends_links(new_txt, page.title())

    new_txt, _ = clean_archive_usages(page, new_txt, sources.archive_data, redo)
    if "|archive" in new_txt:
        new_txt, _ = clean_archive_usages(page, new_txt, sources.archive_data, redo)
    if "|archive" in new_txt:
        new_txt, _ = clean_archive_usages(page, new_txt, sources.archive_data, redo)
    # log_time("archive", now)

    if results.is_iu() or results.person:
        new_txt = handle_notoc(new_txt)

    new_txt = re.sub(r"(\{\{DEFAULTSORT:.*?}})\n\n+\[\[[Cc]ategory", "\\1\n[[Category", new_txt)
    new_txt = re.sub(r"(?<![\n=}])\n==", "\n\n==", re.sub(r"\n\n+", "\n\n", new_txt)).strip()
    new_txt = re.sub(r"([Ss]tub|End[Gg]ame)}}\n?==", "\\1}}\n\n==", new_txt)
    new_txt = re.sub(r"(\{\{Quote\|[^\n]+}})\n\n", "\\1\n", new_txt)
    new_txt = new_txt.replace("\n\n}}", "\n}}").replace("\n\n{{More", "\n{{More")
    if "{{Multiple" in new_txt:
        if ("{{Plot}}" in new_txt or "{{Plot|" in new_txt or "{{Plot-link" in new_txt) and re.search(r"==Plot summary==\n\{\{Plot(-link)?(\|.*?)?}}", new_txt):
            new_txt = re.sub(r"(\{\{Multiple.?[Ii]ssues.*?)\|plot(\|.*?)?}}", "\\1\\2}}", new_txt)

        x = re.search(r"\{\{Multiple.?[Ii]ssues\|([^|{}\n]+)}}", new_txt)
        if x:
            new_txt = new_txt.replace(x.group(0), "{{" + MULTIPLE_ISSUE_CONVERSION.get(x.group(1), x.group(1).capitalize()) + "}}")

    # log_time("regex", now)
    replace = True
    if redirects:
        new_txt = fix_redirects(redirects, new_txt, "Final Body", remap, disambigs, canon=results.canon)
    if "{{WP}}" in new_txt:
        new_txt = new_txt.replace("{{WP}}", f"{{{{WP|{page.title()}}}}}")
    elif "{{WP|{{PAGENAME}}" in new_txt:
        new_txt = re.sub(r"(\{\{WP\|[^\n]+?)\{\{PAGENAME}}([^\n}]*?}})", "\\1{{subst:PAGENAME}}\\2",
                         new_txt.replace("{{WP|{{PAGENAME}}", "{{WP|{{subst:PAGENAME}}"))

    # now = datetime.now()
    is_status = any(c.title() in STATUS for c in page.categories())
    t = do_final_replacements(new_txt, replace, is_status, person=results.person)
    # log_time("replace", now)
    return t


def handle_notoc(new_txt):
    has_notoc = "notoc=" in new_txt
    iu_sections = new_txt.count("==History==") + new_txt.count("==Biography==")
    oou_sections = 0
    for sx in ["Works", "Awards and nominations", "Behind the scenes", "Appearances", "Sources", "Notes and references", "External links"]:
        a, b, c = new_txt.partition(f"=={sx}==")
        if b and c:
            iu_sections = a.count("\n==") - a.count("\n===")
            oou_sections = ("\n" + b + c).count("\n==")
            break
    if has_notoc and (iu_sections > 0 or oou_sections < 4):
        new_txt = new_txt.replace("|notoc=1", "")
        _log(f"Removing NOTOC: {iu_sections} IU sections and {oou_sections} OOU sections")
    elif not has_notoc and iu_sections == 0 and oou_sections > 3:
        new_txt = re.sub(r"(\{\{Top(\|.*?)?)}}", "\\1|notoc=1}}", new_txt)
        _log(f"Adding NOTOC to article with no IU sections and {oou_sections} OOU sections")
    return new_txt


def handle_legends_links(text, title):
    body, header, bts = text.partition("==Behind the scenes==")
    if "/Legends" in body:
        new_lines = []
        for line in body.splitlines():
            if "/Legends" in line:
                if not ("{{otheruses" in line.lower() or "{{top" in line.lower() or "{{youmay" in line.lower()):
                    x = re.findall(r"\[\[(.*?)/Legends\|", line)
                    for i in x:
                        if i != title:
                            line = line.replace(f"[[{i}/Legends|{i}]]", f"[[{i}]]")
                            line = line.replace(f"[[{i}/Legends|{i[0].lower()}{i[1:]}]]", f"[[{i[0].lower()}{i[1:]}]]")
                            line = line.replace(f"[[{i}/Legends|{i}s]]", f"[[{i}]]s")
                            line = line.replace(f"[[{i}/Legends|{i[0].lower()}{i[1:]}s]]", f"[[{i[0].lower()}{i[1:]}]]s")
                            line = line.replace(f"[[{i}/Legends", f"[[{i}")
            new_lines.append(line)
        body = "\n".join(new_lines)
    return f"{body}\n{header}{bts}"


def build_final(final, media_cat, redirects, canon):
    templates = {k: v for k, v in redirects.items() if k.startswith("Template:")}
    if templates:
        final = fix_redirects(templates, final, "Ending Text", {}, {}, canon=canon)

    if "==\n" in final and media_cat:
        z = final.split("==\n", 1)
        return f"{z[0]}==\n{media_cat}\n{z[1]}"
    elif media_cat:
        return media_cat + "\n" + final
    else:
        return final


def build_text(target: Page, infoboxes: dict, types: dict, disambigs: list, appearances: FullListData,
               sources: FullListData, bad_cats: list, remap: dict, include_date: bool, *, log=True,
               use_index=True, collapse_audiobooks=True, manual: str = None, extra=None, time=False,
               redirects: dict = None, redo=False):
    start = datetime.now()
    now = start
    text, redirects, results = build_initial_components(target, disambigs, infoboxes, bad_cats, manual, redirects, log=log)

    if time:
        now = report_duration("initial", now, start)

    unknown = build_page_sections(target, text, results, redirects, disambigs, types, appearances, sources, remap, log, extra=extra)
    if results.media:
        pieces = prepare_media_infobox_and_intro(target, results, redirects, disambigs, types, remap, appearances, sources)
    else:
        pieces = build_normal_intro(target, results, appearances, sources, types)

    if time:
        now = report_duration("components", now, start)
    if results.real and collapse_audiobooks:
        collapse_audiobooks = False

    components, unknown_items, analysis = analyze_section_results(
        target, results, appearances, sources, remap, use_index, include_date, collapse_audiobooks, log)
    if time:
        now = report_duration("analysis", now, start)

    new_txt, subpage_text = build_final_text(pieces, text, target, results, disambigs, remap, redirects,
                                             sources, components, log=log, redo=redo)
    if subpage_text and "{{1st" in subpage_text:
        new_txt = new_txt.replace("{{SourcesPage}}", "{{SourcesPage|full=1}}")

    if time:
        report_duration("final", now, start)

    if re.search(r"\{\{[FCG]Anom.*?\|index=.*?}}", target.get()):
        index, old_id = create_index(target.site, target, analysis, appearances.target, sources.target, True)
        if index and "{{Indexpage" not in new_txt:
            if "==Appearances==" in text:
                new_txt = new_txt.replace("==Appearances==", "==Appearances==\n{{Indexpage}}")
            elif "==Sources==" in text:
                new_txt = new_txt.replace("==Sources==", "==Sources==\n{{Indexpage}}")
        new_txt = remove_index_param(new_txt)

    return new_txt, subpage_text, analysis, unknown, unknown_items


def remove_index_param(t):
    return re.sub(r"(\{\{[FCG]Anom.*?)\|index=.*?(\|.*?)?}}", "\\1\\2}}", t)


def build_new_text(target: Page, infoboxes: dict, types: dict, disambigs: list, appearances: FullListData,
                   sources: FullListData, bad_cats: list, remap: dict, include_date: bool, *, log=True,
                   use_index=True, collapse_audiobooks=True, manual: str = None, extra=None, redo=False):
    new_txt, subpage_text, analysis, unknown, unknown_items = build_text(
        target, infoboxes, types, disambigs, appearances, sources, bad_cats, remap, include_date, log=log,
        use_index=use_index, collapse_audiobooks=collapse_audiobooks, manual=manual, extra=extra, redo=redo)

    record_local_unknown(unknown, unknown_items, target)
    return new_txt, subpage_text, unknown, unknown_items


def analyze_target_page(target: Page, infoboxes: dict, types: dict, disambigs: list, appearances: FullListData,
                        sources: FullListData, bad_cats: list, remap: dict, save: bool, include_date: bool, *,
                        log=True, use_index=True, collapse_audiobooks=True, old_text=None, redirects: dict = None):
    old_text = old_text or target.get(force=True)
    new_txt, subpage_text, analysis, unknown, unknown_items = build_text(
        target, infoboxes, types, disambigs, appearances, sources, bad_cats, remap, include_date, log=log,
        use_index=use_index, collapse_audiobooks=collapse_audiobooks, redirects=redirects, manual=old_text)
    subpage = Page(target.site, f"{target.title()}/Sources") if subpage_text else None
    old_subtext = subpage.get() if subpage else None

    with codecs.open(f"{PROJECT_DIR}/c4de/protocols/test_text.txt", mode="w", encoding="utf-8") as f:
        f.writelines(new_txt)

    if save and new_txt != old_text:
        if "�" in new_txt:
            error_log(f"Unexpected characters found in changes")
            error_log(showDiff(old_text, new_txt))
        z1 = re.sub(r"<!--.*?-->", "", new_txt)
        z2 = re.sub(r"<!--.*?-->", "", remove_index_param(old_text))
        match = z1 == z2
        target.put(new_txt, "Source Engine analysis of Appearances, Sources and references", botflag=match, force=True)
    if save and subpage_text and subpage_text != old_subtext:
        z1 = re.sub(r"<!--.*?-->", "", subpage_text)
        z2 = re.sub(r"<!--.*?-->", "", remove_index_param(old_subtext))
        match = z1 == z2
        subpage.put(subpage_text, "Source Engine analysis of Appearances, Sources and references", botflag=match, force=True)

    results = []
    now = datetime.now().strftime('%Y-%m-%d')
    with codecs.open(f"{PROJECT_DIR}/c4de/protocols/unknown.txt", mode="a",
                     encoding="utf-8") as f:
        if len(analysis.abridged) == 1:
            results.append(f"1 abridged audiobook was missing from Appearances: {analysis.abridged[0]}")
        elif analysis.abridged:
            results.append(f"{len(analysis.abridged)} abridged audiobooks were missing from Appearances:")
            results.append("\n".join(f"- {a}" for a in analysis.abridged))

        if analysis.mismatch and target.namespace().id == 0:
            c, d = ("Canon", "Legends") if analysis.canon else ("Legends", "Canon")
            results.append(f"The following {len(analysis.mismatch)} entries are marked as {d} in the Masterlist, but are listed on this {c} article: (experimental feature)")
            results.append("\n".join(f"- `{a.master.original}`" for a in analysis.mismatch))

        # if unknown_items.links:
        #     results.append("Could not identify unknown External Links:")
        #     z = [o.original if isinstance(o, Item) else o for o in unknown_items.links]
        #     results.append("\n".join(f"- `{i}`" for i in z))
        #     f.writelines("\n" + "\n".join(z))

        if unknown_items.apps:
            results.append("Could not identify unknown appearances:")
            record_unknown(unknown_items.apps, results, f, target)

        if unknown_items.src:
            results.append("Could not identify unknown sources:")
            record_unknown(unknown_items.src, results, f, target)

    final_results = []
    for i in results:
        if len(i) > 500:
            x = i.split("\n")
            for z in x:
                if len(z) > 500:
                    final_results += [z[o:o+500] for o in range(0, len(z), 500)]
                else:
                    final_results.append(z)
        else:
            final_results.append(i)

    return results


def record_local_unknown(unknown, unknown_items: UnknownItems, target: Page):
    if unknown or unknown_items.found():
        with codecs.open(f"{PROJECT_DIR}/c4de/sources/unknown.txt", mode="a",
                         encoding="utf-8") as f:
            for x in unknown:
                f.write(u'%s\t%s\n' % (x, target.title()))
            z = set()
            for o in [*unknown_items.apps, *unknown_items.src]:
                z.add(o.original if isinstance(o, Item) else o)
            for o in unknown_items.links:
                z.add(f"Links: {(o.mode + ' ' + o.original) if isinstance(o, Item) else o}")
            for o in unknown_items.final_items:
                if isinstance(o, ItemId) and o.current.original not in z:
                    z.add(f"No Date: {o.current.original}")
                elif not isinstance(o, ItemId) and o not in z:
                    z.add(f"No Date: {o}")
            if z:
                f.writelines("\n".join([f"{o}\t{target.title()}" for o in z]) + "\n")


def record_unknown(unknown, results, f, target):
    r = ""
    for o in unknown:
        x = f"- `{o.original if isinstance(o, Item) else o}`"
        if len(r) + len(x) > 500:
            results.append(r)
            r = f"{x}"
        else:
            r = f"{r}\n{x}"
        if (o.original if isinstance(o, Item) else o).startswith("*"):
            print(target.title(), o.original)
    if r:
        results.append(r)
    f.writelines("\n" + "\n".join([(o.original if isinstance(o, Item) else o) for o in unknown]))
