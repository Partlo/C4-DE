import re

from c4de.sources.domain import Item, ItemId


SUBDOMAINS = ["books", "comicstore", "shop", "digital", "squadbuilder", "comicvine", "cargobay"]
SOLICITS = ["ign.com", "aiptcomics", "gamesradar", "cbr.com", "newsarama", "bleedingcool"]
PRODUCT_DOMAINS = ["phrcomics", "advancedgraphics", "advancedgraphics.com", "blacksabercomics", "comicselitecomics",
                   "inningmoves", "eastsidecomicsdiscogs.com", "blackwells.co.uk", "birdcitycomics", "bigtimecollectibles",
                   "comiccollectorlive", "comics\.org", "phrcomics", "the616comics", "thecomiccornerstore", "thecomicmint",
                   "universal-music.de", "unknowncomicbooks", "frankiescomics", "geekgusher", "hachettebookgroup",
                   "jedi-bibliothek", "kiddinx-shop", "lizzie.audio", "luxor.cz", "midtowncomics", "mikemayhewstudio"]
PRODUCTS = ["LEGOWeb", "Marvel", "DarkHorse", "IDW", "Penguin", "FantasyFlightGames", "AtomicMassGames", "UnlimitedWeb"]
COMMERCIAL_TO_BE_REMOVED = ["Amazon", "Previews"]
DATABASES = ["IMDb", "MobyGames", "BFICite", "BGG", "LCCN", "EndorExpress", "TVcom"]


def is_official_link(o: Item):
    if o:
        return o.template == "OfficialSite" or o.mode == "Official" or (
                o.mode in ["Basic", "External"] and o.original and "official" in o.original.lower() and
                re.search(r"official .*?(site|home ?page)", o.original.lower()))
    return False


def prepare_official_link(o: Item):
    if o.full_url:
        ad = f"|archivedate={o.archivedate}" if o.archivedate else ""
        if "web.archive" in o.extra:
            x = re.search(r"web/([0-9]+)/", o.extra)
            if x:
                ad = f"|archivedate={x.group(1)}"
                o.extra = re.sub(r"\{\{C\|\[http.*?web\.archive\.org/.*?}}", "", o.extra)
        return "Official", f"{{{{OfficialSite|url={o.full_url}{ad}}}}}"
    else:
        return "Official", o.original.replace("WebCite", "OfficialSite")


def prepare_basic_url(o: Item, real):
    if real and o.original and re.search(r"official .*?(site|homepage|page)", o.original.lower()):
        return prepare_official_link(o)
    elif o.full_url:
        ad = f"|archivedate={o.archivedate}" if o.archivedate else ""
        u = o.full_url if o.full_url.startswith("http") else f"https://{o.full_url}"
        return "Basic", f"{{{{WebCite|url={u}|text={o.text}{ad}}}}} {o.extra}".strip()
    else:
        return "Basic", o.original


def is_product_page(u: str):
    return ("/product/" in u or "/products/" in u or "/previews" in u or "/preview.php" in u or "/themes/star-wars" in u or
            u.startswith("profile/profile.php") or
            u.startswith("book/") or
            u.startswith("books/") or
            u.startswith("product/") or
            u.startswith("products/") or
            u.startswith("comics/")) and "subdomain=news" not in u


def is_official_product_page(o: Item, real):
    if o and real and _is_official_product_page(o):
        o.mode = "Official"
        return True
    return False


def _is_official_product_page(o: Item):
    if o.url and o.url.startswith("games/"):
        return o.template in ["SW", "LucasArts"]
    elif o.url and o.url.startswith("games-apps/"):
        return o.template in ["SW"]
    elif o.url and o.template == "DisneyPlus":
        return "browse/entity" in o.url
    elif o.url and o.template == "LucasArts":
        return o.url.startswith("static/") or o.url.startswith("products/")
    return False


def is_publisher(d: ItemId, o: Item, person):
    if o.template == "AtomicMassGames":
        return o.url and o.url.startswith("character/")
    elif o.template == "FantasyFlightGames":
        return o.url and o.url.endswith("-showcase")
    elif o.template == "Disney" and person:
        return o.url and o.url.startswith("book-author/")
    elif o.template == "Comixology" and person:
        return o.url and "comics-creator/" in o.url
    elif o.template in PRODUCTS and o.url and is_product_page(o.url.lower()):
        return True
    return False


def is_commercial(o: Item):
    if o.template in PRODUCTS and o.url and is_product_page(o.url.lower()):
        return True
    if "subdomain=" in o.original and any(f"subdomain={s}" in o.original for s in SUBDOMAINS):
        return True
    if o.template == "SWArchive" and o.url and ("/downloads" in o.original or o.url.startswith("shop/")):
        return True
    if o.template == "WebCite" and o.url:
        if "/product/" in o.url or "/products/" in o.url or "/collections/" in o.url:
            return True
        if any(f"{s}." in o.url for s in PRODUCT_DOMAINS):
            return True
        if "-solicitations" in o.url and any(s in o.url for s in SOLICITS):
            return True
    if o.mode == "Commercial" or o.mode == "Publisher" or o.mode == "Web":
        return any(x in o.original.lower() for x in ["authors/", "author/", "comics/creators", "book-author", "contributors/"])
    return False


def is_bio(o: Item, d: ItemId):
    if o.template in ["MobyGames", "TVcom"]:
        return False
    if not d and o.url and any(o.url.startswith(f"{s}/") for s in ["people", "person", "leadership", "our-team", "bio", "who-we-are"]):
        return True
    elif o.template == "SW" or o.template == "SWArchive":
        return o.url.startswith("news/contributor")
    elif o.template == "ILM":
        return o.url and o.url.startswith("credits/")
    elif o.template == "D23":
        return o.url and o.url.startswith("walt-disney-legend")
    elif o.template == "DisneyPress":
        return o.url and "executives" in o.url
    return False


