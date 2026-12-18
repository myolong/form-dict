#!/usr/bin/env python3
"""src/ 를 읽어 docs/ 에 정적 사이트(무료 양식 작성기)를 만든다.

사용법: python3 build.py   (GitHub Pages: main 브랜치 /docs 배포)

양식 하나 = src/forms/<slug>/ 폴더 하나
  form.json      제목·메뉴·순서·입력 칸(fields)·관련 양식 등
  template.html  A4 종이 모양. {{key}} 자리에 입력값이 들어감
                 필터: {{key|date}} 날짜, {{key|won}} 1,000, {{key|kor}} 한글 금액
                 계산값: {{items_rows}} {{sum_supply}} {{sum_vat}} {{sum_total}} {{approval_box}} {{schedule}}
                 조건: {{#key}}값 있을 때만{{/key}}  {{^key}}값 없을 때만{{/key}}
  guide.html     작성법 글 (h2/h3/ul 등 HTML)
메뉴 목록 = src/menus.json
"""
import html
import json
import re
import shutil
from datetime import date
from pathlib import Path

# ── 사이트 설정 (이름·도메인·애드센스가 정해지면 여기만 바꾸고 다시 빌드) ──────
SITE_URL = "https://formcunning.co.kr"
CUSTOM_DOMAIN = "formcunning.co.kr"
SITE_NAME = "양식컨닝"
SITE_TAGLINE = "업무 양식 컨닝페이퍼"
CONTACT_EMAIL = "salimdict.help@gmail.com"  # 문의 메일 (본업과 분리된 공용 주소)
ADSENSE_CLIENT = "ca-pub-5781805498180631"                       # 승인 후 "ca-pub-..." 입력 → 광고 스크립트·ads.txt 생성
GOOGLE_VERIFICATION = ""
NAVER_VERIFICATION = "c27abaacf7acf26970a9db7a4b149e927e392597"
DAUM_VERIFICATION = "#DaumWebMasterTool:fad476f4501db47dc022af77cfb697b7c4355336e6b10e2d5173902ea6e60862:LJPampnqaffzNtkuALZiYQ=="  # 다음 웹마스터도구 PIN 코드 (robots.txt 맨 아래)
UPDATED = date.today().isoformat()
PRIVACY_FROM = "2026-11-05"  # 개인정보처리방침 시행일 (방침을 바꿀 때만 고침)
# ───────────────────────────────────────────────────────────────────────

ROOT = Path(__file__).parent
SRC = ROOT / "src"
OUT = ROOT / "docs"
BASE_PATH = re.sub(r"^https?://[^/]+", "", SITE_URL).rstrip("/")


def url(path):
    return BASE_PATH + path


def asset(path):
    """자산 주소에 내용 해시를 붙여, 수정 후 브라우저가 옛 파일을 쓰지 않게 한다."""
    import hashlib
    h = hashlib.md5((SRC / path.lstrip("/")).read_bytes()).hexdigest()[:8]
    return url(path) + "?v=" + h


def esc(text):
    return html.escape(str(text), quote=True)



LASTMOD = {}  # 경로 → 수정일 (사이트맵 lastmod)


def date_line(pub, mod):
    if pub == mod:
        return f'<p class="meta">작성 <time datetime="{pub}">{pub}</time></p>'
    return f'<p class="meta">작성 <time datetime="{pub}">{pub}</time> · 최종 수정 <time datetime="{mod}">{mod}</time></p>'


# ── 글별 날짜 (src/dates.json) ─────────────────────────────────────────
# 원본 파일 내용이 바뀐 날만 '수정일'이 바뀐다. 빌드할 때마다 모든 글이 오늘 날짜가 되지 않게 하려는 것.
# 처음 보는 파일은 git 기록(처음 커밋한 날 / 마지막 커밋한 날)으로 채운다.
DATES_FILE = SRC / "dates.json"
_dates = json.loads(DATES_FILE.read_text(encoding="utf-8")) if DATES_FILE.exists() else {}


def _git_dates(rel):
    import subprocess
    try:
        out = subprocess.run(["git", "log", "--follow", "--format=%cs", "--", rel], cwd=ROOT,
                             capture_output=True, text=True, check=True).stdout.split()
        dirty = subprocess.run(["git", "diff", "--quiet", "HEAD", "--", rel], cwd=ROOT).returncode != 0
    except Exception:
        return UPDATED, UPDATED
    if not out:
        return UPDATED, UPDATED
    return out[-1], (UPDATED if dirty else out[0])


def page_dates(*files):
    """원본 파일들의 (작성일, 수정일). 여러 파일이면 가장 이른 작성일, 가장 늦은 수정일."""
    import hashlib
    pubs, mods = [], []
    for f in files:
        f = Path(f)
        if not f.exists():
            continue
        rel = f.relative_to(ROOT).as_posix()
        h = hashlib.md5(f.read_bytes()).hexdigest()
        rec = _dates.get(rel)
        if rec is None:
            pub, mod = _git_dates(rel)
            rec = _dates[rel] = {"published": pub, "modified": mod, "hash": h}
        elif rec["hash"] != h:
            rec.update(modified=UPDATED, hash=h)
        pubs.append(rec["published"])
        mods.append(rec["modified"])
    if not mods:
        return UPDATED, UPDATED
    return min(pubs), max(mods)


