#!/usr/bin/env python3
"""valuelens.kr 매일 동기화 보조 스크립트.

사용법
  python3 _ops/sync.py list            # 기준선 이후 새 글 목록(JSON)
  python3 _ops/sync.py body LOGNO      # 글 본문 텍스트
  python3 _ops/sync.py find 키워드...    # 전체 글에서 제목 검색 (종목 과거 글 모으기)
  python3 _ops/sync.py sitemap URL...   # sitemap.xml에 주소 추가 또는 lastmod를 오늘로 갱신
  python3 _ops/sync.py indexnow URL...  # IndexNow(빙, 네이버 등)에 변경 주소 통보
  python3 _ops/sync.py done LOGNO...    # 처리 완료 표시 (state.json)
  python3 _ops/sync.py lists           # 강의, 모의펀드, ETF, 리포트 브리핑 목록 페이지 재생성 (/lecture/, /fund/, /etf/, /brief/)
  python3 _ops/sync.py llms            # llms.txt를 종목 페이지 목록으로 재생성 (auto.py 실행 때 자동)
  python3 _ops/sync.py nav             # 모든 공개 페이지의 상단 메뉴를 NAV_ITEMS 기준으로 맞춤 (auto.py 실행 때 자동)
  python3 _ops/sync.py author          # 종목 페이지 구조화 데이터의 글쓴이에 채널 주소(sameAs)를 넣음 (auto.py 실행 때 자동)
  python3 _ops/sync.py lint            # 종목 페이지 head 중복, canonical, 사이트맵 없는 주소 점검
"""
import datetime as dt, html, json, os, re, sys, urllib.parse, urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STATE = os.path.join(ROOT, "_ops", "state.json")
KST = dt.timezone(dt.timedelta(hours=9))
BLOG = "journk"
CATS = {"14": "종목분석", "13": "ETF", "18": "주린이 강의", "19": "모의펀드", "25": "증권사 리포트 브리핑"}


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (valuelens-sync)"})
    return urllib.request.urlopen(req, timeout=30).read().decode("utf-8", "replace")


def load_state():
    with open(STATE, encoding="utf-8") as f:
        return json.load(f)


def save_state(s):
    with open(STATE, "w", encoding="utf-8") as f:
        json.dump(s, f, ensure_ascii=False, indent=1)
        f.write("\n")


def abs_date(s):
    """'3시간 전', '2026. 11. 22.' 같은 표기를 YYYY-MM-DD로 바꿈."""
    now = dt.datetime.now(KST)
    m = re.match(r"(\d+)\s*(분|시간)\s*전", s)
    if m:
        n = int(m.group(1))
        d = now - (dt.timedelta(minutes=n) if m.group(2) == "분" else dt.timedelta(hours=n))
        return d.strftime("%Y-%m-%d")
    m = re.match(r"(\d{4})\.\s*(\d+)\.\s*(\d+)", s)
    if m:
        return "%s-%02d-%02d" % (m.group(1), int(m.group(2)), int(m.group(3)))
    return s


def all_posts(stop_below=None):
    out, seen, page = [], set(), 1
    while page <= 60:
        t = get(f"https://blog.naver.com/PostTitleListAsync.naver?blogId={BLOG}&currentPage={page}&categoryNo=0&countPerPage=30")
        pl = json.loads(t.replace("\\'", "'"))["postList"]
        new = [p for p in pl if p["logNo"] not in seen]
        if not new:
            break
        for p in new:
            seen.add(p["logNo"])
            out.append({
                "logNo": p["logNo"],
                "date": abs_date(p["addDate"]),
                "category": p.get("categoryNo"),
                "categoryName": CATS.get(str(p.get("categoryNo")), "기타"),
                "title": urllib.parse.unquote_plus(p["title"]),
                "url": f"https://blog.naver.com/{BLOG}/{p['logNo']}",
            })
        if stop_below and int(new[-1]["logNo"]) <= int(stop_below):
            break
        page += 1
    return out