def is_profile(o: Item):
    if "isprofile=" in o.original:
        return True
    elif o.template == "Spotify":
        return o.url.startswith("artist/")
    elif o.template == "Flickr":
        return (o.url.startswith("photos/") or o.url.startswith("people/")) and o.url.count("/") == 1
    elif o.template == "Blog":
        return "listing=true" in o.original
    elif o.template == "WordPress" or o.template == "Blogspot" or o.template == "Tumblr":
        return "subdomain=" in o.original and "|url=" not in o.original
    elif o.template == "YouTube":
        return re.search(r"YouTube\|channel(name)?=[^|}\n]+\|channel(name)?=[^|}\n]+}}", o.original) and "video=" not in o.original
    return False


def is_special_external(o: Item):
    if o.template == "TORweb":
        return "subdomain=forums" in o.original
    elif o.template and o.url and o.template.startswith("SW"):
        return "/soundboards" in o.url or o.url.startswith("qa/")
    elif o.template == "Audible" and o.date:
        return True
    elif o.template == "WookYouTube":
        return True
    return False


TEMPLATE_ORDERING = {
    "Disney": 9,
    "FantasyFlightGames": 10,
    "AtomicMassGames": 11,
    "Asmodee": 12,
}


def determine_link_order(mode, o: Item, x, media):
    if not o:
        return -1, None, x
    dx = f"0-{o.date}" if o.date == "OfficialSite" else o.date
    if o.master_page == "Web/Repost":
        return 6.2, dx, x
    elif media and (o.publisher_listing or o.master_page in ["Web/Target", "Web/Publisher"]):
        z = 1.2 + (TEMPLATE_ORDERING.get(o.template, 100) / 1000)
        if o.index:
            z += (0.4 if o.template and o.template.startswith("SW") else 0.5) + (o.index / 1000000)
        return z, dx, x
    elif o.template == "SW" and o.url and o.url.startswith("series/"):
        return 1.2, dx, x
    elif mode == "Official":
        return 1.1, dx, x
    elif mode == "Bio":
        return 1.3, dx, x
    elif mode == "Profile":
        return 2, dx, x
    elif mode == "Publisher":
        return 3 + (TEMPLATE_ORDERING.get(o.template, 100) / 1000), dx, x
    elif mode == "Commercial":
        return 3.2, dx, x
    elif o.template == "WP":
        return 4.1, dx, x
    elif o.template in DATABASES:
        return 4.2 if o.template == "IMDb" else 4.201, dx, x
    elif mode == "Interwiki":
        return 4.3, dx, x
    elif o.template in ["SW", "SWArchive", "Blog", "OfficialBlog", "SWBoards"]:
        return 6.1, dx, x
    elif o.mode == "Social" and not o.date:
        return 5.2, dx, x
    elif o.template in ["WebCite", "WookCite", "DiscordCite", "Getty", "JCFCite", "Reddit"]:
        return 5.1 if o.date else 5.15, dx, x
    elif o.template and "YouTube" in o.template and o.date:
        return 5.1, dx, x
    elif o.date and (o.mode == "Basic" or o.mode == "General"):
        return 5.3, dx, x
    else:
        return 6.3, str(o.link_index).zfill(4), x


DOMAINS = ["paninishop.de", "prhcomics.com", "music.apple.com", "audible.com", "shop.deagostini", "penguin.com"]


def is_external_link(d: ItemId, o: Item, unknown, person=False):
    if not d and not o.template:
        return False

    if not d and o.mode == "Basic":
        if any(o.url and u in o.url for u in DOMAINS):
            o.publisher_listing = True
        unknown.append(o)
        return True
    elif d and d.master.is_web_source() and not d.master.external:
        return False
    elif d and d.master.template and "ToyCite" in d.master.template:
        return False
    elif not d and o.original.replace("*", "").startswith("[http"):
        return True
    elif o.template == "Marvel" and o.url.startswith("articles/"):
        return False

    new_mode = change_mode(d, o, person)
    if new_mode:
        o.mode = new_mode
    return bool(new_mode)


def change_mode(d: ItemId, o: Item, person):
    if o.template in DATABASES and not (o.url and "news/" in o.url):
        return "External"
    elif o.mode == "Profile" or is_profile(o):
        return "Profile"
    elif is_bio(o, d):
        return "Bio"
    # elif o.template == "SWArchive" and o.url and o.url.startswith("shop/"):
    #     return "Commercial"
    # elif (o.mode == "Commercial" or o.mode == "Publisher" or o.mode == "Web") and any(x in o.original.lower() for x in ["authors/", "author/", "comics/creators", "book-author", "contributors/"]):
    #     return "Commercial"
    elif d and d.master.external:
        return "Found-External"
    elif is_special_external(o):
        return "External"
    elif "Folio" not in o.original and o.url and ("images-cdn" in o.url or (("subdomain=dmedmedia" in o.original or "subdomain=press" in o.original) and "news/" not in o.original)):
        return "CDN"
    elif o.mode == "Publisher" or is_publisher(d, o, person):
        return "Publisher"
    elif o.mode == "Commercial" or is_commercial(o):
        return "Commercial"
    elif o.mode == "Social":
        if "||" in o.original or "| |" in o.original or o.template == "LinkedIn":
            return "Profile"
        elif o.template == "ArtStation" and "artwork/" not in o.original:
            return "Profile"
        elif o.template == "Twitch" and "video=" not in o.original:
            return "Profile"

    if o.mode in ["External", "Interwiki"]:
        # if o.template == "MobyGames" and not person:
        #     o.override_date = "Target"
        #     o.date = "Target"
        return o.mode
    return None
