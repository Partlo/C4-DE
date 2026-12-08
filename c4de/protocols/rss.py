from urllib import parse

import time
from typing import Dict, List
import xml.etree.ElementTree as ET
import feedparser
import json
import re
import requests
import html
from datetime import datetime, timedelta
from bs4 import BeautifulSoup
from selenium.webdriver.common.by import By
from selenium.webdriver.support.wait import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC

from pywikibot import Site, Page, Category, User

from c4de.common import error_log, log
from c4de.protocols.edelweiss import build_driver

ANNOUNCEMENTS = "announcements"
ADMIN_REQUESTS = "automated-reports"


def fix_title(title: str):
    if title.count(":") >= 2 and (title.startswith("Wookieepedia") or title.startswith("Forum")):
        return title.split(":", 2)[-1]
    return title


def check_new_pages(site: Site, cache: Dict[str, List[str]], namespace):
    entries_to_report = []
    for e, t, _, _, _, _ in site.newpages(namespaces=namespace, total=15):
        url = parse.unquote(e.full_url()).replace("?", "%3F")
        try:
            pt, ch, message, z = None, None, None, None
            if e.title().startswith("Forum:SH:"):
                pt, ch, message = "Senate Hall", ANNOUNCEMENTS, f"📣 **New Senate Hall thread**: [{fix_title(e.title())}](<{url}>)"
            elif e.title().startswith("Forum:NB:"):
                pt, ch, message = "Administrator's Noticeboard", ANNOUNCEMENTS, f"📢 **New Administrators' noticeboard thread**: [{fix_title(e.title())}](<{url}>)"
            elif e.title().startswith("Forum:SMTNB:"):
                pt, ch, message = "Social Media Team Noticeboard", ANNOUNCEMENTS, f"📢 **New Social Media Team noticeboard thread**: [{fix_title(e.title())}](<{url}>)"
            elif e.title().startswith("Forum:CT:"):
                pt, ch, message = "Consensus Track", ANNOUNCEMENTS, f"📢 **New Consensus track vote**: [{fix_title(e.title())}](<{url}>)"
            elif e.title().startswith("Forum:TC:"):
                pt, ch, message = "Trash Compactor", ANNOUNCEMENTS, f"🗑️ **New Trash Compactor thread**: [{fix_title(e.title())}](<{url}>)"
            elif e.title().startswith("User blog:"):
                if "technical update" in e.title().lower():
                    pt, ch, message = "Fandom Blog", ANNOUNCEMENTS, f"<:fandom:872166055693393940>**New Fandom Staff blog post**\n<{url}>"
            else:
                continue

            if pt:
                if pt not in cache:
                    cache[pt] = []
                if url in cache[pt]:
                    continue
                entries_to_report.append((ch, message, z))
                cache[pt].append(url)
        except Exception as x:
            error_log(f"Encountered {type(x)} while parsing RSS feed entry for {e.title()}", x)

    return entries_to_report


def check_new_pages_rss_feed(site, url, cache: Dict[str, List[str]]):
    d = feedparser.parse(url)

    entries_to_report = []
    if not d.entries and "starwars" in url:
        return check_new_pages(site, cache, namespace=100)

    for e in d.entries:
        try:
            pt, ch, message, z = None, None, None, None
            if e.title.startswith("Forum:SH:"):
                pt, ch, message = "Senate Hall", ANNOUNCEMENTS, f"📣 **New Senate Hall thread**: [{fix_title(e.title)}](<{e.link}>)"
            elif e.title.startswith("Forum:NB:"):
                pt, ch, message = "Administrator's Noticeboard", ANNOUNCEMENTS, f"📢 **New Administrators' noticeboard thread**: [{fix_title(e.title)}](<{e.link}>)"
            elif e.title.startswith("Forum:SMTNB:"):
                pt, ch, message = "Social Media Team Noticeboard", ANNOUNCEMENTS, f"📢 **New Social Media Team noticeboard thread**: [{fix_title(e.title)}](<{e.link}>)"
            elif e.title.startswith("Forum:CT:"):
                pt, ch, message = "Consensus Track", ANNOUNCEMENTS, f"📢 **New Consensus track vote**: [{fix_title(e.title)}](<{e.link}>)"
            elif e.title.startswith("Forum:TC:"):
                pt, ch, message = "Trash Compactor", ANNOUNCEMENTS, f"🗑️ **New Trash Compactor thread**: [{fix_title(e.title)}](<{e.link}>)"
            else:
                continue

            if pt:
                if pt not in cache:
                    cache[pt] = []
                if e.link in cache[pt]:
                    continue
                entries_to_report.append((ch, message, z))
                cache[pt].append(e.link)
        except Exception as x:
            error_log(f"Encountered {type(x)} while parsing RSS feed entry for {e.title}", e)

    return entries_to_report


def parse_diff_description(text):
    table_content = []
    for row in re.findall(r"<tr.*?>((.*?\n)*?.*?)</tr>", text):
        row_content = []
        for line in re.findall(r"<td(.*?)>(.*?)</td>", row[0]):
            if "colspan=2" in line[0]:
                row_content.append(line[1])
            row_content.append(line[1])
        table_content.append(row_content)

    return table_content


def did_edit_add_deletion_template(site, title, description):
    page = Page(site, title)
    if page.title().startswith("Special:") or not page.exists() or page.isRedirectPage():
        return False
    table_content = parse_diff_description(description)
    return any("{{csd" in row[-1].lower() or "{{delete|" in row[-1].lower() for row in table_content if row)


def parse_history_rss_feed(feed_url, cache: Dict[str, List[str]], feed_type):
    if feed_type not in cache:
        cache[feed_type] = []

    d = feedparser.parse(feed_url)

    entries_to_report = []
    for e in d.entries:
        if e.link in cache[feed_type]:
            continue
        entries_to_report.append(e)
        cache[feed_type].append(e.link)

    return entries_to_report


def articles_and_subcategories(c: Category):
    return [*c.articles(), *c.subcategories()]