def site_has(logno):
    for dp, dn, fn in os.walk(ROOT):
        if "/.git" in dp or "/_ops" in dp:
            continue
        for f in fn:
            if f.endswith(".html"):
                with open(os.path.join(dp, f), encoding="utf-8") as fh:
                    if logno in fh.read():
                        return True
    return False


def body(logno):
    t = get(f"https://blog.naver.com/PostView.naver?blogId={BLOG}&logNo={logno}&redirect=Dlog&widgetTypeCall=true&directAccess=false")
    i = t.find("se-main-container")
    t = t[i:] if i >= 0 else t
    j = t.find("post_footer_contents")
    t = t[:j] if j > 0 else t
    t = re.sub(r"<script.*?</script>|<style.*?</style>", "", t, flags=re.S)
    t = html.unescape(re.sub(r"<[^>]+>", "\n", t))
    lines = [l.strip() for l in t.split("\n")]
    return "\n".join(l for l in lines if l and l != "​" and not l.startswith("se-main-container"))


def sitemap(urls):
    p = os.path.join(ROOT, "sitemap.xml")
    s = open(p, encoding="utf-8").read()
    today = dt.datetime.now(KST).strftime("%Y-%m-%d")
    for u in urls:
        if not os.path.exists(local_path(u.replace("https://valuelens.kr/", "", 1))):
            print("sitemap 건너뜀(파일 없음):", u)
            continue
        pat = re.compile(r"(<loc>" + re.escape(u) + r"</loc>\s*<lastmod>)[^<]*(</lastmod>)")
        if pat.search(s):
            s = pat.sub(r"\g<1>" + today + r"\g<2>", s)
        else:
            s = s.replace("</urlset>", f"  <url>\n    <loc>{u}</loc>\n    <lastmod>{today}</lastmod>\n  </url>\n</urlset>")
    open(p, "w", encoding="utf-8").write(s)
    print("sitemap 갱신:", today, len(urls), "개")


def indexnow(urls):
    key = load_state()["indexnow_key"]
    data = json.dumps({"host": "valuelens.kr", "key": key,
                       "keyLocation": f"https://valuelens.kr/{key}.txt", "urlList": urls}).encode()
    req = urllib.request.Request("https://api.indexnow.org/indexnow", data=data,
                                 headers={"Content-Type": "application/json; charset=utf-8"})
    try:
        r = urllib.request.urlopen(req, timeout=30)
        print("IndexNow 응답", r.status)
    except urllib.error.HTTPError as e:
        print("IndexNow 응답", e.code, e.read()[:200])