def save_dates():
    DATES_FILE.write_text(json.dumps(dict(sorted(_dates.items())), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


# ── 자주 묻는 질문 → FAQPage 구조화 데이터 ────────────────────────────────
def faq_ld(body):
    """본문의 <h2>자주 묻는 질문</h2> 아래 h3(질문)·다음 내용(답)을 FAQPage로 만든다."""
    m = re.search(r"<h2[^>]*>\s*자주 묻는 질문\s*</h2>(.*?)(?=<h2|\Z)", body, re.S)
    if not m:
        return None
    pairs = re.findall(r"<h3[^>]*>(.*?)</h3>(.*?)(?=<h3|\Z)", m.group(1), re.S)

    def text(s):
        return html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", s))).strip()

    qa = [{"@type": "Question", "name": text(q), "acceptedAnswer": {"@type": "Answer", "text": text(a)}}
          for q, a in pairs if text(q) and text(a)]
    return {"@type": "FAQPage", "mainEntity": qa} if qa else None


# ── 관련 공식 자료 (출처 링크) ─────────────────────────────────────────────────────
def sources_html(sources):
    """sources: [(이름, 주소), ...] → 출처 목록 HTML."""
    if not sources:
        return ""
    lis = "".join(
        f'<li><a href="{esc(u)}" target="_blank" rel="noopener">{esc(n)}</a></li>' for n, u in sources
    )
    return f'<section class="sources"><h2>관련 공식 자료</h2><ul>{lis}</ul></section>'


def parse_sources(value):
    """앞머리 한 줄 'sources: 이름 | 주소 ; 이름 | 주소' 를 목록으로."""
    out = []
    for part in (value or "").split(";"):
        if "|" in part:
            n, u = part.split("|", 1)
            out.append((n.strip(), u.strip()))
    return out


# 컨닝 시리즈 (푸터 한 줄)
SERIES = [
    ("살림컨닝", "https://salimdict.com"),
    ("첫직장컨닝", "https://firstjobdict.co.kr"),
    ("양식컨닝", "https://formcunning.co.kr"),
]


# 컨닝 시리즈 바로가기 (로고 줄 오른쪽 카드 버튼, 다른 시리즈 사이트로 이동)
SERIES_BAR = [
    ("살림컨닝", "https://salimdict.com", "살림 꿀팁", "#2f8a4f", "salim"),
    ("첫직장컨닝", "https://firstjobdict.co.kr", "월급·회사생활", "#7a44c2", "firstjob"),
    ("양식컨닝", "https://formcunning.co.kr", "A4 업무 양식", "#e2543b", "form"),
]


def series_bar():
    items = []
    for name, href, desc, color, icon in SERIES_BAR:
        if name == SITE_NAME:
            continue
        img = f'<img src="{url("/assets/series/" + icon + ".svg")}" alt="" width="22" height="22">'
        items.append(f'<a class="sb-item" style="--c:{color}" href="{href}/">{img}<b>{esc(name)}</b>'
                     f'<small>{esc(desc)}</small><i aria-hidden="true">→</i></a>')
    return ('<nav class="series-bar" aria-label="컨닝 시리즈">'
            '<span class="sb-label">컨닝 시리즈</span>' + "".join(items) + '</nav>')

# 쉬는 시간 쪽지: 푸터 바로 위, 운영 중인 미니게임 연결. 본문 안에는 넣지 않음. 인쇄 시 숨김.
# 게임이 늘면 GAMES에 (이름, 주소, 한 줄 설명, 아이콘 파일명) 추가. 아이콘은 src/assets/series/에.
GAMES = [
    ("냥이 꼬리기차", "https://nyangtrain.com/", "아기냥이를 모아 가장 긴 기차 만들기", "nyangtrain"),
    ("붕어빵 사장님", "https://myolong.github.io/haru/", "반죽 붓고, 팥 넣고, 뒤집어서 가게 키우기", "bungeo"),
    ("주차의 신", "https://myolong.github.io/parking/", "지하주차장 남은 한 칸에 한 번에 쏙 넣기", "parking"),
]

def game_note():
    cards = []
    for name, href, desc, icon in GAMES:
        img = f'<img src="{url("/assets/series/" + icon + ".svg")}" alt="" width="52" height="52">'
        cards.append(f'<a class="nt-game" href="{href}" target="_blank" rel="noopener">{img}'
                     f'<span class="t"><strong>{esc(name)}</strong><small>{esc(desc)}</small></span>'
                     '<span class="go">놀러 가기 →</span></a>')
    return ('<aside class="nt-note" aria-label="쉬는 시간 미니게임"><div class="wrap"><div class="nt-paper">'
            '<p class="nt-head"><span class="k">쉬는 시간 쪽지</span><strong>머리 식힐 땐 게임 한 판</strong>'
            '<small>무료 · 설치·가입 없이 휴대폰과 PC에서 바로</small></p>'
            '<div class="nt-games">' + "".join(cards) + '</div></div></div></aside>')

def series_line():
    parts = []
    for name, href in SERIES:
        if name == SITE_NAME:
            parts.append(f'<strong class="current" aria-current="page">{esc(name)}</strong>')
        else:
            parts.append(f'<a href="{href}/">{esc(name)}</a>')
    return '<p class="series-links">컨닝 시리즈: ' + " · ".join(parts) + "</p>"

def read_forms():
    forms = []
    for d in sorted((SRC / "forms").iterdir()):
        if not (d / "form.json").exists():
            continue
        f = json.loads((d / "form.json").read_text(encoding="utf-8"))
        f["slug"] = d.name
        f["path"] = f"/{d.name}/"
        f["template"] = (d / "template.html").read_text(encoding="utf-8")
        g = d / "guide.html"
        f["guide"] = g.read_text(encoding="utf-8").replace('href="/', f'href="{BASE_PATH}/') if g.exists() else ""
        forms.append(f)
    return sorted(forms, key=lambda f: f["order"])


def layout(*, title, description, path, body, menus, active=None, json_ld=None, page_title=None, scripts="", noindex=False):
    canonical = SITE_URL + path
    full_title = page_title or f"{title} | {SITE_NAME}"
    head = []
    if noindex:
        head.append('<meta name="robots" content="noindex">')
    if GOOGLE_VERIFICATION:
        head.append(f'<meta name="google-site-verification" content="{esc(GOOGLE_VERIFICATION)}">')
    if NAVER_VERIFICATION:
        head.append(f'<meta name="naver-site-verification" content="{esc(NAVER_VERIFICATION)}">')
    if ADSENSE_CLIENT:
        head.append(f'<script async src="https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js?client={esc(ADSENSE_CLIENT)}" crossorigin="anonymous"></script>')
    for ld in (json_ld or []):
        head.append('<script type="application/ld+json">' + json.dumps(ld, ensure_ascii=False) + "</script>")
    nav = "".join(
        f'<a href="{url("/" + m["id"] + "/")}"{" aria-current=\"page\"" if active == m["id"] else ""}>{esc(m["short"])}</a>'
        for m in menus
    )
    return f"""<!doctype html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(full_title)}</title>
<meta name="description" content="{esc(description)}">
<link rel="canonical" href="{esc(canonical)}">
<meta property="og:type" content="website">
<meta property="og:site_name" content="{esc(SITE_NAME)}">
<meta property="og:title" content="{esc(full_title)}">
<meta property="og:description" content="{esc(description)}">
<meta property="og:url" content="{esc(canonical)}">
<meta property="og:locale" content="ko_KR">
<meta property="og:image" content="{SITE_URL}/assets/og.png">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
<meta property="og:image:alt" content="{esc(SITE_NAME)} - {esc(SITE_TAGLINE)}">
<meta name="twitter:card" content="summary_large_image">
<meta name="theme-color" content="#fffdf6">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Nanum+Myeongjo:wght@400;700;800&family=Nanum+Pen+Script&family=Noto+Sans+KR:wght@400;600;800&display=swap">
<link rel="icon" href="{url('/favicon.ico') + '?v=2'}" sizes="48x48">
<link rel="icon" href="{url('/assets/favicon.svg') + '?v=2'}" type="image/svg+xml">
<link rel="apple-touch-icon" href="{url('/assets/apple-touch-icon.png') + '?v=2'}">
<link rel="alternate" type="application/rss+xml" title="{esc(SITE_NAME)}" href="{url('/rss.xml')}">
<link rel="stylesheet" href="{asset('/assets/style.css')}">
{chr(10).join(head)}
</head>
<body>
<header class="site-header">
  <div class="wrap">
    <div class="top"><a class="logo" href="{url('/')}"><img src="{url('/assets/favicon.svg') + '?v=2'}" alt="" width="30" height="30">{esc(SITE_NAME)}</a><div class="head-side"><span class="tagline">{esc(SITE_TAGLINE)}</span>{series_bar()}</div></div>
    <nav class="menu" aria-label="메뉴">{nav}</nav>
  </div>
</header>
<main class="wrap">
{body}
</main>
{game_note()}
<footer class="site-footer">
  <div class="wrap">
    <p>이 사이트의 양식과 설명은 일반적인 참고용입니다. 회사·기관·관공서에 정해진 양식이 있으면 그 양식을 우선 사용하고, 법률 문제는 전문가 상담을 받으세요. 입력한 내용은 서버로 전송·저장되지 않습니다.</p>
    <p><a href="{url('/about/')}">사이트 소개</a> · <a href="{url('/terms/')}">이용 안내</a> · <a href="{url('/privacy/')}">개인정보처리방침</a> · <a href="{url('/contact/')}">문의</a></p>
    {series_line()}
    <p>© {date.today().year} {esc(SITE_NAME)}</p>
  </div>
</footer>
{scripts}
</body>
</html>
"""


def write(path, content):
    target = OUT / path.lstrip("/")
    if path.endswith("/"):
        target = target / "index.html"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


def cards(forms):
    return "\n".join(
        f'<li data-name="{esc(f["title"] + " " + " ".join(f.get("aka", [])))}"><a href="{url(f["path"])}"><strong>{esc(f["title"])}</strong><span>{esc(f["card"])}</span></a></li>'
        for f in forms
    )


AD = '<div class="ad-slot"></div>'
ALL_ITEMS = []  # 양식+도구 전체 (페이지 아래 '같은 메뉴 다른 양식' 목록에 씀)


def more_links(item, menus, skip=()):
    """같은 메뉴의 다른 양식·도구 글자 링크 + 다른 메뉴 바로가기 (색인을 돕는 내부 링크)"""
    menu = next(m for m in menus if m["id"] == item["menu"])
    sib = [x for x in ALL_ITEMS if x["menu"] == item["menu"] and x["path"] != item["path"] and x.get("slug") not in skip]
    html = ""
    if sib:
        html += (f'<h2>{esc(menu["title"])} 다른 양식</h2><ul class="link-list">'
                 + "".join(f'<li><a href="{url(x["path"])}">{esc(x["title"])}</a></li>' for x in sib) + "</ul>")
    others = [m for m in menus if m["id"] != item["menu"]]
    html += ('<p class="menu-links"><b>다른 메뉴</b> ' + " · ".join(
        f'<a href="{url("/" + m["id"] + "/")}">{esc(m["title"])}</a>' for m in others) + "</p>")
    return f'<section class="more-links">{html}</section>'
ARTICLES = []  # 서류 작성 가이드 글 (양식 페이지 아래 '함께 읽으면 좋은 가이드'에 씀)


def form_page(f, forms, menus):
    menu = next(m for m in menus if m["id"] == f["menu"])
    d = SRC / "forms" / f["slug"]
    pub, mod = page_dates(d / "form.json", d / "template.html", d / "guide.html")
    LASTMOD[f["path"]] = mod
    by_slug = {x["slug"]: x for x in forms}
    related = [by_slug[s] for s in f.get("related", []) if s in by_slug]
    cfg = {k: f[k] for k in ("slug", "fields", "template") if k in f}
    for k in ("has_items", "min_rows", "approval_default", "simple_items", "vat_default"):
        if k in f:
            cfg[k] = f[k]
    blank_only = f.get("blank_only", False)
    buttons = (
        '<button type="button" class="btn primary" id="btn-print">빈 서식 인쇄 · PDF 저장</button>'
        if blank_only else
        '<button type="button" class="btn primary" id="btn-print">인쇄 · PDF 저장</button>'
        '<button type="button" class="btn" id="btn-blank">빈 양식 인쇄</button>'
        '<button type="button" class="btn" id="btn-clear">입력 지우기</button>'
    )
    notice = f'<div class="notice">{f["notice"].replace("href=\"/", "href=\"" + BASE_PATH + "/")}</div>' if f.get("notice") else ""
    faq = f.get("faq", [])
    faq_html = ""
    if faq:
        faq_html = '<h2>자주 묻는 질문</h2><div class="faq">' + "".join(
            f"<details><summary>{esc(q)}</summary><p>{a}</p></details>" for q, a in faq) + "</div>"
    rel_html = ""
    if related:
        rel_html = f'<section class="related"><h2>함께 많이 찾는 양식</h2><ul class="cards">{cards(related)}</ul></section>'
    garts = [a for a in ARTICLES if f["slug"] in a.get("related", [])]
    if garts:
        rel_html = f'<section class="related"><h2>함께 읽으면 좋은 가이드</h2><ul class="cards">{cards(garts)}</ul></section>' + rel_html
    panel = (
        f'<p class="saved-note">아래 칸은 비워 두고 <b>빈 서식 인쇄</b>를 누른 뒤 손으로 써 주세요.</p>'
        if blank_only else
        f'<p class="saved-note" id="saved-note">입력 내용은 서버로 보내지 않고 이 브라우저에만 임시 저장됩니다.</p><div id="form-fields"></div>'
    )
    if blank_only:
        panel += '<div id="form-fields" hidden></div><span id="saved-note" hidden></span>'
    body = f"""
<div class="crumbs"><a href="{url('/')}">홈</a> › <a href="{url('/' + menu['id'] + '/')}">{esc(menu['title'])}</a></div>
<h1>{esc(f['h1'])}</h1>
<p class="lead">{esc(f['lead'])}</p>
{date_line(pub, mod)}
{notice}
<div class="form-layout">
  <section class="panel form-panel" aria-label="입력">
    <div class="actions">{buttons}</div>
    {panel}
  </section>
  <section aria-label="A4 미리보기">
    <div class="preview-wrap" id="preview-wrap"><div class="preview-scale" id="preview-scale"><div class="paper{(' ' + f['paper_class']) if f.get('paper_class') else (' theme-e' if menu['id'] == 'personal' else '')}" id="paper"></div></div></div>
  </section>
</div>
{AD}
<article class="article">
{f['guide']}
{faq_html}
{sources_html(f.get("sources", []))}
</article>
{rel_html}
{more_links(f, menus, skip=f.get("related", []))}
"""
    lds = [{
        "@context": "https://schema.org", "@type": "WebApplication", "name": f["h1"],
        "applicationCategory": "BusinessApplication", "operatingSystem": "Web",
        "offers": {"@type": "Offer", "price": "0", "priceCurrency": "KRW"},
        "url": SITE_URL + f["path"], "description": f["description"], "inLanguage": "ko",
        "datePublished": pub, "dateModified": mod,
        "publisher": {"@type": "Organization", "name": SITE_NAME, "url": SITE_URL + "/"}}]
    if faq:
        lds.append({"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": [
            {"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": re.sub("<[^>]+>", "", a)}} for q, a in faq]})
    scripts = ("<script>window.FORM=" + json.dumps(cfg, ensure_ascii=False).replace("</", "<\\/") + ";</script>"
               f'<script src="{asset("/assets/form.js")}"></script>')
    write(f["path"], layout(title=f["seo_title"], page_title=f'{f["seo_title"]} | {SITE_NAME}', description=f["description"],
                            path=f["path"], body=body, menus=menus, active=f["menu"], json_ld=lds, scripts=scripts))


def read_tools():
    """src/tools/<slug>/ = 양식이 아닌 도구 페이지 (page.json·body.html·guide.html)"""
    tools = []
    for d in sorted((SRC / "tools").iterdir()) if (SRC / "tools").exists() else []:
        if not (d / "page.json").exists():
            continue
        t = json.loads((d / "page.json").read_text(encoding="utf-8"))
        t["slug"] = d.name
        t["path"] = f"/{d.name}/"
        t["dir"] = d
        tools.append(t)
    return sorted(tools, key=lambda t: (t.get("order", 0), t["slug"]))


def tool_body(t):
    """활동지처럼 같은 화면을 쓰는 도구는 page.json의 act로 공용 본문(src/tools/_hwaldong-body.html)을 쓴다."""
    if "act" in t:
        return (SRC / "tools" / "_hwaldong-body.html").read_text(encoding="utf-8").replace("{{act}}", t["act"])
    return (t["dir"] / "body.html").read_text(encoding="utf-8")


def tool_page(t, menus):
    d = t["dir"]
    menu = next(m for m in menus if m["id"] == t["menu"])
    pub, mod = page_dates(d / "page.json", (SRC / "tools" / "_hwaldong-body.html") if "act" in t else (d / "body.html"), d / "guide.html", SRC / "assets" / t["js"])
    LASTMOD[t["path"]] = mod
    faq = t.get("faq", [])
    faq_html = ('<h2>자주 묻는 질문</h2><div class="faq">' + "".join(
        f"<details><summary>{esc(q)}</summary><p>{a}</p></details>" for q, a in faq) + "</div>") if faq else ""
    guide = (d / "guide.html").read_text(encoding="utf-8").replace('href="/', f'href="{BASE_PATH}/')
    body = f"""
<div class="crumbs"><a href="{url('/')}">홈</a> › <a href="{url('/' + menu['id'] + '/')}">{esc(menu['title'])}</a></div>
<h1>{esc(t['h1'])}</h1>
<p class="lead">{esc(t['lead'])}</p>
{date_line(pub, mod)}
{tool_body(t)}
{AD}
<article class="article">
{guide}
{faq_html}
</article>
{more_links(t, menus)}
"""
    lds = [{
        "@context": "https://schema.org", "@type": "WebApplication", "name": t["h1"],
        "applicationCategory": t.get("app_category", "UtilitiesApplication"), "operatingSystem": "Web",
        "offers": {"@type": "Offer", "price": "0", "priceCurrency": "KRW"},
        "url": SITE_URL + t["path"], "description": t["description"], "inLanguage": "ko",
        "datePublished": pub, "dateModified": mod,
        "publisher": {"@type": "Organization", "name": SITE_NAME, "url": SITE_URL + "/"}}]
    if faq:
        lds.append({"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": [
            {"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": re.sub("<[^>]+>", "", a)}} for q, a in faq]})
    scripts = "".join(f'<script src="{asset("/assets/vendor/" + v)}"></script>' for v in t.get("vendor", [])) + \
        f'<script src="{asset("/assets/" + t["js"])}"></script>'
    write(t["path"], layout(title=t["seo_title"], page_title=f'{t["seo_title"]} | {SITE_NAME}', description=t["description"],
                            path=t["path"], body=body, menus=menus, active=t["menu"], json_ld=lds, scripts=scripts))