def check_wookieepedia_feeds(site: Site, cache: Dict[str, List[str]]):
    messages = []

    if not site.logged_in():
        site.login(user="C4-DE Bot")

    to_delete = []
    for p in articles_and_subcategories(Category(site, "Candidates for speedy deletion")):
        if p.title() not in cache["CSD"]:
            messages.append((ADMIN_REQUESTS, f"❗ [**{p.title()}**](<{p.full_url()}>) has been flagged for speedy deletion", p.title()))
        to_delete.append(p.title())
    cache["CSD"] = to_delete

    protect = []
    for p in Category(site, "Requests for protection").articles():
        if p.title() not in cache["Protect"]:
            messages.append((ADMIN_REQUESTS, f"❗ Protection has been requested in [**{p.title()}**](<{p.full_url()}>)", p.title()))
        protect.append(p.title())
    cache["Protect"] = protect

    try:
        entries = check_new_pages(site, cache, namespace=100)
        for cm in entries:
            messages.append(cm)
    except Exception as e:
        error_log(type(e), e.args)

    # try:
    #     entries = check_new_pages(Site(fam='community'), cache, namespace=500)
    #     for cm in entries:
    #         messages.append(cm)
    # except Exception as e:
    #     error_log(type(e), e.args)

    entries = parse_history_rss_feed("https://starwars.fandom.com/wiki/Wookieepedia:Bot_requests?action=history&feed=rss", cache, "Bot Requests")
    for e in entries:
        diff = parse_bot_request_diff(e.description)
        diff_text = f"\n{diff}" if diff else ""
        messages.append(("bot-requests", f"🔧 **WP:BR** was edited by **{e.author}**: [view change](<{e.link}>)\n{diff_text}", None))

    entries = parse_history_rss_feed("https://starwars.fandom.com/wiki/Forum:SH:General_bug_thread?action=history&feed=rss", cache, "Bug Thread")
    for e in entries:
        diff = parse_bot_request_diff(e.description)
        diff_text = f"\n{diff}" if diff else ""
        messages.append((ADMIN_REQUESTS, f"🔧 **Forum:SH:General bug thread** was edited by **{e.author}**: [view change](<{e.link}>)\n{diff_text}", None))

    entries = parse_history_rss_feed("https://starwars.fandom.com/wiki/Wookieepedia:Vandalism_in_progress?action=history&feed=rss", cache, "Vandalism")
    for e in entries:
        messages.append((ADMIN_REQUESTS, f"❗ **WP:VIP** was edited by **{e.author}**: [view change](<{e.link}>)", None))

    entries = parse_history_rss_feed("https://starwars.fandom.com/wiki/Wookieepedia:Spamfilter_problems?action=history&feed=rss", cache, "Spamfilter")
    for e in entries:
        messages.append((ADMIN_REQUESTS, f"⚠️ **WP:SF** was edited by **{e.author}**: [view change](<{e.link}>)", None))

    entries = parse_history_rss_feed("https://starwars.fandom.com/wiki/Wookieepedia:Image_requests?action=history&feed=rss", cache, "Image")
    for e in entries:
        messages.append(("images-and-audio", f"📷  **Wookieepedia:Image requests** was edited by **{e.author}**: [view change](<{e.link}>)", None))

    blocks, block_cache = check_autoblocks(cache)
    logs, log_cache = check_abuse_log(site, cache)
    cache["Autoblock"] = block_cache
    cache["AbuseLog"] = log_cache
    for x in [*blocks, *logs]:
        messages.append(("abuse-logs", x, None))

    return messages, to_delete


def prepare_link(link):
    return parse.quote_from_bytes(link.replace(' ', '_').encode('utf-8'), safe='').replace('%3A', ':')


def check_autoblocks(cache):
    results = []
    new_cache = []
    try:
        r = requests.get("https://starwars.fandom.com/api.php?action=query&format=json&list=blocks&formatversion=2&bklimit=20&bkprop=id%7Cuser%7Cby%7Ctimestamp%7Cexpiry%7Creason%7Crange%7Cflags&bkshow=")
        for x in r.json()['query']['blocks']:
            if not x.get("automatic"):
                continue
            if str(x['id']) not in cache["Autoblock"]:
                reason = x['reason']
                z = re.search(r"\[\[(.*?)(\|(.*?))?\]\]", reason)
                while z:
                    tx = z.group(3) if z.group(3) else z.group(1)
                    yx = "[" + tx + "](https://starwars.fandom.com/wiki/" + prepare_link(z.group(1)) + ")"
                    reason = reason.replace(z.group(0), yx)
                    z = re.search(r"\[\[(.*?)(\|(.*?))?\]\]", reason)

                results.append(f"Autoblock #{x['id']}: {reason}")
            new_cache.append(str(x['id']))
    except Exception as e:
        error_log(f"Encountered {str(e)} while checking block log", e)
    return results, new_cache


def check_abuse_log(site, cache):
    results = []
    new_cache = []
    try:
        r = requests.get("https://starwars.fandom.com/api.php?action=query&format=json&list=abusefilters%7Cabuselog&formatversion=2&abflimit=200&aflfilter=&afllimit=100&aflprop=ids%7Cuser%7Ctitle%7Caction%7Cresult%7Ctimestamp%7Chidden%7Crevid%7Cfilter")
        filter_ids, filter_names = {}, {}
        for i in r.json()['query']['abusefilters']:
            filter_ids[i['description']] = str(i['id'])
            filter_names[str(i['id'])] = i['description']
        records = {}
        window = (datetime.now() - timedelta(days=1)).isoformat()
        for x in r.json()['query']['abuselog']:
            if x['result'] != "disallow" or x['timestamp'] <= window:
                continue
            filter_id = str(x['filter_id'] or filter_ids.get(x['filter']))
            if f"{filter_id}: {x['user']}" in cache["AbuseLog"]:
                new_cache.append(f"{filter_id}: {x['user']}")
                continue

            if x['user'] not in records:
                records[x['user']] = {}
            if filter_id not in records[x['user']]:
                records[x['user']][filter_id] = []
            records[x['user']][filter_id].append(x)

        for user, fx in records.items():
            total = sum(len(fx[f]) for f in fx)
            if total >= 5 or "15" in fx:
                u = User(site, user).full_url()
                for fid, lx in fx.items():
                    results.append(f"[{user}](<{u}>) has triggered [filter #{fid}](<https://starwars.fandom.com/wiki/Special:AbuseLog?wpSearchFilter={fid}>) ({filter_names.get(fid, 'Unknown?')}) {len(lx)} times in the last day")
                    new_cache.append(f"{fid}: {user}")
    except Exception as e:
        error_log(f"Encountered {str(e)} while checking block log", e)
    return results, new_cache