SECTIONS = {
    "lecture": {"cat": "18", "name": "주식투자 강의", "title": "주린이 주식투자 강의 목록",
                "desc": "가치투자자 프레디의 주린이 주식투자 강의와 특강 전체 목록. 각 강의는 네이버 블로그 원문에서 읽을 수 있습니다.",
                "meta": "주식을 처음 시작하는 분을 위한 강의 목록입니다. PER과 PBR, 재무제표 읽기, DCF와 S-RIM으로 적정주가 구하기, 배당과 ETF, 손절 기준까지 1강부터 차례로 따라올 수 있게 정리했습니다.",  # meta description, og:description 전용 (JSON-LD는 desc 유지)
                "intro": "주식을 처음 시작하는 분을 위한 강의와 특강을 최근 순으로 모았습니다. 제목을 누르면 네이버 블로그 원문으로 이동합니다."},
    "fund": {"cat": "19", "name": "모의투자", "title": "모의펀드 「프레디 가치망원경 1호」 운용보고 목록",
             "desc": "1억원 모의펀드 「프레디 가치망원경 1호」의 주간 운용보고와 매매보고서 전체 목록. 원문은 네이버 블로그에서 읽을 수 있습니다.",
             "meta": "2026년 10월 1억원으로 시작한 모의펀드 「프레디 가치망원경 1호」의 주간 운용보고와 매매보고서 목록입니다. 매주 기준가와 주간 수익률, 종목 편입과 매도, 분할매수 내역, 투자위원회 회의록과 운용 원칙을 기록합니다.",  # meta description, og:description 전용 (JSON-LD는 desc 유지)
             "intro": "1억원으로 시작한 모의펀드 「프레디 가치망원경 1호」의 운용보고와 매매보고서를 최근 순으로 모았습니다. 제목을 누르면 네이버 블로그 원문으로 이동합니다."},
    "etf": {"cat": "13", "name": "ETF 투자", "title": "ETF 투자 글 목록",
            "desc": "가치투자자 프레디의 ETF 분석과 투자 이야기 전체 목록. 원문은 네이버 블로그에서 읽을 수 있습니다.",
            "meta": "ETF 입문자와 IRP, 퇴직연금 계좌를 굴리는 분을 위한 글 목록입니다. 나스닥100과 S&P500 장기 비교, TDF와 IRP 장기투자, 중국 반도체 ETF 분석, 액티브 ETF 수수료, 퇴직연금 ETF 모의투자 기록을 모았습니다.",  # meta description, og:description 전용 (JSON-LD는 desc 유지)
            "intro": "여러 종목을 한 바구니에 담는 ETF를 분석한 글을 최근 순으로 모았습니다. 제목을 누르면 네이버 블로그 원문으로 이동합니다."},
    "brief": {"cat": "25", "name": "증권사 리포트 브리핑", "title": "증권사 리포트 브리핑 목록",
              "desc": "그날 나온 증권사 리포트를 가치투자자 프레디가 요약하고 정리한 「증권사 리포트 브리핑」 전체 목록. 원문은 네이버 블로그에서 읽을 수 있습니다.",
              "meta": "그날 나온 증권사 리포트를 읽고 시장 전망, 금리와 환율, 섹터 흐름, 눈에 띈 종목을 요약한 「증권사 리포트 브리핑」 목록입니다. 매일 쓰는 종합 브리핑과 리포트 한 편을 깊이 읽은 글이 함께 있습니다.",  # meta description, og:description 전용 (JSON-LD는 desc 유지)
              "intro": "그날 나온 증권사 리포트를 읽고 시장 전망, 금리와 환율, 섹터, 눈에 띈 종목을 요약한 브리핑을 최근 순으로 모았습니다. 리포트 원문은 싣지 않고 출처만 밝힙니다. 제목을 누르면 네이버 블로그 원문으로 이동합니다."},
}


# 방문 통계: 구글 애널리틱스(GA4). 모든 공개 HTML의 <head> 바로 다음에 넣음
GA_ID = "G-N4J28VDQ0Z"
GA_TAG = f"""<script async src="https://www.googletagmanager.com/gtag/js?id={GA_ID}"></script>
<script>window.dataLayer=window.dataLayer||[];function gtag(){{dataLayer.push(arguments);}}gtag('js',new Date());gtag('config','{GA_ID}');</script>"""


def ensure_ga():
    """GA 태그가 없는 공개 HTML에 태그를 넣음. 바꾼 파일 목록을 돌려줌 (새 페이지가 태그 없이 만들어져도 자동으로 보완)."""
    changed = []
    for d, dirs, files in os.walk(ROOT):
        dirs[:] = [x for x in dirs if not x.startswith((".", "_"))]
        for f in files:
            if not f.endswith(".html"):
                continue
            path = os.path.join(d, f)
            s = open(path, encoding="utf-8").read()
            if "googletagmanager.com/gtag/js" in s or "<head>" not in s:
                continue
            s = s.replace("<head>\n", "<head>\n" + GA_TAG + "\n", 1) if "<head>\n" in s else s.replace("<head>", "<head>\n" + GA_TAG, 1)
            open(path, "w", encoding="utf-8", newline="\n").write(s)
            changed.append(os.path.relpath(path, ROOT).replace(os.sep, "/"))
    return changed


