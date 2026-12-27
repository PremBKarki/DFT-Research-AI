"""Search engines and library catalogues that open in the browser (checked December 2026).

Their rules forbid reading the results with a program, so the app only opens them with the search
words filled in. Those without {q} have no usable search address: their start page opens.
"""

from urllib.parse import quote_plus

ENGINES = {
    "Papers and science": [
        ("Google Scholar", "https://scholar.google.com/scholar?q={q}"),
        ("Semantic Scholar", "https://www.semanticscholar.org/search?q={q}"),
        ("BASE", "https://www.base-search.net/Search/Results?lookfor={q}"),
        ("CORE", "https://core.ac.uk/search?q={q}"),
        ("NASA ADS", "https://ui.adsabs.harvard.edu/search/q={q}"),
        ("NASA Technical Reports", "https://ntrs.nasa.gov/search?q={q}"),
        ("OSTI", "https://www.osti.gov/search/semantic:{q}"),
        ("CiNii (Japan)", "https://cir.nii.ac.jp/all?q={q}"),
        ("WolframAlpha", "https://www.wolframalpha.com/input?i={q}"),
    ],
    "Libraries and books": [
        ("WorldCat (libraries worldwide)", "https://search.worldcat.org/search?q={q}"),
        ("Google Books", "https://www.google.com/search?tbm=bks&q={q}"),
        ("Internet Archive", "https://archive.org/search?query={q}"),
        ("Library of Congress (USA)", "https://www.loc.gov/search/?q={q}"),
        ("British Library", "https://catalogue.bl.uk/nde/search?query={q}"),
        ("National Diet Library (Japan)", "https://ndlsearch.ndl.go.jp/en/search?cs=bib&keyword={q}"),
        ("Trove (Australia)", "https://trove.nla.gov.au/search?keyword={q}"),
        ("Europeana", "https://www.europeana.eu/en/search?query={q}"),
        ("HathiTrust", "https://catalog.hathitrust.org/Search/Home?lookfor={q}"),
        ("Open access books (DOAB)", "https://directory.doabooks.org/discover?query={q}"),
        ("KVK (many catalogues)", "https://kvk.bibliothek.kit.edu/"),
    ],
    "General": [
        ("Google", "https://www.google.com/search?q={q}"),
        ("Bing", "https://www.bing.com/search?q={q}"),
        ("Yahoo", "https://search.yahoo.com/search?p={q}"),
        ("AOL", "https://www.aol.com/search?q={q}"),
        ("WebCrawler", "https://www.webcrawler.com/serp?q={q}"),
        ("Dogpile", "https://www.dogpile.com/serp?q={q}"),
        ("Info.com", "https://www.info.com/serp?q={q}"),
        ("Lycos", "https://www.lycos.com/"),
    ],
    "Own index": [
        ("Brave Search", "https://search.brave.com/search?q={q}"),
        ("Mojeek", "https://www.mojeek.com/search?q={q}"),
        ("Marginalia", "https://marginalia-search.com/search?query={q}"),
        ("Yep", "https://yep.com/web?q={q}"),
        ("Wiby", "https://wiby.me/?q={q}"),
    ],
    "Private": [
        ("DuckDuckGo", "https://duckduckgo.com/?q={q}"),
        ("Startpage", "https://www.startpage.com/sp/search?query={q}"),
        ("Qwant", "https://www.qwant.com/?q={q}"),
        ("Swisscows", "https://swisscows.com/en/web?query={q}"),
        ("MetaGer", "https://metager.org/meta/meta.ger3?eingabe={q}"),
        ("Gibiru", "https://gibiru.com/results.html?q={q}"),
        ("SearXNG (list of servers)", "https://searx.space/"),
        ("YaCy (to install)", "https://yacy.net/"),
    ],
    "AI answers": [
        ("Perplexity", "https://www.perplexity.ai/search?q={q}"),
        ("ChatGPT Search", "https://chatgpt.com/?hints=search&q={q}"),
        ("You.com (account)", "https://you.com/search?q={q}"),
        ("Phind", "https://www.phind.com/search?q={q}"),
        ("Andi", "https://andisearch.com/?q={q}"),
        ("Komo", "https://komo.ai/"),
    ],
    "Countries": [
        ("Baidu (China)", "https://www.baidu.com/s?wd={q}"),
        ("Sogou (China)", "https://www.sogou.com/web?query={q}"),
        ("360 Search (China)", "https://www.so.com/s?q={q}"),
        ("Shenma (China)", "https://m.sm.cn/s?q={q}"),
        ("Yandex (Russia)", "https://yandex.com/search/?text={q}"),
        ("Mail.ru (Russia)", "https://go.mail.ru/search?q={q}"),
        ("Naver (Korea)", "https://search.naver.com/search.naver?query={q}"),
        ("Daum (Korea)", "https://search.daum.net/search?q={q}"),
        ("Yahoo! Japan", "https://search.yahoo.co.jp/search?p={q}"),
        ("Seznam (Czech Republic)", "https://search.seznam.cz/?q={q}"),
        ("Cốc Cốc (Vietnam)", "https://coccoc.com/search?query={q}"),
        ("Virgilio (Italy)", "https://ricerca.virgilio.it/ricerca?qs={q}"),
        ("SAPO (Portugal)", "https://www.sapo.pt/"),
    ],
    "Good causes and paid": [
        ("Ecosia", "https://www.ecosia.org/search?q={q}"),
        ("Lilo", "https://search.lilo.org/?q={q}"),
        ("OceanHero", "https://oceanhero.today/web?q={q}"),
        ("Karma Search", "https://karmasearch.org/search?q={q}"),
        ("Kagi (paid)", "https://kagi.com/search?q={q}"),
    ],
}

# Not offered: the site was closed, unreachable or now belongs to someone else.
LEFT_OUT = (
    "Ask.com", "Excite", "Gigablast", "Stract", "Peekier", "Disconnect Search", "goo", "Parsijoo",
    "Yooz", "Ekoru", "Givero", "Presearch",
)


def address(template: str, words: str) -> str:
    return template.replace("{q}", quote_plus(words))