def parse_bot_request_diff(description):
    results = []
    soup = BeautifulSoup(description, "html.parser")
    section = None
    for row in soup.find_all("tr"):
        if row.find("td", class_="diff-empty"):
            cells = row.find_all("td", class_=lambda c: c is None or 'diff-marker' not in c)
            if len(cells) == 2 and cells[0].get("class") is not None and "diff-empty" in cells[0].get("class"):
                if "==" in cells[1].text:
                    section = cells[1].text
                elif section:
                    results.append(re.sub(r"(\[\[User:|\{\{U\|).* [0-9]+:[0-9]+, [0-9]+ [A-z]+ 202[0-9] \(UTC\)", "", cells[1].text))
                else:
                    print(f"No new section detected for the following text: {cells[1].text}")

    return "\n".join([f"```{r.strip()}```" for r in results if r])


def check_entry(*, entries, title_regex, site, link, title, content, check_star_wars, video_id):
    r = requests.get(link).text
    title = check_title_formatting(r, title_regex, title)

    if check_star_wars and "star wars" not in title.lower().replace("-", " ") and \
            "star wars" not in content.lower().replace("-", " "):
        log(f"Skipping non-Star Wars post: {title} --> {link}")
        return

    entries.append({"site": site, "title": title, "url": link, "content": content,
                    "videoId": video_id})


def get_content_from_sw_article(text):
    soup = BeautifulSoup(text, "html.parser")
    content = soup.find("div", class_="content-area")
    if content:
        return content.text
    return ""


def check_sw_news_page(feed_url, cache: Dict[str, List[str]], title_regex):
    page_html = requests.get(feed_url).content
    soup = BeautifulSoup(page_html, "html.parser")

    site = "StarWars.com"
    site_cache = cache.get(site)
    today = datetime.now().strftime("%B %d, %Y")

    initial_entries = []
    entities = soup.find_all("div", class_="entity-details")
    for bumper in entities:
        try:
            h3 = bumper.find("h3", class_="title")
            link = bumper.find("a", class_="entity-link").get("href")
            title = h3.text.strip()
            initial_entries.append({"title": title, "url": link})
        except Exception as e:
            error_log(type(e), e)

    bumpers = soup.find_all("div", class_="content-bumper")
    for bumper in bumpers:
        try:
            h3 = bumper.find("h3", class_="title")
            link = h3.find("a").get("href")
            title = h3.find("span", class_="long-title").text.strip()
            initial_entries.append({"title": title, "url": link})
        except Exception as e:
            error_log(type(e), e)

    grid_items = soup.find_all("li", class_="article-grid")
    for item in grid_items:
        try:
            a = item.find("a")
            link = a.get("href")
            title = a.text.strip()
            pub_date = item.find("p", class_="publish-date").text.strip()
            initial_entries.append({"title": title, "url": link, "date": pub_date})
        except Exception as e:
            error_log(type(e), e)

    final_entries = []
    for e in initial_entries:
        try:
            if site_cache and (e["url"] in site_cache or e["url"].split("starwars.com/")[-1] in site_cache):
                continue

            r_text = requests.get(e["url"], timeout=5).text
            title = check_title_formatting(r_text, title_regex, e["title"])
            if not e.get("date"):
                x = re.search(r'<div class="publish-date">(.*?)</div>', r_text)
                if x:
                    e["date"] = x.group(1)

            if not site_cache:
                if e.get("date") and today not in e["date"]:
                    continue
            else:
                cache[site].append(e["url"])

            d = datetime.now().strftime("%Y-%m-%d")
            try:
                if e.get('date'):
                    x = datetime.strptime(e['date'], "%B %d, %Y")
                    if (datetime.now() - x).days >= 30:
                        continue
                    d = x.strftime("%Y-%m-%d")
                else:
                    d = None
            except Exception:
                pass
            content = get_content_from_sw_article(r_text)
            final_entries.append({"site": site, "title": title, "url": e["url"], "content": content, "date": d})
        except Exception as e:
            error_log(type(e), e)

    # cache["StarWars.com"] = cache["StarWars.com"][-100:]
    return final_entries


def check_ubisoft_news(site, url, feed_url, cache: Dict[str, List[str]]):
    page_html = requests.get(feed_url).content
    soup = BeautifulSoup(page_html, "html.parser")

    initial_entries = []
    for item in soup.find_all("a", class_="updatesFeed__item"):
        try:
            link = item.get("href")
            title = item.find("h2", class_="updatesFeed__item__wrapper__content__title").text.strip()
            pub_date = item.find("span", class_="date").text.strip()
            initial_entries.append({"title": title, "url": link, "date": pub_date})
        except Exception as e:
            error_log(type(e), e)

    final_entries = []
    for e in initial_entries:
        try:
            u = url + e["url"]
            if site not in cache:
                cache[site] = []
            if cache[site] and u in cache[site]:
                continue

            d = datetime.now().strftime("%Y-%m-%d")
            try:
                d = datetime.strptime(e['date'], "%B %d, %Y").strftime("%Y-%m-%d") if e.get('date') else None
            except Exception:
                pass
            final_entries.append({"site": site, "title": e["title"], "url": u, "content": "", "date": d})
            cache[site].append(u)
        except Exception as e:
            error_log(type(e), e)

    return final_entries


def check_blog_list(site, url, feed_url, cache: Dict[str, List[str]]):
    x = None
    try:
        x = requests.get(feed_url, timeout=15).text
    except Exception as e:
        error_log(type(e))
    if not x:
        return []

    soup = BeautifulSoup(x, "html.parser")
    results = []

    for article in reversed(soup.find_all(class_="transmission-wrapper")):
        link = article.find("a", class_="btn")
        if not link:
            continue
        u = link.get('href')
        if site not in cache:
            cache[site] = []
        if cache[site] and u in cache[site]:
            continue

        title = article.find("h2", class_="allblog-title")
        d = article.find("h3", class_="dateski")
        date = d.text.strip() if d else None
        try:
            date = datetime.strptime(date, "%m/%d/%Y").strftime("%Y-%m-%d")
        except Exception:
            pass
        results.append({"site": site, "title": title.text if title else None, "url": u, "content": "", "date": date})
        cache[site].append(u)

    return results