NAV_ITEMS = [  # (주소, 이름, 강조할 폴더). 메뉴를 바꾸면 여기만 고치고 `sync.py nav`를 실행
    ("/stock/", "종목분석", "stock"),
    ("/lecture/", "주식강의", "lecture"),
    ("/fund/", "모의투자", "fund"),
    ("/etf/", "ETF", "etf"),
    ("/brief/", "리포트 브리핑", "brief"),
    ("https://www.youtube.com/channel/UC_8D3zYDjXBb3jaqzlnoljQ", "영상", None),
    ("https://www.threads.com/@freddie.valuelens", "스레드", None),
    ("https://blog.naver.com/journk", "블로그", None),
]
# 모바일에서 메뉴 줄이 옆으로 밀릴 때 지금 보는 메뉴가 화면 안에 오도록 스크롤
NAV_JS = ('<script>(function(){var u=document.querySelector(".nav ul"),a=u&&u.querySelector("[aria-current]");'
          'if(a&&u.scrollWidth>u.clientWidth)u.scrollLeft=a.offsetLeft-u.clientWidth/2+a.offsetWidth/2})()</script>')


def nav(active=None, exact=True):
    """상단 메뉴 HTML. active는 강조할 폴더(stock 등), exact는 그 폴더의 목록 페이지 자체인지 여부."""
    lis = []
    for href, name, key in NAV_ITEMS:
        attr = ' class="blog"' if name == "블로그" else ""
        if active and key == active:
            attr = f' class="on" aria-current="{"page" if exact else "true"}"'
        lis.append(f'    <li><a{attr} href="{href}">{name}</a></li>')
    return ('<nav class="nav" aria-label="주요 메뉴"><div class="in">\n'
            '  <a class="logo" href="/">프레디의 가치망원경<small>Freddie\'s Value Lens</small></a>\n'
            '  <ul>\n' + "\n".join(lis) + '\n  </ul>\n' + (NAV_JS + "\n" if active else "") + '</div></nav>')


def ensure_nav():
    """모든 공개 HTML의 상단 메뉴를 nav() 결과로 맞춤. 예전 머리의 사이트 이름 링크는 메뉴 로고로 대신함.
    새 페이지가 메뉴 없이 만들어져도 자동으로 보완. 바꾼 파일 목록을 돌려줌."""
    changed = []
    for d, dirs, files in os.walk(ROOT):
        dirs[:] = [x for x in dirs if not x.startswith((".", "_"))]
        for f in files:
            if not f.endswith(".html"):
                continue
            path = os.path.join(d, f)
            rel = os.path.relpath(path, ROOT).replace(os.sep, "/")
            folder = rel.split("/")[0] if "/" in rel else None
            menu = nav(folder, exact=rel.endswith("index.html"))
            s = open(path, encoding="utf-8").read()
            t = re.sub(r'<header><div class="in"><a href="/">[^<]*</a>', '<header><div class="in">', s, count=1)
            if re.search(r'<nav class="nav".*?</nav>', t, flags=re.S):
                t = re.sub(r'<nav class="nav".*?</nav>', lambda _: menu, t, count=1, flags=re.S)
            elif re.search(r'<body[^>]*>\n', t):
                t = re.sub(r'(<body[^>]*>\n)', lambda m: m.group(1) + menu + "\n", t, count=1)
            else:
                continue
            if t != s:
                open(path, "w", encoding="utf-8", newline="\n").write(t)
                changed.append(rel)
    return changed


# 종목 페이지 파일 이름: 국내 6자리 코드(000660.html) 또는 미국 티커(MU.html, 2026.12.22 프레디 결정)
STOCK_FILE = r"(\d{6}|[A-Z]{1,5})\.html"


# 글쓴이 채널. 첫 화면(index.html) 구조화 데이터의 Person sameAs와 같은 값
AUTHOR_ID = "https://valuelens.kr/#freddie"
AUTHOR_SAME_AS = [
    "https://blog.naver.com/journk",
    "https://www.threads.com/@freddie.valuelens",
    "https://www.youtube.com/channel/UC_8D3zYDjXBb3jaqzlnoljQ",
]
LD_JSON = re.compile(r'(<script type="application/ld\+json">\n)(.*?)(\n</script>)', re.S)


def page_author(ld):
    """종목 페이지 구조화 데이터에서 페이지 글쓴이(Person)를 돌려줌. 없으면 None."""
    for node in ld.get("@graph", []):
        a = node.get("author")
        if isinstance(a, dict) and a.get("@id") == AUTHOR_ID:
            return a
    return None


