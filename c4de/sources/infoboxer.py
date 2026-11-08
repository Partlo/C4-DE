import json
from datetime import datetime
from typing import Dict, Tuple, List

from c4de.common import error_log, handle_multiple_issues
from pywikibot import Page, Category, showDiff
import re


class InfoboxInfo:
    def __init__(self, params, optional, combo, groups):
        self.params = params
        self.optional = optional
        self.combo = combo
        self.groups = groups

    def json(self):
        return {"params": self.params, "optional": self.optional, "combo": self.combo, "groups": self.groups}

    @staticmethod
    def from_json(js):
        return InfoboxInfo(js['params'], js['optional'], js['combo'], js['groups'])


def parse_infobox_category(cat: Category, results):
    for p in cat.articles(namespaces=10):
        x = p.title(with_ns=False).replace("_", " ")
        if p.title().endswith("400"):
            results[x.replace('400', '')] = build_fields_for_infobox(p)
        elif any(p.title(with_ns=False).startswith(y) for y in ["Battle", "Duel", "Campaign", "Mission", "Treaty", "War"]):
            results[x] = None
        else:
            results[x] = build_fields_for_infobox(p)
    for c in cat.subcategories():
        if c.title(with_ns=False) != "Preload templates":
            parse_infobox_category(c, results)


def reload_infoboxes(site):
    infoboxes = list_all_infoboxes(site)
    with open("c4de/data/infoboxes.json", "w") as f:
        as_json = {k: v.json() for k, v in infoboxes.items() if v}
        f.writelines(json.dumps(as_json).replace('}}, "', '}},\n  "'))
    print(f"Loaded {len(infoboxes)} infoboxes from cache")
    return infoboxes


def load_infoboxes(site):
    try:
        with open("c4de/data/infoboxes.json", "r") as f:
            infoboxes = json.loads("\n".join(f.readlines()))
            results = {}
            for k, v in infoboxes.items():
                results[k] = InfoboxInfo.from_json(v)
            return results
    except Exception as e:
        error_log(f"Encountered {type(e)} while loading infobox JSON", e)
        return reload_infoboxes(site)


def list_all_infoboxes(site) -> Dict[str, InfoboxInfo]:
    now = datetime.now()
    results = {}
    parse_infobox_category(Category(site, "Category:Infobox templates"), results)
    if results.get("Battle300"):
        results["Battle300"].optional += [f for f in results["Battle300"].params if f.endswith("3") or f.endswith("4)")]
    if results.get("Battle350"):
        results["Battle350"].optional += [f for f in results["Battle350"].params if f.endswith("4)")]
    duration = datetime.now() - now
    print(f"Loaded {len(results)} infoboxes in {duration.seconds} seconds")
    return results


def build_fields_for_infobox(page) -> InfoboxInfo:
    text = page.get()
    fields = []
    optional = ["no_image"]
    combo, groups = {}, {}
    theme = re.search(r"theme-source=\"(.*?)\"", text)
    if theme:
        fields.append(theme.group(1))
    o = re.search(r"\|optional=(.*?)[|}]", text)
    if o:
        optional += re.split(r',', o.group(1))
    c = re.search(r"\|combo=(.*?)[|}]", text)
    if c:
        combo_fields = re.split(r',', c.group(1))
        for x in combo_fields:
            pieces = x.split(":")
            groups[pieces[0]] = []
            for y in pieces[1:]:
                combo[y] = pieces[0]
                groups[pieces[0]].append(y)
    for r in re.findall(r"<(data|image|title) source=\"(.*?)\" ?/?>", text):
        if r[0] == "image":
            fields.append("image")
            if r[1] == "imagefallback":
                fields += ["option1", "image2", "option2"]
                if "image3" in optional:
                    fields += ["image3", "option3"]
        else:
            if r[1].startswith('b') and re.match(r"b[0-9]+", r[1]):
                fields.append(r[1].replace("b", "battles"))
            fields.append(r[1])
    if page.title() == "Template:MagazineArticle" and "reprinted in" in optional:
        optional.remove("reprinted in")
    return InfoboxInfo(fields, optional, combo, groups)


NEW_NAMES = {
    "oou event": "RealEvent",
}


def separate_templates(text):
    lines = []
    current_line = ""
    bc = 0
    for c in text:
        if c == "{":
            bc += 1
        elif c == "}":
            bc -= 1
        current_line += c

        if bc == 0:
            lines.append(current_line)
            current_line = ""
    lines.append(current_line)
    return "\n".join(lines)