def check_ilm(site, url, feed_url, cache: Dict[str, List[str]]):
    x = None
    try:
        x = requests.get(feed_url, timeout=15).text
    except Exception as e:
        error_log(type(e))
    if not x:
        return []

    soup = BeautifulSoup(x, "html.parser")
    results = []
    i = 0
    for article in soup.find_all("article"):
        if i == 3:
            break
        i += 1
        h3 = article.find("h3", class_="entry-title")
        if not h3:
            continue
        link = h3.find("a")
        if not link:
            continue
        u = link.get('href')
        if u.endswith("/"):
            u = u[:-1]
        if site not in cache:
            cache[site] = []
        if cache[site] and u in cache[site]:
            continue

        d = article.find("span", class_="published")
        date = d.text.strip() if d else None
        try:
            date = datetime.strptime(date, "%B %d, %Y").strftime("%Y-%m-%d")
        except Exception:
            pass
        results.append({"site": site, "title": clean_title(link.text.strip()) if link else None, "url": u, "content": "", "date": date})
        cache[site].append(u)

    return list(reversed(results))


def check_unlimited(site, url, feed_url, cache: Dict[str, List[str]]):
    x = None
    try:
        x = requests.get(feed_url, timeout=15).json()
    except Exception as e:
        error_log(type(e))
    if not (x and x.get('data')):
        print(f"No response from Unlimited: {feed_url} --> {x}")
        return []

    results = []
    if site not in cache:
        cache[site] = []

    articles = x['data']
    # soup = BeautifulSoup(x, "html.parser")
    # script = soup.find("script", id="__NEXT_DATA__")
    # if script and any(s and "dehydratedState" in s for s in script.contents):
    #     target = next(s for s in script.contents if s and "dehydratedState" in s)
    #     data = json.loads(str(target))
    #     articles += data["props"]["pageProps"]["dehydratedState"]["queries"][0]["state"]["data"]["data"]

    for a in articles:
        u = f"{url}/articles/{a['attributes']['slug']}"
        if cache[site] and u in cache[site]:
            continue
        d = None
        if a["attributes"]["publishedAt"]:
            d = a["attributes"]["publishedAt"].split("T")[0]
        t = re.sub(r"'*Star Wars'*", "''Star Wars''", a["attributes"]["title"])

        results.append({"site": site, "title": t, "url": u, "content": "", "date": d})
        cache[site].append(u)

    return results


def check_hunters_news(site, url, feed_url, cache: Dict[str, List[str]]):
    x = None
    try:
        x = requests.get(feed_url, timeout=15).text
    except Exception as e:
        error_log(type(e))
    if not x:
        return []

    soup = BeautifulSoup(x, "html.parser")
    results = []

    for article in reversed(soup.find_all("div", class_="news-clip-box__box")):
        link = article.find("a")
        if not link:
            continue
        u = url + link.get('href')
        if site not in cache:
            cache[site] = []
        if cache[site] and u in cache[site]:
            continue

        t = article.find("span", class_="font-display")
        r = requests.get(u)
        title = check_title_formatting(r.text, "<h[12] .*?<span.*?outline-heading__inner\">(.*?)</span>", t.text if t else "Unknown")
        d = article.find("span", class_="block")
        d = d.text if d else None
        try:
            d = datetime.strptime(d, "%d.%m.%Y").strftime("%Y-%m-%d")
        except Exception:
            pass

        results.append({"site": site, "title": title, "url": u, "content": "", "date": d})
        cache[site].append(u)

    return results


def check_ea_news(site, url, feed_url, cache: Dict[str, List[str]]):
    x = None
    try:
        x = requests.get(feed_url, timeout=15).text
    except Exception as e:
        error_log(type(e))
    if not x:
        return []

    soup = BeautifulSoup(x, "html.parser")
    results = []

    for article in reversed(soup.find_all("ea-tile")):
        link = article.find("ea-cta")
        if not link:
            continue
        link = link.find("a")
        if not link:
            continue
        u = url + link.get('href')
        if site not in cache:
            cache[site] = []
        if cache[site] and u in cache[site]:
            continue

        d = article['eyebrow-secondary-text']
        try:
            d = datetime.strptime(d, "%b %d, %Y").strftime("%Y-%m-%d")
        except Exception as e:
            pass

        results.append({"site": site, "title": article['title-text'], "url": u, "content": "", "date": d})
        cache[site].append(u)

    return results


def check_marvel_page(cache: dict):
    r = None
    site = "Marvel.com"
    try:
        driver = build_driver(headless=False, firefox=True)
        driver.get("https://www.marvel.com")
        time.sleep(10)

        WebDriverWait(driver, 30).until(EC.visibility_of_element_located((By.CLASS_NAME, "FeedCard__Meta__Headline")))
        r = driver.page_source
        driver.close()
    except Exception as e:
        error_log(type(e))
    if not r:
        return []

    results = []
    soup = BeautifulSoup(r, "html.parser")
    for x in soup.findAll("p", class_="FeedCard__Meta__Headline"):
        link = x.find("a")
        if not link:
            continue
        if "Star Wars" not in link.text:
            continue
        u = "https://www.marvel.com/" + link.get('href')
        if site not in cache:
            cache[site] = []
        if cache[site] and u in cache[site]:
            continue

        d = None
        try:
            dx = x.find("span", class_="FeedCard__Meta__Timestamp")
            if dx:
                y = re.search("([0-9]+) days ago", dx.text)
                if y:
                    d = (datetime.now() - timedelta(days=int(y.group(1)))).strftime("%Y-%m-%d")
        except Exception:
            pass

        results.append({"site": site, "title": link.text, "url": u, "content": "", "date": d})
        cache[site].append(u)

    return results