def ensure_author():
    """종목 페이지의 글쓴이 sameAs를 AUTHOR_SAME_AS로 맞춤. 새 페이지가 빠뜨려도 자동으로 보완. 바꾼 파일 목록을 돌려줌."""
    changed = []
    for f in sorted(os.listdir(os.path.join(ROOT, "stock"))):
        if not re.fullmatch(STOCK_FILE, f):
            continue
        path = os.path.join(ROOT, "stock", f)
        s = open(path, encoding="utf-8").read()
        m = LD_JSON.search(s)
        try:
            ld = json.loads(m.group(2)) if m else {}
        except ValueError:
            continue  # 깨진 JSON은 lint가 알림
        a = page_author(ld)
        if a is None or a.get("sameAs") == AUTHOR_SAME_AS:
            continue
        a["sameAs"] = list(AUTHOR_SAME_AS)
        s = s[:m.start(2)] + json.dumps(ld, ensure_ascii=False, indent=1) + s[m.end(2):]
        open(path, "w", encoding="utf-8", newline="\n").write(s)
        changed.append(f"stock/{f}")
    return changed


def lint():
    """종목 페이지 head 중복(다른 페이지 head를 통째로 복사한 경우), 글쓴이 sameAs 누락, 사이트맵의 없는 주소를 찾음. 문제 목록을 돌려줌."""
    probs = []
    for f in sorted(os.listdir(os.path.join(ROOT, "stock"))):
        if not re.fullmatch(STOCK_FILE, f):
            continue
        s = open(os.path.join(ROOT, "stock", f), encoding="utf-8").read()
        head = s[:s.find("</head>")]
        canon = re.findall(r'<link rel="canonical" href="([^"]+)">', head)
        if head.count("<title>") != 1 or canon != [f"https://valuelens.kr/stock/{f[:-5]}"]:
            probs.append(f"stock/{f}: head에 title {head.count('<title>')}개, canonical {canon}")
        m = LD_JSON.search(head)
        try:
            a = page_author(json.loads(m.group(2))) if m else None
        except ValueError:
            a = None
        if a is None or a.get("sameAs") != AUTHOR_SAME_AS:
            probs.append(f"stock/{f}: 구조화 데이터 글쓴이에 채널 주소(sameAs) 없음")
    for u in re.findall(r"<loc>https://valuelens\.kr/([^<]*)</loc>", open(os.path.join(ROOT, "sitemap.xml"), encoding="utf-8").read()):
        if not os.path.exists(local_path(u)):
            probs.append(f"sitemap.xml: 없는 주소 /{u}")
    return probs


LLMS_HEAD = """# 프레디의 가치망원경 Freddie's Value Lens

> 가치투자자 프레디가 DART 공시와 KRX 종가를 직접 확인해 쓴 한국 상장사 분석 글을 종목별, 주제별로 정리한 안내 사이트입니다. 각 페이지는 글마다 1~2문장 요약과 최신 판단을 담고, 전문은 네이버 블로그 원문(https://blog.naver.com/journk)으로 연결합니다.

- 글쓴이: 프레디. 신용정보회사와 은행 근무 후 20여 년간 여러 회사를 창업해 CEO로 경영하고 스타트업 CFO로 활동한 가치투자자
- 수치 표기: 괄호 안에 출처와 기준일(DART 공시일, KRX 종가)을 적고, 프레디의 추정은 「필자 계산」으로 구분합니다
- 의견이 바뀐 예전 글은 당시 판단이며, 종목 페이지의 「프레디의 최신 판단」이 현재 의견입니다
- 모든 내용은 투자 권유가 아닙니다

## 주요 페이지

- [첫 화면](https://valuelens.kr/): 사이트 소개, 최근 분석한 종목, 글쓴이 소개
- [종목 분석 목록](https://valuelens.kr/stock/): 분석한 상장사 전체, 최근 분석 순
- [주린이 주식투자 강의 목록](https://valuelens.kr/lecture/): 초보 투자자를 위한 강의와 특강
- [모의펀드 「프레디 가치망원경 1호」 운용보고](https://valuelens.kr/fund/): 1억원 모의펀드의 주간 운용보고와 매매보고서
- [ETF 투자 글 목록](https://valuelens.kr/etf/): ETF 분석과 투자 이야기
- [증권사 리포트 브리핑](https://valuelens.kr/brief/): 그날 나온 증권사 리포트 요약

## 종목 분석

"""