def read_articles():
    """src/articles/<slug>/ = 서류 작성 가이드 글 (article.json·body.html), 주소는 /guide/<slug>/"""
    arts = []
    for d in sorted((SRC / "articles").iterdir()) if (SRC / "articles").exists() else []:
        if not (d / "article.json").exists():
            continue
        a = json.loads((d / "article.json").read_text(encoding="utf-8"))
        a["slug"] = d.name
        a["path"] = f"/guide/{d.name}/"
        a["menu"] = "guide"
        a["adir"] = d
        arts.append(a)
    return sorted(arts, key=lambda a: (a.get("order", 0), a["slug"]))


def article_page(a, listed, menus):
    d = a["adir"]
    pub, mod = page_dates(d / "article.json", d / "body.html")
    LASTMOD[a["path"]] = mod
    faq = a.get("faq", [])
    faq_html = ('<h2>자주 묻는 질문</h2><div class="faq">' + "".join(
        f"<details><summary>{esc(q)}</summary><p>{x}</p></details>" for q, x in faq) + "</div>") if faq else ""
    inner = (d / "body.html").read_text(encoding="utf-8").replace('href="/', f'href="{BASE_PATH}/')
    rel = [f for f in listed if f.get("slug") in a.get("related", [])]
    rel_html = f'<section class="related"><h2>이 글에 나온 양식</h2><ul class="cards">{cards(rel)}</ul></section>' if rel else ""
    others = [x for x in ARTICLES if x["path"] != a["path"]]
    other_html = ('<section class="more-links"><h2>다른 서류 작성 가이드</h2><ul class="link-list">' + "".join(
        f'<li><a href="{url(x["path"])}">{esc(x["title"])}</a></li>' for x in others) + '</ul>'
        + '<p class="menu-links"><b>양식 메뉴</b> ' + " · ".join(
        f'<a href="{url("/" + m["id"] + "/")}">{esc(m["title"])}</a>' for m in menus if m["id"] != "guide") + '</p></section>')
    body = f"""
<div class="crumbs"><a href="{url('/')}">홈</a> › <a href="{url('/guide/')}">서류 작성 가이드</a></div>
<h1>{esc(a['h1'])}</h1>
<p class="lead">{esc(a['lead'])}</p>
{date_line(pub, mod)}
{answer_box(a.get('answer'))}
<article class="article" style="margin-top:0">
{inner}
{AD}
{faq_html}
{sources_html(a.get("sources", []))}
</article>
{rel_html}
{other_html}
"""
    lds = [{"@context": "https://schema.org", "@type": "Article", "headline": a["h1"], "description": a["description"],
            **({"abstract": a["answer"]} if a.get("answer") else {}),
            "inLanguage": "ko", "datePublished": pub, "dateModified": mod, "mainEntityOfPage": SITE_URL + a["path"],
            "author": {"@type": "Organization", "name": SITE_NAME, "url": SITE_URL + "/"},
            "publisher": {"@type": "Organization", "name": SITE_NAME, "url": SITE_URL + "/"}}]
    if faq:
        lds.append({"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": [
            {"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": re.sub("<[^>]+>", "", x)}} for q, x in faq]})
    write(a["path"], layout(title=a["seo_title"], page_title=f'{a["seo_title"]} | {SITE_NAME}', description=a["description"],
                            path=a["path"], body=body, menus=menus, active="guide", json_ld=lds))