def check_audible(cache: List[str]):
    print("Checking Audible")
    r = None
    try:
        driver = build_driver(headless=False, firefox=True)
        driver.get("https://www.audible.com")
        time.sleep(5)
        driver.get("https://www.audible.com/search?keywords=star+wars&sort=pubdate-desc-rank&pageSize=50&feature_six_browse-bin=18685580011&feature_twelve_browse-bin=18685552011")
        time.sleep(10)

        WebDriverWait(driver, 30).until(EC.visibility_of_element_located((By.CLASS_NAME, "productListItem")))
        r = driver.page_source
        driver.close()
    except Exception as e:
        error_log(type(e))
    if not r:
        return []

    today = datetime.today()
    new_cache = []
    data = {}
    soup = BeautifulSoup(r, "html.parser")
    for x in soup.findAll("li", class_="productListItem"):
        h = x.find("h3")
        if h:
            link = h.find("a")
            if "Star Wars" not in link.text:
                continue
            href = link['href'].split("?")[0]
            book_id = re.sub("/pd(/.*?)?/([A-Z0-9]+)$", "\\2", href)
            print(book_id in cache, book_id, href, link.text)
            if book_id in cache:
                new_cache.append(book_id)
                continue

            date = x.find(class_="releaseDateLabel")
            date_text = date.text.split("Release date:")[-1].strip()
            try:
                dx = datetime.strptime(date_text, "%m-%d-%y")
                if today >= dx:
                    print(f"Skipping past {dx}: {link.title}")
                    continue
            except Exception as e:
                print(f"Cannot parse date string {date_text}: {e}")
            data[book_id] = {"link": href, "text": link.text, "date": date_text}

    results = []
    for book_id, v in data.items():
        fixed = v['text'].replace("Star Wars: ", "").replace(": Star Wars Legends", "").replace(
            "Star Wars Audio Adventures: ", "")
        f1, _, f2 = fixed.replace(")", "").partition(" (")
        results.append(f"**New Audible Listing**:    {fixed}\n- <https://www.audible.com{v['link']}>\n- Release Date: {v['date']}")
        new_cache.append(book_id)

    return results, new_cache


def check_sw(s):
    return any(y in s.lower().replace("-", " ").replace("_", " ") for y in ["star wars", "mandalorian"])


def check_rss_feed(feed_url, cache: Dict[str, List[str]], site, title_regex, check_star_wars):
    x = None
    try:
        x = requests.get(feed_url, timeout=15).text
    except Exception as e:
        error_log(feed_url, type(e))
    if not x:
        return []

    d = feedparser.parse(feed_url)

    if site not in cache:
        cache[site] = []
    site_cache = cache.get(site)
    today1 = datetime.now().strftime("%d %b %Y")
    if today1.startswith("0"):
        today1 = today1[1:]
    today2 = datetime.now().strftime("%Y-%m-%d")
    today3 = datetime.now().strftime("%Y/%m/%d")
    today4 = today3.replace("/0", "/")
    today5 = datetime.now().strftime("%Y%m%d")

    entries_to_report = []
    for e in d.entries:
        if site_cache and e.link in site_cache:
            continue
        # elif not site_cache:
        #     print(e.link, e.title, e.get("published"), today1, today2, today3, today4, today5)
        #     if e.get("published") and today1 not in e.published and today2 not in e.published:
        #         print(e.link, e.title)
        #         continue
        #     elif not any(t in e.link for t in [today2, today3, today4, today5]):
        #         continue
        if "youtube" in e.link and "/shorts/" in e.link:
            continue
        elif site == "*Star Wars*" and "youtube" in e.link:
            try:
                rx = requests.get(e.link.replace("/watch?v=", "/shorts/"))
                if rx.url and "/shorts/" in rx.url:
                    cache[site].append(e.link)
                    continue
            except Exception:
                pass

        if site == "*Star Wars: The Old Republic*":
            if any(x in e.title.lower() for x in ["mise à jour", "de l'histoire", "spieleupdate", "spiel-update", "teaser-clip"]):
                continue
            elif any(f" {x} " in f" {e.title.lower()} " for x in ["de", "la", "zu", "der", "des", "sur"]):
                continue

        try:
            r = requests.get(e.link.replace("http:", "https:")).text
        except Exception as ex:
            error_log(f"Encountered {type(ex)} while checking {e.link}", ex)
            r = ""
        title = check_title_formatting(r, title_regex, e.title)
        content = ""
        if e.get("content"):
            content = e.content[0]["value"]
        elif e.get("description"):
            content = e.description
        elif e.get("summary"):
            content = e.summary
        y = re.search("<meta .*?startDate.*?content=.(20[0-9][0-9]-[0-9][0-9]-[0-9][0-9])", r)
        livestream = y is not None
        date = y.group(1) if y else e.get("date", "").split("T")[0]

        if check_star_wars and not check_sw(title.lower().replace("-", " ")) and \
                (site == "LEGO" or not check_sw(content.lower().replace("-", " "))):
            log(f"Skipping non-Star Wars post: {title} --> {e.link}")
            cache[site].append(e.link)
            continue
        elif site == "Wookieepedia" and "interview" not in title.lower():
            cache[site].append(e.link)
            continue

        template = None
        if (content and ("this week in" in content.lower() or "this week!" in content.lower())) or \
                (title and ("this week in" in title.lower() or "this week!" in title.lower())):
            template = "ThisWeek"
            if "Dispatch" in title:
                title = f"Dispatch: {title.replace('Dispatch', '')}"
            title = title.replace(" &#124; This Week! in Star Wars", "").replace(" | This Week! in Star Wars", "")
        elif content and "the high republic show" in content.lower():
            template = "HighRepublicShow"

        entries_to_report.append({"site": site, "title": title, "url": e.link, "content": content, "date": date,
                                  "videoId": e.get("yt_videoid"), "template": template, "livestream": livestream})
        cache[site].append(e.link)

    if cache.get(site):
        cache[site] = cache[site][-50:]

    return entries_to_report


def check_latest_url(url, cache: dict, site, title_regex):
    last_post_url = cache[site]
    response = requests.get(url, timeout=10)
    if response.url == url:
        error_log(f"Unexpected state, URL {url} did not redirect")
        return []
    elif response.url == last_post_url:
        # log(f"No new articles found on {site}.")
        return []

    cache[site] = response.url
    title = re.search(r"<meta name=\"title\" content=\"(.*?)( \| Marvel)?\"", response.text)
    if title:
        title = title.group(1)
    else:
        log(f"Cannot extract title from URL: {response.url}")
        title = ""

    title = check_title_formatting(response.text, title_regex, title)

    if match_terms(title.lower()):
        return [{"site": site, "title": title, "url": response.url, "content": ""}]
    elif match_terms(response.url.lower()):
        return [{"site": site, "title": title, "url": response.url, "content": ""}]
    elif title:
        log(f"Skipping notification for non-SW article {title}")
    else:
        log(f"Skipping notification for non-SW article {response.url}")
    return []


def match_terms(val):
    return any(x in val or x.replace(" ", "-") in val for x in ["star wars", "ahsoka", "ewoks", "mandalorian"])


def check_title_formatting(text, title_regex, title):
    m = re.search(title_regex, text)
    if m:
        title = m.group(1)
    return clean_title(title)