LLMS_TAIL = """
## 글쓴이 채널

- [네이버 블로그 프레디의 가치망원경](https://blog.naver.com/journk): 모든 분석 글의 원문
- [스레드 @freddie.valuelens](https://www.threads.net/@freddie.valuelens)
- [유튜브](https://www.youtube.com/channel/UC_8D3zYDjXBb3jaqzlnoljQ)
"""


def llms():
    """llms.txt를 stock 폴더의 종목 페이지 목록으로 다시 만듦. 바뀌면 True."""
    rows = []
    for f in os.listdir(os.path.join(ROOT, "stock")):
        if re.fullmatch(STOCK_FILE, f):
            s = open(os.path.join(ROOT, "stock", f), encoding="utf-8").read()
            name = html.unescape(re.search(r"<title>([^<]+)", s).group(1)).split(" 주가")[0]
            rows.append((name, f[:-5]))
    body = "\n".join(f"- [{n} 분석 모음](https://valuelens.kr/stock/{c}): 최신 판단과 지금까지의 분석 글 목록" for n, c in sorted(rows))
    txt = (LLMS_HEAD + body + "\n" + LLMS_TAIL).replace("·", ", ")
    p = os.path.join(ROOT, "llms.txt")
    old = open(p, encoding="utf-8").read() if os.path.exists(p) else ""
    if old == txt:
        return False
    open(p, "w", encoding="utf-8", newline="\n").write(txt)
    print("llms.txt 갱신:", len(rows), "개 종목")
    return True


def local_path(u):
    """사이트 주소 경로(예: stock/000660, etf/)를 저장소 파일 경로로 바꿈."""
    if u == "" or u.endswith("/"):
        return os.path.join(ROOT, u, "index.html")
    return os.path.join(ROOT, u + ".html")


def esc(t):
    return html.escape(t, quote=True)


def head_links():
    """종목 페이지 head의 디자인 링크 묶음을 그대로 가져옴 (디자인 변경을 자동으로 따름)."""
    src = open(os.path.join(ROOT, "stock", "000660.html"), encoding="utf-8").read()
    h = src[:src.index("</head>")]
    keep = [l for l in h.split("\n") if re.match(r'<(link rel="(preconnect|stylesheet)"|meta name="theme-color"|meta property="og:image|meta name="twitter:card")', l)]
    style = re.search(r"<style>.*?</style>", h, re.S)
    return "\n".join(keep) + ("\n" + style.group(0) if style else "")