def separate_template_parameters(text):
    lines = []
    current_line = ""
    bc, sc = 0, 0
    for c in text:
        if sc == 0 and bc == 0 and c == "|":
            lines.append(current_line)
            current_line = f"{c}"
            continue

        if c == "{":
            bc += 1
        elif c == "}":
            bc -= 1
        elif c == "[":
            sc += 1
        elif c == "]":
            sc -= 1
        current_line += c
    lines.append(current_line)
    return lines


def balanced_count(string: str, c1, c2):
    return string.count(c1) - string.count(c2)


def parse_infobox(text: str, all_infoboxes: dict) -> Tuple[dict, List[str], List[str], str, str, bool, dict]:
    found, original = None, None
    done, intro_started = False, False
    oc, oc2 = 0, 0
    field = None
    data = {}
    pre, post = [], []
    scroll_box = False
    text = re.sub(r"}}(?! ?as)([A-Za-z _0-9\[\]/|']+''')", "}}\n\\1", text).replace("|text=\n", "|text=").replace("|url=\n", "|url=")

    contents = []
    for line in text.replace("}}{{", "}}\n{{").splitlines():
        if done:
            post.append(line)
        elif found:
            contents.append(line)
        else:
            m = re.search(r"^ *(\{\{[^{}]+?}})?(\{\{[^{}]+?}})?(\{\{[^{}]+?}})?(\{\{([A-Za-z _]+).*?)(\|[a-z]+=.*?)?$", line)
            if m:
                if m.group(1):
                    pre.append(m.group(1))
                if m.group(2):
                    pre.append(m.group(2))
                if m.group(3):
                    pre.append(m.group(3))

                t = m.group(5)
                original = f"{m.group(5)}"
                if t and t.lower().replace("_", " ") in NEW_NAMES:
                    t = NEW_NAMES[t.lower().replace("_", " ")]
                elif t and (" " in t or "_" in t):
                    t = re.sub(r"(\{\{[^{}|\[\]]*?)[ _]([a-z])", lambda j: f"{j.group(1)}{j.group(2).upper()}", t)
                    t = re.sub(r"(\{\{[^{}|\[\]]*?)[ _]([a-z])", lambda j: f"{j.group(1)}{j.group(2).upper()}", t)

                z = t.lower().replace("_", "").replace(" ", "").replace("infobox", "").strip()
                for i in all_infoboxes:
                    if z == i.lower():
                        found = i
                        oc = 2
                        break
                if found:
                    if m.group(6):
                        contents += separate_template_parameters(m.group(6))
                    continue
                elif m.group(4):
                    pre.append(m.group(4))
                    if m.group(6):
                        pre[-1] += m.group(6)
                else:
                    pre.append(line)
            elif "[[File:" in line and not data.get("image") and "image2" not in line and "image3" not in line:
                data["image"] = line
            elif line.startswith("<!--") or "__NOTOC__" in line:
                pre.append(line)
            else:
                if line.strip():
                    done = True
                post.append(line)

    replacements = {}
    for line in contents:
        if done:
            if line.strip() or intro_started:
                intro_started = True
                post.append(line)
            continue

        if "<ref" in line:
            for x in re.findall("(<ref( name=[^\n/>]+?)?>.*?</ref>)", line):
                replacements[f"[ref{len(replacements)}]"] = x[0]
            for k, v in replacements.items():
                line = line.replace(v, k)

        oc += balanced_count(line, "{", "}")
        if oc == 0 and line.strip() == "}}":
            done = True
            continue

        continuation = oc2 > 0 and line.count("}") > line.count("{")
        oc2 += balanced_count(line, "{", "}")
        if continuation:
            data[field] += f" {line}"
            continue

        m = re.search(r"^\|([A-Za-z_ 0-9]+?)=(.*)$", line)
        if m:
            field = m.group(1).strip()
            data[field] = data.get(field) or m.group(2).strip()
        elif field:
            data[field] = f"{data[field]}\n{line}"

        if oc == 0:
            if field is not None and data[field].endswith("}}"):
                data[field] = data[field][:-2]
            done = True
        elif oc == -1 and data[field].endswith("}}"):
            data[field] = data[field][:-2]
            done = True

        if field not in data:
            continue
        n = re.search(r"^(.*?)\|([A-Za-z_ 0-9]+?) ?= ?(.*)$", data[field].replace("\n", "<NL>"))
        if n:
            data[field] = ""
            cx = 0
            while n:
                cx += balanced_count(n.group(1), "{", "}")
                if n.group(1):
                    data[field] += n.group(1).replace("<NL>", "\n")
                if cx > 0:
                    data[field] += f"|{n.group(2)}="
                else:
                    field = n.group(2)
                    data[field] = ""
                nx = n.group(3) or ''
                n = re.search(r"^(.*?)\|([A-Za-z_ 0-9]+?) ?= ?(.*)$", nx)
                if not n and nx:
                    data[field] += nx.replace("<NL>", "\n")

    return data, pre, post, found or "", original, scroll_box, replacements