def answer_box(text):
    """글 맨 위 '핵심 답' 상자. AI 답변·검색 요약이 첫 문단을 가장 많이 인용하므로 답을 먼저 보여 준다."""
    if not text:
        return ""
    return f'<p class="answer"><span class="answer-tag">핵심 답</span> {esc(text)}</p>'


def org_ld():
    return {
        "@context": "https://schema.org", "@type": "Organization", "@id": SITE_URL + "/#org", "name": SITE_NAME,
        "url": SITE_URL + "/", "logo": SITE_URL + "/assets/icon-512.png", "email": CONTACT_EMAIL, "description": SITE_TAGLINE,
    }


# AI 검색·답변 서비스 크롤러. 모두 허용한다는 것을 이름으로 적어 둔다.
AI_BOTS = ["GPTBot", "OAI-SearchBot", "ChatGPT-User", "ClaudeBot", "Claude-SearchBot", "Claude-User",
           "PerplexityBot", "Perplexity-User", "Google-Extended", "Applebot-Extended", "Bingbot", "Yeti"]


def llms_txt(menus, listed):
    """AI가 사이트 구성을 한 번에 파악하도록 돕는 /llms.txt (llmstxt.org 형식)."""
    out = [f"# {SITE_NAME}", "", f"> {SITE_TAGLINE}. 사직서·근로계약서·차용증·위임장·견적서 같은 자주 쓰는 문서 양식을 회원가입·다운로드 없이 브라우저에서 바로 작성하고 A4로 인쇄·PDF 저장하는 무료 한국어 사이트입니다.", ""]
    out += [
        "- 각 양식 페이지에는 입력 칸, A4 미리보기, 칸별 작성법, 자주 묻는 질문, 확인한 법령 출처(국가법령정보센터)가 함께 있습니다.",
        "- 입력한 내용은 서버로 보내지 않고 이용자 브라우저에만 저장됩니다. 특정 상품·업체를 추천하지 않으며, 개별 사건의 법률 판단은 하지 않습니다.",
        f"- 인용할 때는 해당 페이지 주소를 출처로 남겨 주세요. 오류 제보: {CONTACT_EMAIL}",
        "",
    ]
    for m in menus:
        fs = [f for f in listed if f["menu"] == m["id"]]
        if not fs:
            continue
        out += [f"## {m['title']}", ""]
        out += [f"- [{f.get('seo_title') or f['h1']}]({SITE_URL}{f['path']}): {f.get('answer') or f.get('lead') or f['description']}" for f in fs]
        out.append("")
    out += ["## 사이트 정보", "", f"- [사이트 소개]({SITE_URL}/about/): 양식을 만드는 기준, 업데이트 기록", f"- [이용 안내]({SITE_URL}/terms/)", f"- [문의]({SITE_URL}/contact/)", ""]
    return "\n".join(out)