def lists(posts=None):
    posts = posts or all_posts()
    links = head_links()
    for slug, sec in SECTIONS.items():
        ps = [p for p in posts if str(p["category"]) == sec["cat"]]
        url = f"https://valuelens.kr/{slug}/"
        upd = ps[0]["date"] if ps else ""
        items = [{"@type": "ListItem", "position": i + 1, "item": {"@type": "BlogPosting", "headline": p["title"].replace("·", ", "),
                  "datePublished": p["date"], "url": p["url"], "author": {"@id": "https://valuelens.kr/#freddie"}}} for i, p in enumerate(ps)]
        ld = {"@context": "https://schema.org", "@graph": [
            {"@type": "CollectionPage", "@id": url, "url": url, "name": f"{sec['title']} | 프레디의 가치망원경", "description": sec["desc"],
             "inLanguage": "ko-KR", "dateModified": upd, "isPartOf": {"@id": "https://valuelens.kr/#website"},
             "author": {"@type": "Person", "@id": "https://valuelens.kr/#freddie", "name": "프레디 (전병각)"},
             "mainEntity": {"@type": "ItemList", "numberOfItems": len(ps), "itemListElement": items}},
            {"@type": "BreadcrumbList", "itemListElement": [
                {"@type": "ListItem", "position": 1, "name": "홈", "item": "https://valuelens.kr/"},
                {"@type": "ListItem", "position": 2, "name": sec["name"], "item": url}]}]}
        cards = "\n".join(
            f'<div class="post"><div class="d">{p["date"].replace("-", ".")}</div><h3><a href="{p["url"]}">{esc(p["title"].replace("·", ", "))}</a></h3><a class="go" href="{p["url"]}">원문 보기</a></div>'
            for p in ps)
        page = f"""<!DOCTYPE html>
<html lang="ko">
<head>
{GA_TAG}
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{sec['title']} | 프레디의 가치망원경</title>
<meta name="description" content="{esc(sec.get('meta', sec['desc']))}">
<link rel="canonical" href="{url}">
<meta property="og:title" content="{sec['title']} | 프레디의 가치망원경">
<meta property="og:description" content="{esc(sec.get('meta', sec['desc']))}">
<meta property="og:url" content="{url}">
<meta property="og:type" content="website">
{links}
<script type="application/ld+json">
{json.dumps(ld, ensure_ascii=False, indent=1)}
</script>
</head>
<body>
{nav(slug)}
<header><div class="in"><h1>{sec['title']}</h1></div></header>
<main>
<p class="note">글 {len(ps)}편 / 최근 글 {upd.replace('-', '.')} / 네이버 블로그 목록을 매일 한 번 옮겨 옵니다</p>
<p>{sec['intro']}</p>
{cards}
<p><a href="/">처음으로</a> / <a href="/stock/">종목 분석 보기</a> / <a href="https://blog.naver.com/PostList.naver?blogId=journk&amp;categoryNo={sec['cat']}">블로그에서 이 카테고리 보기</a></p>
</main>
<footer>© 2026 프레디의 가치망원경 Freddie's Value Lens<br>이 사이트는 블로그 글의 제목과 링크를 안내하며, 전문은 원문 링크에서 읽을 수 있습니다. 투자 권유가 아닙니다.</footer>
</body>
</html>
"""
        path = os.path.join(ROOT, slug, "index.html")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        old = open(path, encoding="utf-8").read() if os.path.exists(path) else ""
        if old != page:
            open(path, "w", encoding="utf-8").write(page)
            print("갱신:", url, len(ps), "편")
        else:
            print("변경 없음:", url)


def main():
    cmd, args = sys.argv[1], sys.argv[2:]
    if cmd == "list":
        st = load_state()
        base = st["baseline_logNo"]
        posts = [p for p in all_posts(stop_below=base) if int(p["logNo"]) > int(base)]
        for p in posts:
            p["processed"] = p["logNo"] in st["processed"] or site_has(p["logNo"])
            p["pending_note"] = st.get("pending", {}).get(p["logNo"])
        print(json.dumps(posts, ensure_ascii=False, indent=1))
    elif cmd == "body":
        print(body(args[0]))
    elif cmd == "find":
        for p in all_posts():
            if any(k in p["title"] for k in args):
                print(p["logNo"], p["date"], p["categoryName"], p["title"])
    elif cmd == "sitemap":
        sitemap(args)
    elif cmd == "indexnow":
        indexnow(args)
    elif cmd == "lists":
        lists()
    elif cmd == "ga":
        for f in ensure_ga():
            print("GA 태그 추가:", f)
    elif cmd == "nav":
        for f in ensure_nav():
            print("메뉴 갱신:", f)
    elif cmd == "author":
        for f in ensure_author():
            print("글쓴이 채널 추가:", f)
    elif cmd == "llms":
        llms()
    elif cmd == "lint":
        probs = lint()
        print("\n".join(probs) or "점검 통과")
        sys.exit(1 if probs else 0)
    elif cmd == "done":
        st = load_state()
        for a in args:
            if a not in st["processed"]:
                st["processed"].append(a)
            st.get("pending", {}).pop(a, None)
        save_state(st)
    else:
        print(__doc__)


if __name__ == "__main__":
    main()