def restore_references(line, replacements):
    for k, v in replacements.items():
        line = line.replace(k, v)
    if line.count("<ref") > 1:
        line = re.sub(r"((<ref name=\".*?\")>.*?</ref>.*?)\2>.*?</ref>", "\\1\\2 />", line)
    return line


def extract_date(text):
    date_str = None
    m = re.search(r"\|(publish date|publication date|airdate|release date|released|published)=(\n\*)?(.*?)[<\n{]", text)
    if m and "Story reel" in m.group(3):
        m = re.search(r"\*Finished episode.*\n.*?([A-z]+ [0-9]+).*?([0-9]{4})", m.group(3))
    if m:
        date_str = m.group(3).replace("[", "").replace("]", "").replace("*", "").strip()
        date_str = re.sub(r"\[\[([A-Z][a-z][a-z]+)([A-z]+) ([0-9]+)\|\1 \3, ([0-9]+)]]", "\\1\\2 \\3, \\4", date_str)
        date_str = re.sub(r"^.*?([A-Za-z]+ [0-9]*?) ?( ?&[mn]dash; ?[A-Za-z]+( [0-9]+))?,? ([0-9]{4}).*", "\\1, \\4",
                          date_str)
    return date_str


def format_birth_death_field(v):
    x = re.search(r"(^.*?)(\[*[A-z]+]*( [0-9][0-9]?]*)?,?(<ref.*?(/>|</ref>)|\[ref[0-9]+])? \[\[[12][0-9][0-9][0-9]s?(#[0-9]+?)?\|.*?]])", v)
    if not x:
        x = re.search(r"(^.*?)(\[*[A-z]+]*( [0-9][0-9]?]*)?,?(<ref.*?(/>|</ref>)|\[ref[0-9]+])? \[*[12][0-9][0-9][0-9]s?]?]?)", v)
    if not x:
        x = re.search(r"(^.*?)(\[*[A-z]+]* [0-9][0-9]?]*)", v)
    if x:
        pre = x.group(1)
        d = x.group(2)
        v = v.replace(d, "<DATE>")
        y = re.search(r"(<DATE>,?(\[ref[0-9]*]|<ref.*?(/>|</ref>))?)( (in )?|<br ?/?>)(.*?)$", v)
        if y and y.group(6):
            has_ref = "<ref" in y.group(1) or "[ref" in y.group(1)
            z = None
            if not has_ref and "[ref" in y.group(6):
                z = re.search(r"(\[ref[0-9]*])", y.group(6))
            elif not has_ref and "<ref" in y.group(6):
                z = re.search(r"(<ref name.*?(</ref>|/>))", y.group(6))
            v = pre + d + (z.group(1) if z else (y.group(2) or '')) + "<br />" + y.group(6)
        v = v.replace("<DATE>", d)
    elif "<ref" in v or "[ref" in v:
        x = re.search("^(.*?)<br ?/?>(.*?)$", v)
        if x and "<ref" not in x.group(1) and "[ref" not in x.group(1):
            y = None
            if "[ref" in x.group(2):
                y = re.search(r"(\[ref[0-9]+])", x.group(2))
            elif "<ref" in x.group(2):
                y = re.search(r"(<ref name=.*?)( ?/>|>.*?</ref>)", x.group(2))
            if y:
                v = x.group(1) + y.group(1) + "<br />" + x.group(2)

    return v


REMAP = {
    "issue": "issues",
    # "designer": "publisher",
    "artist": "penciller",
    "release date": "start date",
    "developer": "publisher",
    "media_type": "type",
    "prev": "previous",
    "card": "figures",
    "home": "origin",
    "composer": "author"
}