def static_page(path, title, description, inner, menus, noindex=False, json_ld=None):
    write(path, layout(title=title, description=description, path=path, menus=menus, noindex=noindex, json_ld=json_ld,
                       body=f'<article class="article" style="margin-top:0"><h1 style="margin-top:20px">{esc(title)}</h1>{inner}</article>'))


def main():
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir()
    shutil.copytree(SRC / "assets", OUT / "assets")
    shutil.copy(SRC / "assets" / "favicon.ico", OUT / "favicon.ico")  # 검색엔진이 찾는 기본 위치
    (OUT / ".nojekyll").write_text("")
    # 검색엔진 인증 파일처럼 사이트 루트에 그대로 둘 파일 (IndexNow 키 등)
    for f in (SRC / "root").glob("*"):
        shutil.copy(f, OUT / f.name)
    menus = json.loads((SRC / "menus.json").read_text(encoding="utf-8"))
    forms = read_forms()
    ARTICLES[:] = read_articles()

    tools = read_tools()
    ALL_ITEMS[:] = [t for t in tools if t["menu"] != "guide"] + forms
    ALL_ITEMS.sort(key=lambda x: (0 if "dir" in x else 1))   # 도구는 메뉴 맨 앞
    for f in forms:
        form_page(f, forms, menus)
    for t in tools:
        tool_page(t, menus)
    listed = forms + tools   # 메뉴·홈 카드에는 도구도 함께 (도구는 메뉴 맨 앞)
    articles = ARTICLES
    for a in articles:
        article_page(a, listed, menus)
    listed = listed + articles

    # 메뉴 페이지
    for m in menus:
        fs = [f for f in listed if f["menu"] == m["id"]]
        fs = [f for f in fs if "dir" in f] + [f for f in fs if "dir" not in f]
        LASTMOD[f"/{m['id']}/"] = max([LASTMOD[f["path"]] for f in fs], default=UPDATED)
        body = f"""<div class="crumbs"><a href="{url('/')}">홈</a></div>
<h1>{esc(m.get('h1', m['title'] + ' 양식'))}</h1>
<p class="lead">{esc(m.get('lead', m['card'] + '. 칸만 채우면 A4 한 장으로 완성되고, 바로 인쇄하거나 PDF로 저장할 수 있어요.'))}</p>
<ul class="cards">{cards(fs)}</ul>
{'<article class="article">' + m['intro'].replace('href="/', 'href="' + BASE_PATH + '/') + '</article>' if m.get('intro') else ''}"""
        write(f"/{m['id']}/", layout(title=m.get("page_title", f"{m['title']} 양식 모음"), description=m.get("description", f"{m['card']} 무료 양식. 회원가입·다운로드 없이 칸만 채우면 바로 인쇄·PDF 저장."),
                                     path=f"/{m['id']}/", body=body, menus=menus, active=m["id"]))

    # 홈
    blocks = ""
    HOME_FIRST = ["personal", "approval", "senior"]   # 홈에서 위에 둘 묶음 순서 (메뉴 순서는 그대로)
    for m in sorted(menus, key=lambda m: HOME_FIRST.index(m["id"]) if m["id"] in HOME_FIRST else len(HOME_FIRST)):
        fs = [f for f in listed if f["menu"] == m["id"]]
        fs = [f for f in fs if "dir" in f] + [f for f in fs if "dir" not in f]
        blocks += f'<section class="section-block"><h2><a href="{url("/" + m["id"] + "/")}" style="color:inherit;text-decoration:none">{esc(m["title"])}</a></h2><ul class="cards">{cards(fs)}</ul></section>'
    home = f"""<section class="hero">
<h1>필요한 양식, 칸만 채우면 바로 완성</h1>
<p class="lead" style="margin:0">사직서·차용증·위임장·견적서 같은 자주 쓰는 문서를 브라우저에서 바로 작성하고 A4로 인쇄하거나 PDF로 저장하세요.</p>
<div class="badges"><span>회원가입 없음</span><span>파일 다운로드 없음</span><span>입력 내용 서버 저장 안 함</span><span>합계·한글 금액 자동</span></div>
<input class="search" id="q" type="search" placeholder="어떤 양식을 찾으세요? 예: 사직서, 견적서" aria-label="양식 검색">
</section>
{blocks}
{AD}"""
    write("/", layout(title=SITE_NAME, page_title=f"{SITE_NAME} - {SITE_TAGLINE}",
                      description="사직서, 차용증, 위임장, 재직증명서, 견적서, 거래명세서 등 자주 쓰는 문서 양식을 회원가입·다운로드 없이 바로 작성하고 인쇄·PDF 저장하는 무료 사이트.",
                      path="/", body=home, menus=menus, scripts=f'<script src="{asset("/assets/home.js")}"></script>',
                      json_ld=[{"@context": "https://schema.org", "@type": "WebSite", "@id": SITE_URL + "/#site", "name": SITE_NAME,
                                "url": SITE_URL + "/", "inLanguage": "ko", "description": SITE_TAGLINE, "publisher": {"@id": SITE_URL + "/#org"}},
                               org_ld()]))

    # 안내 페이지
    static_page("/about/", "사이트 소개", f"{SITE_NAME} 소개 — 만든 이유, 양식을 만드는 기준, 업데이트 기록", f"""
<p>{esc(SITE_NAME)}은 자주 쓰는 문서 양식을 <b>회원가입이나 파일 다운로드 없이</b> 브라우저에서 바로 작성하고 A4로 인쇄할 수 있게 만든 무료 사이트입니다. 이름처럼 서류를 쓸 때 옆에 펴 두고 보는 '컨닝페이퍼'가 되는 것을 목표로 합니다.</p>
<h2>왜 만들었나요</h2>
<p>사직서나 위임장 하나를 쓰려고 검색하면 한글(HWP)이나 워드 파일을 내려받아야 하고, 휴대폰에서는 파일을 열기도 어려운 경우가 많습니다. 내려받은 양식도 어떤 칸에 무엇을 써야 하는지 설명이 없어 다시 검색하게 됩니다. {esc(SITE_NAME)}은 <b>칸을 채우는 화면, A4 미리보기, 칸별 작성법</b>을 한 페이지에 모아 이 과정을 한 번에 끝낼 수 있게 했습니다.</p>
<h2>무엇을 할 수 있나요</h2>
<ul>
<li><b><a href="{url('/hr/')}">회사·인사 서류</a></b>: 사직서, 근로계약서(연봉·알바), 재직·경력증명서, 경위서·시말서, 인수인계서</li>
<li><b><a href="{url('/proxy/')}">약속·확인 서류</a></b>: 차용증, 위임장(일반·회사용·인감증명서), 합의서, 각서, 사실확인서, 내용증명</li>
<li><b><a href="{url('/trade/')}">거래 서류</a></b>: 견적서, 발주서, 거래명세서, 영수증 — 합계와 한글 금액(일금 ○○원정) 자동 계산</li>
<li><b><a href="{url('/approval/')}">결재·보고 서류</a></b>: 품의서, 지출결의서, 회의록, 업무일지, 영수증·사진 A4 붙이기</li>
<li><b><a href="{url('/resume/')}">이력서</a></b>: 이력서, 알바 이력서, 경력기술서</li>
<li><b><a href="{url('/personal/')}">개인·생활 양식</a></b>: 달력, 플래너, 습관 체크표, 가계부 정리, 명절 준비 양식</li>
<li><b><a href="{url('/senior/')}">어르신 두뇌 활동지</a></b>: 큰 글씨 계산, 숫자 잇기, 글자 찾기 등 매번 새로 만들어지는 활동지</li>
<li><b><a href="{url('/guide/')}">서류 작성 가이드</a></b>: 어떤 서류를 언제, 어떤 순서로 쓰는지 정리한 글</li>
</ul>
<h2>양식을 만드는 기준</h2>
<ol>
<li><b>일반적으로 쓰이는 칸을 빠짐없이</b> — 같은 이름의 서류에 보통 들어가는 항목을 모아 칸을 구성하고, 칸마다 무엇을 써야 하는지 예시와 설명을 붙입니다.</li>
<li><b>법령에 정해진 서식은 원문대로</b> — 인감증명서 위임장처럼 법령에 서식이 정해진 경우에는 국가법령정보센터의 원문 서식을 옮기고, 직접 손으로 써야 하는 서식은 입력 기능 없이 빈 서식만 제공합니다.</li>
<li><b>확인한 내용만 적기</b> — 작성법에 법령 내용을 적을 때는 국가법령정보센터에서 조문을 확인하고 페이지 아래 '관련 공식 자료'에 출처를 남깁니다. 확인하지 못한 금액이나 기준은 적지 않습니다.</li>
<li><b>A4 한 장에 맞추기</b> — 모든 양식을 실제로 PDF로 인쇄해 A4 한 장(여러 주를 뽑는 플래너는 예외)에 들어가는지 확인한 뒤 올립니다.</li>
</ol>
<h2>하지 않는 것</h2>
<ul>
<li>입력한 내용을 서버로 보내거나 저장하지 않습니다. 입력 내용은 쓰는 브라우저에만 임시로 남습니다.</li>
<li>특정 상품·업체를 추천하거나 광고성 링크를 넣지 않습니다.</li>
<li>개별 사건에 대한 법률·노무 판단을 하지 않습니다. 분쟁이 있으면 대한법률구조공단(132), 고용노동부 상담센터(1350) 같은 공공 상담 창구를 안내합니다.</li>
</ul>
<h2>누가 운영하나요</h2>
<p>{esc(SITE_NAME)}은 회사·생활 서류를 자주 쓰는 사람의 눈높이로 개인이 운영합니다. 특정 기업·기관과 제휴하지 않으며, 문의는 <a href="mailto:{esc(CONTACT_EMAIL)}">{esc(CONTACT_EMAIL)}</a>로 받습니다. 서류 작성 가이드는 글 맨 위 '핵심 답'에 결론을 먼저 적고, 법령 내용은 조문 번호와 원문 링크를 함께 남깁니다.</p>
<h2>인용과 출처 표기</h2>
<p>작성법과 가이드의 일부는 블로그, 커뮤니티, AI 답변 등에서 인용해도 됩니다. 인용할 때는 사이트 이름과 해당 페이지 주소를 출처로 남겨 주세요. 전체 양식·가이드 목록은 <a href="{url('/llms.txt')}">llms.txt</a>에서 한 번에 볼 수 있습니다.</p>
<h2>최근 업데이트</h2>
<ul>
<li>2026년 12월: 가이드 글 4편 추가(근로계약서 필수 항목, 사직서 제출 시기, 연차 신청, 재직·경력증명서 요청), 이용 안내·개인정보처리방침 보강</li>
<li>2026년 11월: 서류 작성 가이드 메뉴 신설, 내용증명 양식 추가, 개인·생활 양식 디자인 변경</li>
<li>2026년 11월: 설 명절 양식(세뱃돈 기록표·장보기 목록·차례 준비 체크리스트), 2027 달력·주간 플래너·새해 계획표 추가</li>
<li>2026년 11월: 어르신 두뇌 활동지 13종, 카드내역 가계부 정리·영수증 사진 A4 붙이기 도구 추가</li>
<li>2026년 11월: 사이트 공개 (사직서·차용증·위임장·견적서 등 13종으로 시작)</li>
</ul>
<h2>오류 제보·양식 요청</h2>
<p>칸이 잘못됐거나 인쇄가 어긋나는 양식, 새로 있었으면 하는 양식이 있으면 <a href="{url('/contact/')}">문의</a> 페이지의 메일로 알려 주세요. 확인되는 대로 고치고 위 업데이트 기록에 남기겠습니다.</p>
<p class="small">양식과 작성법은 일반적인 참고용입니다. 회사·기관에 정해진 양식이 있으면 그 양식을 우선 사용해 주세요.</p>
""", menus, json_ld=[{"@context": "https://schema.org", "@type": "AboutPage", "name": "사이트 소개", "url": SITE_URL + "/about/",
                     "inLanguage": "ko", "about": {"@id": SITE_URL + "/#org"}}, org_ld()])
    static_page("/terms/", "이용 안내", "양식 이용 안내와 책임의 한계", f"""
<p>{esc(SITE_NAME)}(이하 '사이트')는 회사 업무, 개인 생활, 거래·계약에 자주 쓰는 문서를 A4 한 장으로 바로 만들 수 있게 돕는 무료 양식 사이트입니다. 회원 가입 없이 누구나 쓸 수 있으며, 이용하는 동안 아래 내용을 함께 확인해 주세요.</p>
<h2>1. 무료 이용과 저작권</h2>
<p>모든 양식과 작성법, 가이드 글은 무료로 쓸 수 있습니다. 양식에 내용을 채워 인쇄하거나 PDF로 저장한 문서는 이용자가 개인·업무 용도로 자유롭게 제출·보관·배포할 수 있습니다.</p>
<p>다만 사이트의 글(작성법·가이드·자주 묻는 질문)과 디자인, 화면 구성을 통째로 복사해 다른 웹사이트·블로그·판매용 자료에 올리는 것은 삼가 주세요. 일부를 인용할 때는 출처(사이트 이름과 주소)를 밝혀 주시면 됩니다.</p>
<h2>2. 양식의 성격</h2>
<p>이 사이트의 양식과 작성법, 자주 묻는 질문은 일반적으로 쓰이는 형식을 정리한 참고 자료입니다. 특정 상황에서의 법적 효력이나 유불리를 보장하지 않습니다. 같은 이름의 문서라도 회사·업종·지역마다 요구하는 항목이 다를 수 있으니, 제출처의 안내를 먼저 확인해 주세요.</p>
<h2>3. 정해진 양식이 있는 경우</h2>
<p>회사·관공서·금융기관 등이 별도 서식을 정해 둔 경우에는 그 서식을 써야 합니다. 예를 들어 인감증명서 발급 위임장은 법령에 정해진 서식이 있고 위임자가 직접 손으로 써야 합니다. 이 사이트의 양식은 정해진 서식이 없을 때 쓰는 일반 양식입니다.</p>
<h2>4. 법령 내용의 기준일</h2>
<p>가이드 글과 작성법에서 법령을 소개할 때는 국가법령정보센터에서 확인한 조문을 바탕으로 쓰고, 글마다 확인한 날짜와 원문 링크를 남깁니다. 법령은 개정될 수 있으므로 중요한 결정을 하기 전에는 원문 링크에서 현재 조문을 다시 확인해 주세요. 개정 사실을 알게 되면 글을 고치고 날짜를 바꿉니다.</p>
<h2>5. 계산 기능</h2>
<p>합계·부가세·상환 일정 등 자동 계산은 입력값을 단순 계산한 결과입니다. 원 단위 미만 반올림 방식 등은 실제 거래 관행과 다를 수 있으니 최종 금액은 직접 확인해 주세요.</p>
<h2>6. 도구 기능(가계부 정리, 사진 붙이기 등)</h2>
<p>카드내역 가계부 정리, 영수증 사진 A4 붙이기 같은 도구는 이용자가 고른 파일을 이용자 기기의 브라우저 안에서만 처리합니다. 파일은 사이트 서버로 올라가지 않습니다. 처리 결과가 원본과 다를 수 있으니 중요한 금액은 원본과 대조해 주세요.</p>
<h2>7. 법률 문제</h2>
<p>금전 거래, 퇴사, 징계, 임대차 등으로 분쟁이 생겼거나 생길 우려가 있으면 혼자 판단하지 말고 대한법률구조공단(국번 없이 132) 등 전문 기관의 상담을 받으세요. 근로 관련 문제는 고용노동부 고객상담센터(국번 없이 1350)에서도 안내받을 수 있습니다.</p>
<h2>8. 광고</h2>
<p>사이트는 운영비를 마련하기 위해 광고를 게재할 수 있습니다. 광고는 사이트 운영자가 고른 것이 아니며, 광고 속 상품·서비스를 사이트가 추천하거나 보증하지 않습니다.</p>
<h2>9. 책임의 한계</h2>
<p>사이트는 양식과 정보가 정확하도록 노력하지만, 이용자가 양식이나 정보를 사용해 생긴 결과에 대해 법적 책임을 지지 않습니다. 잘못된 내용을 발견하면 <a href="{url('/contact/')}">문의</a> 페이지의 메일로 알려 주세요. 확인되는 대로 고치겠습니다.</p>
<h2>10. 안내의 변경</h2>
<p>이 안내는 서비스 내용이 바뀌면 고칠 수 있으며, 고친 내용은 이 페이지에 바로 반영합니다.</p>
<p class="small">최종 수정: 2026-12-01</p>""", menus)
    static_page("/privacy/", "개인정보처리방침", "개인정보처리방침", f"""
<p>{esc(SITE_NAME)}(이하 '사이트')은 이용자의 개인정보를 수집하지 않는 것을 원칙으로 합니다. 회원 가입, 로그인, 댓글 기능이 없으며, 양식에 입력한 내용도 사이트가 받아 보관하지 않습니다. 아래는 사이트를 이용할 때 정보가 어떻게 다뤄지는지 정리한 내용입니다.</p>
<h2>1. 수집하는 개인정보</h2>
<p>사이트는 이름, 연락처, 주소 등 개인정보를 직접 수집하지 않습니다. 이용자가 문의 메일을 보내는 경우에만 메일 주소와 메일에 적은 내용을 받게 되며, 이는 답장과 오류 수정에만 쓰고 다른 목적으로 쓰거나 제3자에게 제공하지 않습니다. 문의 메일은 처리가 끝난 뒤 1년 안에 삭제합니다.</p>
<h2>2. 양식에 입력한 내용</h2>
<p>양식에 입력한 이름, 주소, 금액 등은 서버로 전송되지 않습니다. 다시 방문했을 때 이어서 쓸 수 있도록 이용자 기기의 브라우저 저장소(localStorage)에만 저장되며, 각 양식의 [입력 지우기] 버튼이나 브라우저의 사이트 데이터 삭제로 언제든 지울 수 있습니다. 공용 PC에서는 사용 후 꼭 [입력 지우기]를 눌러 주세요.</p>
<h2>3. 도구에서 고른 파일</h2>
<p>카드내역 가계부 정리, 영수증 사진 A4 붙이기 같은 도구에서 고른 엑셀·CSV·사진 파일은 이용자 브라우저 안에서만 읽고 처리합니다. 파일과 그 내용은 사이트 서버나 다른 곳으로 전송되지 않으며, 페이지를 닫으면 사라집니다.</p>
<h2>4. 광고와 쿠키</h2>
<p>사이트는 Google 애드센스 광고를 게재할 수 있습니다. Google 등 제3자 광고 사업자는 쿠키를 사용하여 이용자가 이 사이트나 다른 웹사이트를 방문한 기록을 바탕으로 광고를 제공할 수 있습니다. Google은 광고 쿠키를 사용해 이용자에게 맞는 광고를 보여 주며, 쿠키에는 이름·연락처 같은 정보가 담기지 않습니다.</p>
<ul>
<li>맞춤 광고는 <a href="https://adssettings.google.com" rel="noopener">Google 광고 설정</a>에서 끌 수 있습니다.</li>
<li>Google이 광고 쿠키를 어떻게 쓰는지는 <a href="https://policies.google.com/technologies/ads?hl=ko" rel="noopener">Google 광고 정책</a>에서 볼 수 있습니다.</li>
<li>브라우저 설정에서 쿠키를 차단하거나 지울 수도 있습니다. 이 경우에도 양식 작성과 인쇄는 그대로 쓸 수 있습니다.</li>
</ul>
<h2>5. 방문 통계</h2>
<p>사이트는 별도의 방문자 분석 도구를 설치하지 않았습니다. 검색엔진(구글 서치 콘솔, 네이버 서치어드바이저)이 제공하는 검색어·노출 수 같은 합계 통계만 보며, 이를 통해 개인을 식별하지 않습니다.</p>
<h2>6. 사이트 호스팅</h2>
<p>사이트는 GitHub Pages로 제공됩니다. 페이지를 불러오는 과정에서 호스팅 업체가 접속 IP 등 기술 기록을 남길 수 있으며, 이는 해당 업체의 개인정보 처리방침을 따릅니다. 글꼴은 Google Fonts에서 불러오므로 같은 방식의 기술 기록이 Google에 남을 수 있습니다. 사이트 운영자는 이 기록을 받아 보지 않습니다.</p>
<h2>7. 만 14세 미만 아동</h2>
<p>사이트는 아동의 개인정보도 수집하지 않습니다. 용돈기입장 등 어린이가 쓰는 양식도 입력 내용이 이용자 기기에만 저장됩니다.</p>
<h2>8. 방침의 변경</h2>
<p>이 방침은 서비스 내용이나 관련 법령이 바뀌면 고칠 수 있으며, 고친 내용은 이 페이지에 바로 반영합니다.</p>
<h2>9. 문의</h2>
<p>개인정보 관련 문의: {esc(CONTACT_EMAIL)}</p>
<p>시행일: {PRIVACY_FROM}<br>최종 수정: 2026-12-01</p>""", menus)
    static_page("/contact/", "문의", "양식컨닝 문의하기 — 오류 제보, 양식 요청", f"""
<p>양식 오류 제보, 추가해 줬으면 하는 양식, 사이트 이용 중 불편한 점은 아래 메일로 보내 주세요.</p>
<p><a href="mailto:{esc(CONTACT_EMAIL)}">{esc(CONTACT_EMAIL)}</a></p>
<h2>이런 내용을 보내 주시면 빨리 고칠 수 있어요</h2>
<ul>
<li><b>오류 제보</b>: 양식 이름, 어떤 칸에서 무엇이 잘못됐는지, 쓰신 기기(PC·휴대폰)와 브라우저(크롬·사파리 등). 가능하면 화면 캡처를 함께 보내 주세요.</li>
<li><b>인쇄 문제</b>: 몇 장으로 나오는지, 어느 부분이 잘리는지, 인쇄 창의 용지·배율 설정. 먼저 <a href="{url('/guide/a4-inswae-pdf/')}">A4 인쇄·PDF 저장 요령</a>을 확인해 보세요.</li>
<li><b>양식 요청</b>: 필요한 양식 이름과 어디에 내는 서류인지 알려 주시면 일반적으로 쓰이는 칸을 조사해 추가를 검토합니다.</li>
</ul>
<h2>답변이 어려운 문의</h2>
<p>개별 사건에 대한 법률·노무 상담, 특정 서류의 효력 판단은 답변드리기 어렵습니다. 대한법률구조공단(국번 없이 132), 고용노동부 상담센터(국번 없이 1350) 같은 공공 상담 창구를 이용해 주세요.</p>
<p>메일에 적어 주신 내용은 답변과 사이트 개선에만 쓰고, 다른 곳에 공개하거나 넘기지 않습니다.</p>""", menus)
    write("/404.html", layout(title="페이지를 찾을 수 없어요", description="페이지를 찾을 수 없습니다", path="/404.html", menus=menus, noindex=True,
                             body=f'<h1>페이지를 찾을 수 없어요</h1><p><a href="{url("/")}">홈으로 가서 양식 찾기</a></p>'))

    # sitemap / robots / CNAME / ads.txt
    paths = ["/"] + [f"/{m['id']}/" for m in menus] + [f["path"] for f in listed] + ["/about/", "/terms/", "/privacy/", "/contact/"]
    sm = "".join(f"<url><loc>{esc(SITE_URL + p)}</loc><lastmod>{LASTMOD.get(p, max(LASTMOD.values(), default=UPDATED))}</lastmod></url>" for p in paths)
    (OUT / "sitemap.xml").write_text(f'<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{sm}</urlset>\n', encoding="utf-8")
    items = "".join(
        f"<item><title>{esc(f['seo_title'])}</title><link>{esc(SITE_URL + f['path'])}</link>"
        f"<guid>{esc(SITE_URL + f['path'])}</guid><description>{esc(f['description'])}</description></item>"
        for f in forms)
    (OUT / "rss.xml").write_text(
        f'<?xml version="1.0" encoding="UTF-8"?>\n<rss version="2.0"><channel><title>{esc(SITE_NAME)}</title>'
        f"<link>{esc(SITE_URL)}/</link><description>{esc(SITE_TAGLINE)}</description><language>ko</language>"
        f"{items}</channel></rss>\n", encoding="utf-8")
    save_dates()
    robots = "".join(f"User-agent: {b}\n" for b in AI_BOTS) + "Allow: /\n\nUser-agent: *\nAllow: /\n\n"
    robots += f"Sitemap: {SITE_URL}/sitemap.xml\n"
    (OUT / "llms.txt").write_text(llms_txt(menus, listed), encoding="utf-8")
    if DAUM_VERIFICATION:
        robots += f"\n{DAUM_VERIFICATION}\n"
    (OUT / "robots.txt").write_text(robots, encoding="utf-8")
    if CUSTOM_DOMAIN:
        (OUT / "CNAME").write_text(CUSTOM_DOMAIN + "\n")
    if ADSENSE_CLIENT:
        (OUT / "ads.txt").write_text(f"google.com, {ADSENSE_CLIENT.replace('ca-', '')}, DIRECT, f08c47fec0942fa0\n")
    print(f"built {len(forms)} forms, {len(paths)} pages → {OUT}")


if __name__ == "__main__":
    main()