def clean_title(title):
    title = re.sub(r" ", " ", title).replace("<br>", "")
    title = re.sub(r"<[ie]m?>( )?[ \n]*</[ie]m?>", "\\1", title)
    title = re.sub(r"<[ie]m?><[ie]m?>( )?(.*?)( )?</[ie]m?>( )?</[ie]m?>", "\\1''\\2''\\3\\4", title)
    title = re.sub(r"<em.*?>( )?(.*?)( )?</em>", "\\1''\\2''\\3", title)
    title = re.sub(r"<i( .*?)?>( )?(.*?)( )?</i>", "\\2''\\3''\\4", title)
    title = re.sub(r"<span[^>]*?italic.*?>(.*?)( )?</span>", "''\\1''\\2", title)
    title = re.sub(r"<span[^>]*?>(.*?)( )?</span>", "\\1\\2", title)
    title = title.replace("“", '"').replace("”", '"').replace("’", "'").replace("‘", "'")
    title = title.replace("|", "&#124;").replace("–", "&ndash;").replace("—", "&mdash;")
    title = title.replace("[", "&#91;").replace("]", "&#93;")
    title = title.replace("", "—").replace("", '"').replace("", '"')
    # title = re.sub(r" &#124; ?D[Ii][Ss][Nn][Ee][Yy] ?(\+|Plus)[ ]*(& Disney Junior)?[ ]*$", "", title)
    # title = re.sub(r" (&#124; )?@?StarWarsKids *?x *?@?disneyjunior", "", title)
    title = title.replace("\n", " ").replace("  ", " ")
    if title.strip().endswith("&#124;"):
        title = title.strip()[:-6]
    return html.unescape(title).replace("’", "'").strip()


def check_review_board_nominations(site: Site):
    page = Page(site, "Wookieepedia:Review board membership nominations")
    text = page.get()

    noms = {"EduCorps": [], "AgriCorps": [], "Inquisitorius": []}
    for section in text.split("==[[Wookieepedia:"):
        board = section.split("|", 1)[0]
        if board not in noms:
            continue

        for u in re.findall(r"====\{\{U\|(.*?)}}.*?====", section):
            if u != "USERNAME":
                noms[board].append(u)

    page = Page(site, "Wookieepedia:Review board recruitment")
    text = page.get()
    interested = {"EduCorps": {}, "AgriCorps": {}, "Inquisitorius": {}}
    for section in text.split("===Expression")[1:]:
        board = section.split("|", 1)[0].split("Wookieepedia:")[-1]
        if board not in interested:
            continue

        for u in re.findall(r"(\[\[User:|{{U\|)(?P<user>.*?)(\|.*?)?(]]|}})", section):
            if u[1] != "USERNAME":
                interested[board][u[1]] = datetime.now().strftime("%Y-%m-%d")

    return noms, interested


def check_user_rights_nominations(site: Site):
    page = Page(site, "Wookieepedia:Requests for user rights")
    text = page.get()

    noms = {"Rollback": [], "Admin": [], "Bureaucrat": [], "SMT": [], "Discussions Moderator": []}
    for u in re.findall(r"\n{{/(.*?)/(.*?)}}", text):
        if u[0] not in noms:
            error_log(f"Unexpected nom type {u[0]}")
            noms[u[0]] = []
        if u[1] != "USERNAME":
            noms[u[0]].append(u[1])

    page2 = Page(site, "Wookieepedia:Requests for removal of user rights")
    text2 = page2.get()
    noms["Removal"] = []
    for u in re.findall(r"\n{{/(.*?)}}", text2):
        if u != "USERNAME":
            noms["Removal"].append(u)

    return noms


def check_policy(site: Site):
    page = Page(site, "Wookieepedia:Policy and consensus updates")
    text = page.get()

    year = datetime.today().year
    if f"={year}=" not in text:
        return {}
    section = text.split(f"={year}=")[1]
    section = section.split(f"={year - 1}")[0]
    updates = {}
    current = None
    for line in section.splitlines():
        if not line:
            continue
        elif line.startswith("=="):
            current = line.replace("==", "")
        else:
            if current not in updates:
                updates[current] = []
            match = re.search(r"'''CT:?''':?[ ]+\[\[(?P<link>.*?)]][ ]+.*?'''(?P<result>.*?)'''", line)
            if match:
                x = {k: v.replace("‎", "") for k, v in match.groupdict().items()}
                updates[current].append(x)
            else:
                print(f"Cannot identify results from {line}")
    return updates


def check_consensus_duration(site: Site, offset):
    result = {}
    now = datetime.now()
    for c in ["Consensus track", "Trash compactor nominations"]:
        category = Category(site, c)
        for page in category.articles():
            created = page.oldest_revision['timestamp']
            result[page.title()] = now - (created - timedelta(hours=offset))

    return result


SKIPS = ["audio", "activities", "behind-the-scenes", "community", "databank", "disneyplus", "films", "force-for-change",
         "fuel-your-force", "games-apps", "halloween", "interactive", "life-day", "news", "science-and-star-wars",
         "search", "series", "the-high-republic", "the-star-wars-show", "video", "databank/the-rise-of-skywalker",
         "empire-40th", "esbuncut", "mando-mania", "much-to-learn", "rebels-recon", "return-of-the-jedi-40th",
         "star-wars-40th", "star-wars-celebration", "star-wars-day", "star-wars-galaxy-of-adventures", "tarkin",
         "this-is-madness", "this-week-in-star-wars", "the-star-wars-show-book-club", "the-high-republic-show",
         "obi-wan-wednesdays", "our-star-wars-stories"]
PREFIXES = ["/news/contributor/", "/news/category/", "/news/tag/", "/games-apps/", "/star-wars-fan-awards/", "/interactive/", "/audio/", "fan-awards", "fan-film"]
GALLERIES = ["-history-gallery", "-biography-gallery", "-biography-slideshow", "the-force-gallery", "-details-gallery",
             "-poster-gallery", "-posters-gallery", "-stills-gallery", "/poster-gallery", "/posters-gallery",
             "/stills-gallery", "poster-and-promo-gallery", "-character-posters"]