def handle_infobox_on_page(text, page: Page, all_infoboxes, template: str = None, add=False, log=True):
    original_text = f"{text}"
    text = text.replace("|coord=", "|coordinates=")
    data, pre, post, found, original, scroll_box, replacements = parse_infobox(text, all_infoboxes)
    if scroll_box:
        print(f"Scroll box found in infobox; cannot parse {page.title()}")
        return text, found, original
    if not found and add and template:
        if template.lower() not in all_infoboxes:
            return text, found, original
        data = {}
        ix = 0
        for i, ln in enumerate(pre):
            if not ln.startswith("{{") and not ln.startswith("{{Quote") and not ln.startswith("{{Dialogue"):
                ix = i
                break
        post = pre[ix + 1:]
        pre = pre[0:ix + 1]
        found = template
    pre = handle_multiple_issues(pre)

    if not found or found not in all_infoboxes:
        if log:
            print(f"No infobox found, or infobox below body text; cannot parse {page.title()}")
        return text, None, original
    elif found.lower().startswith("year"):
        return text, found, original

    if template and template.lower() in all_infoboxes and template != found:
        print(f"Converting {found} template to {template}")
        found = template

    infobox = all_infoboxes.get(found)
    if not infobox:
        print(f"No infobox found for {found} on {page.title()}")
        return text, None, None
    if "pronouns" not in data:
        r = re.search(r"Category:Individuals with (.*?) pronouns", text)
        data["pronouns"] = r.group(1) if r else ""

    optional = [*infobox.optional, "override", "no_grid_check", "unlisted", "skip_date_cat", "debug_mode", "outside"]
    extra = [k for k in optional if k not in infobox.params]
    params = [*extra, *infobox.params]
    i = -1
    iu_media = found.lower().replace("_", " ") in ["iu media", "inuniversemedia"]
    for f in params:
        i += 1
        v = data.get(f)
        if not v or v == "new":
            if f == "title":
                v = data.get("name") or page.title()
            elif f == "listedpronouns":
                v = "<!--Only include pronouns if they have been explicitly specified by the individual to which this article pertains.-->"
            if f in REMAP.keys():
                v = data.get(REMAP[f]) or v
            if f in REMAP.values() and not v:
                x = [k for k, v in REMAP.items() if v == f and data.get(k)]
                v = data.get(x[0] if x else '') or v
            if f in optional and f not in data and not v:
                continue
            elif f in infobox.combo and (data.get(infobox.combo[f]) or not any(data.get(i) for i in infobox.groups[infobox.combo[f]])):
                continue
            elif f in infobox.groups and any(data.get(i) for i in infobox.groups[f] if i != f):
                continue
            data[f] = v
        elif found == "Person" and (f == "birth" or f == "death"):
            data[f] = format_birth_death_field(v)

    if data.get("published in") and "release date" in data and not data["release date"] and not iu_media:
        p = re.search(r"\[\[(.*?)(\|.*?)?]]", data["published in"])
        if p:
            parent = Page(page.site, p.group(1))
            if parent.exists() and parent.isRedirectPage():
                parent = parent.getRedirectTarget()
            if parent.exists():
                data["release date"] = extract_date(parent.get())

    current = found.replace(" ", "_") if "{{" + found.lower().replace(" ", "_") in text.lower() else found
    new_infobox = ["{{" + current.replace(" ", "_")]
    bc = 2
    i = -1
    added = []
    for f in params:
        if f in added:
            continue
        i += 1
        v = data.get(f)
        if v and (i + 1) < len(params) and f"|{params[i + 1]}=" in v and not data.get(params[i + 1]):
            print(f"Separating {f} line from {params[i + 1]}")
            v, x = v.split(f"|{params[i + 1]}=", 1)
            data[params[i + 1]] = x

        if (f == "no_image" or f == "image") and data.get("no_image"):
            new_infobox.append(f"|no_image=1")
            added += ["no_image", "image"]
        elif f in infobox.combo and (data.get(infobox.combo[f]) or not any(data.get(i) for i in infobox.groups[infobox.combo[f]])):
            continue
        elif f in infobox.groups and any(data.get(i) for i in infobox.groups[f] if i != f):
            continue
        elif f in optional and not v and f not in data and f not in ["other date", "other_date"]:
            continue
        else:
            if v:
                bc += balanced_count(v, "{", "}")
                v = restore_references(v, replacements)
            new_infobox.append(f"|{f}={v or ''}")
            added.append(f)

    if bc > 0:
        new_infobox.append("}}")

    new_text = "\n".join([*pre, *new_infobox, *post])
    if new_text.replace("\n}}", "}}") != original_text.replace("\n}}", "}}").replace("{{" + original, "{{" + found):
        print(f"Found changes for {found} infobox")
        showDiff(original_text.replace("\n}}", "}}").replace("{{" + original, "{{" + found), new_text.replace("\n}}", "}}"))
        print("End")
    return "\n".join([*pre, *new_infobox, "<INFOBOX-END>", *post]), found if found else None, original