FULL_SKIP = ["jazwares-micro-galaxy", "jazwares-micro-galaxy-series-v", "news/colin-trevorrow-dirigira-star-wars-episodio-ix",
             "the-high-republic-claudia-gray", "the-high-republic-concept-art-gallery",
             "the-high-republic-daniel-cavan-scott", "the-high-republic-daniel-charles-soule",
             "the-high-republic-daniel-jose-older", "the-high-republic-george-mann",
             "the-high-republic-justina-ireland", "the-high-republic-lydia-kang",
             "the-high-republic-tessa-gratton", "the-high-republic-zoraida-cordova",]


def build_site_map(full: bool):
    t = "{http://www.sitemaps.org/schemas/sitemap/0.9}"
    directory = ET.fromstring(requests.get("https://www.starwars.com/sitemap.xml").text)
    results = set()
    for e in directory:
        for i in e.findall(f'{t}loc'):
            try:
                try:
                    m = requests.get(i.text)
                except Exception:
                    time.sleep(2)
                    m = requests.get(i.text)

                part = ET.fromstring(m.text)
                for u in part.findall(f"{t}url"):
                    for loc in u.findall(f"{t}loc"):
                        if full:
                            results.add(loc.text.split("starwars.com/", 1)[-1])
                            continue

                        if any(loc.text.endswith(f".com/{s}") for s in SKIPS):
                            continue
                        elif any(loc.text.endswith(f".com/{s}") for s in FULL_SKIP):
                            continue
                        elif any(s in loc.text for s in PREFIXES):
                            continue
                        elif any(s in loc.text for s in GALLERIES):
                            continue
                        elif "/series/" in loc.text and re.match(r".*?/series/[a-z0-9-]+$", loc.text):
                            continue
                        elif "/archived-201" in loc.text or "/archived-202" in loc.text:
                            continue
                        elif "/databank/" in loc.text and re.search(r"/databank/[a-z0-9-]+-all", loc.text):
                            continue
                        elif loc.text.endswith("-gallery") or loc.text.endswith("news/contributor"):
                            continue
                        results.add(loc.text.split("starwars.com/", 1)[-1])
            except Exception as e:
                error_log(f"Encountered {str(type(e))} while checking {i.text}", tb=False)
    return results


def compile_tracked_urls(site):
    urls = []
    for y in [*range(1990, datetime.now().year + 1), "Current", "Publisher", "Target", "External"]:
        p = Page(site, f"Wookieepedia:Sources/Web/{y}")
        if p.exists():
            for line in p.get().splitlines():
                if "|sw_url=" in line:
                    urls.append(line.split("|sw_url=")[-1].split("|")[0].split("}", 1)[0])
                elif "{{SW|" in line:
                    urls.append(line.split("|url=", 1)[-1].split("|")[0].split("}", 1)[0])
                    if "{{C|alternate: " in line or "{{C|1=alternate: " in line:
                        urls.append(line.split("alternate: ", 1)[-1].split("}", 1)[0])
                elif "{{C|alternate" in line and "|url=" not in line:
                    urls.append(line.split("alternate: ", 1)[-1].split("}", 1)[0])

    for line in Page(site, "Wookieepedia:Sources/Web/Databank").get().splitlines():
        if "{{Databank|url=" in line:
            urls.append(line.split("|url=", 1)[-1].split("|")[0].split("}", 1)[0])
        elif "{{Databank|" in line:
            urls.append("databank/" + line.split("{{Databank|", 1)[-1].split("|")[0].split("}", 1)[0])
    return urls


IGNORE = """
ahsoka-props-costumes-sdcc-2023
art-inspired-by-the-mandalorian
badge-art-star-wars-celebration-japan-2025
badge-art-swce23
character-posters-ahsoka
community/force-for-change-at-the-force-awakens-world-premiere
community/star-wars-fans
community/star-wars-legion-gallery-part-1
community/star-wars-legion-gallery-part-2
community/star-wars-legion-gallery-part-3
covers-the-high-republic
dark-horse-the-high-republic-phase-iii-artwork-reveal
disneyland-after-dark-star-wars-nite-2024
disneyplus/lego-star-wars
dispatches-from-the-occlusion-zone-nycc-2024
empire-state-building-imperial-march
fashion-illustrator-marilee-heyer-sketches
films/star-wars-episode-ix-the-rise-of-skywalker
films/star-wars-the-clone-wars
first-look-the-mandalorian-season-two
gallery-ewan-mcgregor-honored-with-star-on-hollywood-walk-of-fame
gamescom-stills-star-wars-outlaws
gift-the-galaxy-good-morning-america
heroes-concept-art-the-high-republic
image-gallery-ahsoka-season-1-4k-ultra-hd
image-gallery-the-mandalorian-season-3-4k-ultra-hd
imperial-march-star-wars-empire-state-building-takeover
imperial-march-the-galactic-empire-state-building
interior-pages-marvels-star-wars-legacy-of-vader
into-the-breach-episode-stills-the-bad-batch
lego-star-wars-holiday-special-concept-art
lego-star-wars-the-force-awakens-screenshots
lego-star-wars-the-skywalker-saga
mandalorian-mayhem-rocket-league-screenshots
marvel-star-wars-rebels-variant-covers
news/20-favorite-quotes-the-mandalorian-season-one
news/the-recruit-episode-guide-star-wars-resistance
parody-poster-lego-star-wars-rebuild-the-galaxy
preview-pages-dark-horse-the-bad-batch-issue-1
rebels-season-two-fan-art-contest-winners
reveal-pages-the-star-wars-bestiary-volume-1-creatures-of-the-galaxy
screenshots-minecraft-star-wars-path-of-the-jedi-dlc
screenshots-star-wars-hunters-pc
season-of-the-force-merchandise
shag-beeline-creative-return-of-the-jedi-collection
star-wars-battlefront-screenshots
star-wars-celebration-live-backstage
star-wars-dad-jokes-preview
star-wars-eclipse-screenshots
star-wars-force-arena-mobile-screenshots
star-wars-frames-a-new-hope
star-wars-frames-the-empire-strikes-back
star-wars-heroes-path-screenshots
star-wars-hunters-screenshots
star-wars-insider-the-mighty-walt-marvel-covers
star-wars-jedi-fallen-order-journey-screenshots
star-wars-jedi-survivor-screenshots
star-wars-journey-to-batuu-gameplay-screenshots
star-wars-the-high-republic-character-encyclopedia-nycc-2023
star-wars-uprising-screenshots
stellan-gios-lightsaber-the-high-republic
swce-2023-online-store-products
tales-from-the-death-star-nycc-2023
tetniss-model-close-upds-star-wars-skeleton-crew
the-acolyte-costumes-sdcc-2024
the-bad-batch-mobile-wallpaper
the-empire-strikes-back-ralph-mcquarrie
the-jedi-knights-of-the-high-republic-nycc-2024
thra-6-preview
thra-7-preview
thra-8-preview
villains-concept-art-the-high-republic
wanted-posters-star-wars-rebels

art-awakens-official-rules
eras
go-rogue-contest
news/star-wars-celebration-europe-2023-tickets-retire
projectlegion
series/star-wars-resistance/shorts-collection
series/the-mandalorian/bounty-hunting-highlights
star-wars-rebels-season-2-fan-art-contest
the-high-republic-cavan-scott"""


def compare_site_map(site, series, already_tracked, urls):
    skip = [m['url'] for m in (already_tracked or [])]
    sitemap = build_site_map(False)

    guides, db, series_db = augment_site_map(site, series, urls)
    sitemap = sitemap.union(list(guides) + list(db.keys()) + list(series_db.keys()))
    updated_db_entries = {u: t for u, t in db.items() if u in urls}

    return handle_site_map(sitemap, urls, skip, updated_db_entries, guides)


def handle_site_map(sitemap: set, urls, skip, updated_db_entries, guides):
    diff = []
    ignore = IGNORE.splitlines()
    for x in sorted(sitemap):
        if x in urls or x in ignore or x == "https://www.starwars.com":
            continue
        # elif "-concept-art-gallery" in x or "-episode-stills" in x or "-trivia-gallery" in x or x.startswith("video/"):
        elif x.startswith("video/"):
            continue

        u = f"https://www.starwars.com/{x}"
        if x in skip or u in skip:
            continue
        try:
            r = requests.get(u)
            if r.url != u:
                continue
            elif '<section class="module image_gallery' in r.text and x not in guides and not u.endswith("databank/aat"):
                print(u, "gallery")
                continue
            title = re.search(r"<title>(.*?)</title>", r.text)
            if title:
                title = title.group(1).replace(" | StarWars.com", "").strip()
            else:
                title = "Unable to Determine Title"
            title = title.replace("’", "'").replace('&#39;', "'").replace('&quot;', '"')
            s = "Databank" if x.startswith("databank/") else "StarWars.com"
            if s == "Databank" and ("- " in title or "|" in title):
                title = re.sub(r" ?[-|] (The Acolyte|Star Wars Databank|Databank)", "", title)
            if u in updated_db_entries:
                updated_db_entries.pop(u)
            diff.append({"site": s, "url": u, "title": title, "date": datetime.now().strftime('%Y-%m-%d')})
        except Exception as e:
            error_log(f"Encountered {type(e)} while checking sitemap URL: {u}", e)
    return diff, updated_db_entries


def convert_to_url(s):
    return s.lower().split("(")[0].strip().replace("/", "").replace("  ", " ").replace(" ", "-")


def augment_site_map(site, series, urls):
    urls_to_check = set()
    db_entries = {}
    series_db_entries = {}
    for s in series:
        st = convert_to_url(s.replace(":", ""))
        _, series_urls, series_db = check_series_page(f"https://starwars.com/series/{st}", urls)
        urls_to_check.update(series_urls)
        series_db_entries.update(series_db)

        # try:
        #     d = requests.get(f"https://www.starwars.com/_grill/filter/series/{st}?filter=All&mod=8&slug=all")
        #     if d.status_code != 200:
        #         continue
        #     data = d.json()
        #     for a in data['data']:
        #         series_db_entries[a['href'].split('.com/')[-1]] = re.sub(r" ?- ?Skeleton Crew", "", a['title'])
        #     while data.get('next'):
        #         data = requests.get(f"https://www.starwars.com/_grill/filter/series/{st}{data['next']}").json()
        #         for a in data['data']:
        #             series_db_entries[a['href'].split('.com/')[-1]] = re.sub(r" ?- ?Skeleton Crew", "", a['title'])
        # except Exception as e:
        #     error_log(f"Encountered {type(e)} while checking series DB", e)

        cat = Category(site, f"Category:{s} episodes")
        if not cat.exists():
            continue
        for p in cat.articles():
            if p.title().startswith("Episode "):
                continue
            episode = convert_to_url(p.title())
            if "'" in p.title():
                if check_episode(st, episode.replace("'", ""), urls, urls_to_check, db_entries):
                    continue
            check_episode(st, episode, urls, urls_to_check, db_entries)

    return urls_to_check, db_entries, series_db_entries


def check_target_url(url, urls):
    x, u = url.split(".com/", 1)
    if u in urls:
        return True, None, None
    exists, ep_urls, ep_db = check_series_page(f"https://www.starwars.com/{u}", urls)
    if exists:
        ep_urls.add(u)
        log(f"Found {len(list(ep_db))} entries and {len(ep_urls)} pages on {u}")
    return exists, ep_urls, ep_db


def check_episode(st, episode, urls, urls_to_check, db_entries):
    u = f"series/{st}/{episode}-episode-guide"
    if u in urls:
        return True

    exists, ep_urls, ep_db = check_series_page(f"https://www.starwars.com/{u}", urls)
    if exists:
        urls_to_check.add(u)
        urls_to_check.update(ep_urls)
        log(f"Found {len(list(ep_db))} entries and {len(ep_urls)} pages on {u}")
        db_entries.update(ep_db)
    return exists


def check_series_page(url, tracked):
    urls_to_check, db_entries = set(), {}
    r = requests.get(url)
    if r.status_code == 200 and r.url == url:
        soup = BeautifulSoup(r.content, "html.parser")
        for l in [*soup.find_all("ol", class_="slider-list"), *soup.find_all("section", class_="incredibles_slider"), *soup.find_all("div", "display_filters")]:
            if 'data-title' in l.attrs and "Galleries" in l['data-title']:
                for a in l.find_all("a", class_="entity-link"):
                    z = a['href'].split('.com/')[-1]
                    if z not in tracked:
                        urls_to_check.add(z)
            elif 'data-title' in l.attrs and "Databank" in l['data-title']:
                for a in l.find_all("a", class_="title-link"):
                    z = a['href'].split('.com/')[-1]
                    if z not in tracked and z.split("databank/")[-1] not in tracked:
                        db_entries[z] = re.sub(r" ?- ?The Acolyte", "", a['data-title'])

    return r.status_code == 200, urls_to_check, db_entries
