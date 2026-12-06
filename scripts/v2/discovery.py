"""Bounded public-source discovery. No accounts, browser profiles or cookies."""
import hashlib
import ipaddress
import json
import re
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request
import urllib.robotparser
from datetime import datetime, timezone
from html import unescape
from html.parser import HTMLParser
from pathlib import Path

RELEVANT = re.compile(r'train|venue|schedule|timetable|team|term.?[1-4]|summer|winter|basketball|sport', re.I)
PRIVATE = re.compile(r'player.?list|team.?list|team.?allocation|roster|checkout|cart|login|sign.?in|privacy|policy|code.of.conduct', re.I)
FB = {'facebook.com', 'www.facebook.com', 'm.facebook.com', 'fb.com', 'www.fb.com', 'fb.me'}
FACEBOOK_ENTRY_HOSTS = {'facebook.com', 'www.facebook.com', 'm.facebook.com'}
MEDIA = {'cdn.shopify.com', 'www.webee.com.au', 'www.webeehost.com', 'static.wixstatic.com'}


def facebook_entry_type(url):
    """Recognize destination routes. Club ownership requires separate evidence."""
    parsed = urllib.parse.urlsplit(url)
    if parsed.hostname not in FACEBOOK_ENTRY_HOSTS:
        return None
    route = parsed.path.casefold().strip('/').split('/')
    root = route[0]
    if root == 'groups':
        return 'facebook_group' if len(route) == 2 and route[1] else None
    if root == 'profile.php':
        ids = urllib.parse.parse_qs(parsed.query).get('id', [])
        return 'facebook_page' if len(route) == 1 and len(ids) == 1 and ids[0].isdigit() else None
    if root in {'people', 'pages', 'p'}:
        if (root == 'p' and len(route) == 2 and route[1]
                or root != 'p' and len(route) == 3 and route[1] and route[2].isdigit()):
            return 'facebook_page'
        return None
    if len(route) == 1 and root not in {
        '', 'events', 'watch', 'videos', 'reel', 'reels', 'share', 'sharer', 'sharer.php',
        'login', 'checkpoint', 'marketplace', 'help',
    }:
        return 'facebook_page'
    return None

def source_type(url):
    path = urllib.parse.urlsplit(url).path.lower()
    if urllib.parse.urlsplit(url).hostname in FB: return 'facebook'
    if path.endswith('.pdf'): return 'pdf'
    if re.search(r'\.(png|jpe?g|webp)$', path): return 'image'
    return 'html'

def clean_url(url):
    p = urllib.parse.urlsplit(unescape(url))
    host = (p.hostname or '').lower()
    if p.scheme not in ('http', 'https') or not host or p.username or p.password or p.port not in (None, 80, 443):
        raise ValueError('invalid_url')
    if host == 'localhost' or host.endswith(('.local', '.internal')): raise ValueError('invalid_host')
    try:
        if not ipaddress.ip_address(host).is_global: raise ValueError('invalid_host')
    except ValueError as exc:
        if str(exc) == 'invalid_host': raise
    return urllib.parse.urlunsplit((p.scheme, p.netloc.lower(), p.path or '/', p.query, ''))

def permitted(url, hosts):
    try:host = urllib.parse.urlsplit(clean_url(url)).hostname
    except ValueError:return False
    return host in hosts or host in FB

class SourceError(RuntimeError):
    def __init__(self, status, detail=''):
        self.status = status
        super().__init__(status + (': ' + detail if detail else ''))

class Links(HTMLParser):
    def __init__(self, text):
        super().__init__(); self.links=[]; self.images=[]; self.current=None; self.parts=[]; self.position=0
        self.feed(text)
    def handle_starttag(self, tag, attrs):
        a=dict(attrs)
        if tag=='a' and a.get('href'): self.current={'url':a['href'], 'label':'', 'position':self.position}
        if tag=='img':
            url=a.get('src') or a.get('data-src')
            if url:self.images.append({'url':url,'label':a.get('alt','')+' '+a.get('title',''),'position':self.position})
    def handle_data(self, data):
        self.parts.append(data); self.position+=len(data)
        if self.current:self.current['label']+=data
    def handle_endtag(self, tag):
        if tag=='a' and self.current:self.links.append(self.current);self.current=None

class GuardedRedirect(urllib.request.HTTPRedirectHandler):
    def __init__(self, check): self.check=check
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        self.check(newurl)
        return super().redirect_request(req,fp,code,msg,headers,newurl)

def facebook_state(text, final_url):
    if re.search(r'/(login|checkpoint|recover|two_step_verification)(?:[/?]|$)', final_url, re.I):return 'login_required'
    if re.search(r'log in to (facebook|continue)|you must log in|you need to log in|login_form', text,re.I):return 'login_required'
    if re.search(r'temporarily blocked|you.re temporarily blocked|content isn.t available|content not available',text,re.I):return 'access_denied'
    return 'read'

class Collector:
    """Use legacy HTML cache, separate binary/text cache; revalidate every target."""
    def __init__(self, cache, offline=False, refresh=False):
        self.cache=Path(cache);self.offline=offline;self.refresh=refresh;self.robots={};self.last=0
        self.cache.mkdir(parents=True,exist_ok=True)
    def read(self,url,hosts):
        url=clean_url(url)
        def check(target):
            if not permitted(target,hosts):raise SourceError('domain_rejected')
        check(url)
        key=hashlib.sha256(url.encode()).hexdigest(); file=self.cache/(key+'.source.json')
        if file.exists() and not self.refresh:
            obj=json.loads(file.read_text())
            if obj.get('url')!=url:raise SourceError('cache_url_mismatch')
            check(obj.get('finalUrl',url))
            if self.offline or time.time()-datetime.fromisoformat(obj['checkedAt']).timestamp()<7*86400:
                if obj['status'] not in ('read','visual_review_required'):raise SourceError(obj['status'])
                if urllib.parse.urlsplit(obj.get('finalUrl',url)).hostname in FB:
                    state=facebook_state(obj.get('text',''),obj.get('finalUrl',url))
                    if state!='read':raise SourceError(state)
                return obj
        legacy=self.cache/(key+'.json')
        if legacy.exists() and not self.refresh and source_type(url)=='html':
            old=json.loads(legacy.read_text())
            if old.get('url')!=url:raise SourceError('cache_url_mismatch')
            if self.offline or time.time()-datetime.fromisoformat(old['checkedAt']).timestamp()<7*86400:
                return {'url':url,'finalUrl':url,'type':'html','status':'read','checkedAt':old['checkedAt'],'sha256':old['sha256'],'text':old['html'],'cached':True}
        if self.offline:raise SourceError('offline_cache_miss')
        checked=datetime.now(timezone.utc).isoformat(timespec='seconds')
        try:
            def request_check(target):
                check(target)
                if urllib.parse.urlsplit(target).hostname in FB and facebook_state('',target)=='login_required':raise SourceError('login_required')
                origin=urllib.parse.urlsplit(target); origin=origin.scheme+'://'+origin.netloc
                if origin not in self.robots:
                    robot=urllib.robotparser.RobotFileParser()
                    opener=urllib.request.build_opener(GuardedRedirect(check))
                    try:
                        with opener.open(origin+'/robots.txt',timeout=10) as r:robot.parse(r.read(512000).decode('utf8','replace').splitlines())
                    except urllib.error.HTTPError as exc:
                        if exc.code in (401,403):raise SourceError('robots_disallowed')
                        if exc.code!=404:raise SourceError('robots_unavailable')
                        robot=None
                    except SourceError:raise
                    except Exception:raise SourceError('robots_unavailable')
                    self.robots[origin]=robot
                robot=self.robots[origin]
                if robot and not robot.can_fetch('YouthSportsFinder',target):raise SourceError('robots_disallowed')
                delay=max(1.0,(robot.crawl_delay('YouthSportsFinder') or 0) if robot else 0)
                time.sleep(max(0,delay-(time.monotonic()-self.last)));self.last=time.monotonic()
            request_check(url)
            opener=urllib.request.build_opener(GuardedRedirect(request_check))
            req=urllib.request.Request(url,headers={'User-Agent':'YouthSportsFinder/2.0 (public organisation training discovery)'})
            with opener.open(req,timeout=18) as r:
                check(r.geturl());raw=r.read(10000001);mime=r.headers.get_content_type();final=r.geturl()
            if len(raw)>10000000:raise SourceError('size_limit')
            kind='pdf' if raw.startswith(b'%PDF') else 'image' if mime.startswith('image/') else source_type(url)
            text=''; status='read'; attachment=None
            if kind in ('pdf','image'):
                attachment=self.cache/(key+('.pdf' if kind=='pdf' else '.image'))
                attachment.write_bytes(raw)
                if kind=='pdf':
                    try:
                        import pymupdf
                        with pymupdf.open(stream=raw,filetype='pdf') as doc:
                            if len(doc)>30:raise SourceError('document_page_limit')
                            text='\n'.join(page.get_text(sort=True) for page in doc)
                    except ImportError:raise SourceError('pdf_dependency_missing')
                    if len(text.strip())<40:status='visual_review_required'
                else:status='visual_review_required'
                if status=='visual_review_required':
                    text=visual_text(attachment,self.cache)
                    if text.strip():status='read'
            else:text=raw.decode('utf8','replace')
            if urllib.parse.urlsplit(final).hostname in FB:
                kind='facebook';status=facebook_state(text,final)
            obj={'url':url,'finalUrl':final,'type':kind,'status':status,'checkedAt':checked,'sha256':hashlib.sha256(raw).hexdigest(),'text':text,'localPath':str(attachment) if attachment else None}
            file.write_text(json.dumps(obj,ensure_ascii=False))
            if status not in ('read','visual_review_required'):raise SourceError(status)
            return obj
        except SourceError as exc:
            if exc.status!='visual_review_required':file.write_text(json.dumps({'url':url,'finalUrl':url,'status':exc.status,'checkedAt':checked,'type':source_type(url)}))
            raise
        except urllib.error.HTTPError as exc:
            status='access_denied' if exc.code in (401,403) else 'rate_limited' if exc.code==429 else 'http_error'
            file.write_text(json.dumps({'url':url,'finalUrl':url,'status':status,'checkedAt':checked,'httpStatus':exc.code,'type':source_type(url)}));raise SourceError(status,str(exc.code))
        except Exception as exc:
            file.write_text(json.dumps({'url':url,'finalUrl':url,'status':'network_error','checkedAt':checked,'type':source_type(url)}));raise SourceError('network_error',type(exc).__name__)

def visual_text(path, cache):
    """Optional macOS Vision OCR; unparsed graphics remain review sources."""
    script=Path(__file__).with_name('ocr.swift')
    if not Path('/usr/bin/swift').exists() or not script.exists():return ''
    image=path
    if path.suffix=='.pdf':
        try:
            import pymupdf
            with pymupdf.open(path) as doc:
                if len(doc)!=1:return ''
                image=cache/(path.stem+'.png');doc[0].get_pixmap(matrix=pymupdf.Matrix(2,2)).save(image)
        except Exception:return ''
    try:
        import os
        env=dict(os.environ);env['CLANG_MODULE_CACHE_PATH']=str(cache/'clang');env['SWIFT_MODULECACHE_PATH']=str(cache/'swift')
        version=hashlib.sha256(script.read_bytes()).hexdigest()[:12]
        executable=cache/('vision-ocr-'+version)
        unavailable=cache/('vision-unavailable-'+version+'.json')
        if unavailable.exists():return ''
        if not executable.exists():
            try:
                compile_result=subprocess.run(['/usr/bin/swiftc','-module-cache-path',str(cache/'swift'),str(script),'-o',str(executable)],capture_output=True,text=True,timeout=60,env=env)
                if compile_result.returncode!=0:
                    unavailable.write_text(json.dumps({'status':'unavailable','reason':'compile_failed'}));return ''
            except subprocess.TimeoutExpired:
                unavailable.write_text(json.dumps({'status':'unavailable','reason':'compile_timeout'}));return ''
        run=subprocess.run([str(executable.resolve()),str(image.resolve())],capture_output=True,text=True,timeout=15,env=env)
        return run.stdout if run.returncode==0 else ''
    except Exception:return ''

def association_links(html,clubs,normalize):
    page=Links(html);text=''.join(page.parts);positions=[]
    for club in clubs:
        short=re.sub(r'\s*\([^)]*\)','',club['name'])
        # Exact displayed name only: no club-name URL guessing.
        match=re.search(re.escape(short).replace(r'\ ',r'\s*'),text,re.I)
        if match:positions.append((match.start(),club['id']))
    result={c['id']:[] for c in clubs}
    for link in page.links:
        if urllib.parse.urlsplit(link['url']).hostname not in FB:continue
        preceding=[entry for entry in positions if entry[0]<link['position']]
        if preceding:
            pos,cid=max(preceding,key=lambda x:x[0])
            if link['position']-pos<800:result[cid].append(link['url'])
    return result

def crawl(club, seeds, collector, association_facebook=(), max_depth=2,max_sources=18):
    hosts={urllib.parse.urlsplit(u).hostname for u in seeds if urllib.parse.urlsplit(u).hostname not in FB}
    hosts|={h[4:] if h.startswith('www.') else 'www.'+h for h in list(hosts) if h}
    queue=[(u,None,0,'mycommunitydirectory.com.au' not in (urllib.parse.urlsplit(u).hostname or '')) for u in seeds]+[(u,None,0,True) for u in association_facebook]
    registry=[];results=[];seen=set(); image_count=0; page_images={}
    def priority(entry):
        target,parent,depth,_=entry
        kind=source_type(target)
        path=urllib.parse.urlsplit(target).path
        rank=0 if parent is None else 1 if kind=='facebook' else 2 if kind=='html' else 3 if kind=='pdf' else 4
        relevance=0 if re.search(r'train|schedule|timetable|term.?[1-4]|20\d{2}.?t[1-4]',path,re.I) else 1
        return (0 if parent is None else 1, rank, relevance, depth)
    while queue and len(registry)<max_sources:
        queue.sort(key=priority)
        url,parent,depth,trusted=queue.pop(0)
        try:url=clean_url(url)
        except Exception:continue
        if url in seen:continue
        if source_type(url)=='image':
            if image_count>=5 or page_images.get(parent,0)>=3:continue
            image_count+=1;page_images[parent]=page_images.get(parent,0)+1
        seen.add(url)
        row={'clubId':club['id'],'sourceUrl':url,'parentUrl':parent,'depth':depth,'type':source_type(url),'status':'queued','trusted':trusted}
        registry.append(row)
        if PRIVATE.search(urllib.parse.urlsplit(url).path) or (source_type(url)=='pdf' and not parent and not RELEVANT.search(urllib.parse.urlsplit(url).path)):
            row['status']='privacy_or_irrelevant';continue
        try:
            source=collector.read(url,hosts|MEDIA if parent else hosts)
            row.update({'status':source['status'],'type':source['type'],'checkedAt':source['checkedAt'],'finalUrl':source['finalUrl'],'sha256':source['sha256']})
            source['trusted']=trusted;source['parentUrl']=parent;results.append(source)
            if source['type']!='html' or depth>=max_depth:continue
            page=Links(source['text'])
            for link in page.links+page.images:
                target=urllib.parse.urljoin(source['finalUrl'],link['url']);kind=source_type(target)
                label=link['label'];target_parts=urllib.parse.urlsplit(target);context=target_parts.path+'?'+target_parts.query+' '+label
                if PRIVATE.search(context) or re.search(r'logo|favicon|icon|sponsor',context,re.I):continue
                if not (RELEVANT.search(context) or kind=='facebook' or (kind in ('pdf','image') and RELEVANT.search(urllib.parse.urlsplit(url).path+'?'+urllib.parse.urlsplit(url).query))):continue
                # Association children are assigned separately; don't traverse other clubs.
                if 'piratesbasketball.net.au' in (urllib.parse.urlsplit(url).hostname or ''):continue
                if not permitted(target,hosts|MEDIA):continue
                # Only own-domain official sources can confer Facebook/media identity.
                target_trusted=trusted and (urllib.parse.urlsplit(url).hostname in hosts)
                if kind=='facebook':
                    if not target_trusted:continue
                    path=urllib.parse.urlsplit(target).path.lower()
                    if path.startswith(('/tr','/plugins','/sharer','/dialog','/login')):continue
                    tokens=[t for t in re.findall(r'[a-z]+',club['name'].lower()) if len(t)>3 and t not in ('basketball','club','state','school','hills','city','area')]
                    numeric_profile=path=='/profile.php' and bool(re.search(r'(?:^|&)id=\d+',urllib.parse.urlsplit(target).query))
                    group=bool(re.match(r'/groups/\d+',path))
                    if not (numeric_profile or group or any(t in path for t in tokens)):continue
                    queue.append((target,url,depth+1,target_trusted and not numeric_profile))
                elif kind in ('pdf','image'):
                    queue.append((target,url,depth+1,target_trusted))
                else:
                    queue.append((target,url,depth+1,target_trusted))
        except SourceError as exc:row['status']=exc.status
    return results,registry

def period_status(text, today=None):
    today=today or datetime.now(timezone.utc).date()
    # Explicit activity dates outrank broader term/season labels.
    months={name.lower():i for i,name in enumerate(['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'],1)}
    ranges=re.findall(r'(\d{1,2})\s+([A-Za-z]{3,9})\s*(20\d{2})?\s*(?:[-–—]|to)\s*(\d{1,2})\s+([A-Za-z]{3,9})\s+(20\d{2})',text,re.I)
    if ranges:
        decisions=[]
        for day,month,year,endday,endmonth,endyear in ranges:
            try:
                start=type(today)(int(year or endyear),months[month[:3].lower()],int(day))
                end=type(today)(int(endyear),months[endmonth[:3].lower()],int(endday))
            except (ValueError,KeyError):continue
            decisions.append(start<=today<=end)
        if decisions:return 'current' if all(decisions) else 'historical' if not any(decisions) else 'unconfirmed'
    terms=re.findall(r'(20\d{2})\s*[-–]?\s*Term\s*([1-4])|Term\s*([1-4])\s*[-–]?\s*(20\d{2})',text,re.I)
    if terms:
        current=1 if today.month<=3 else 2 if today.month<=6 else 3 if today.month<=9 else 4
        decisions={int(a or d)==today.year and int(b or c)==current for a,b,c,d in terms}
        return 'current' if decisions=={True} else 'historical' if decisions=={False} else 'unconfirmed'
    seasons=re.findall(r'(20\d{2})\s*/\s*(20\d{2}|\d{2})',text)
    if seasons:
        decisions=set()
        for year,end in seasons:
            y=int(year);e=int(end) if len(end)==4 else int(year[:2]+end)
            decisions.add(e==y+1 and (today.year==y and today.month>=10 or today.year==e and today.month<=3))
        return 'current' if decisions=={True} else 'historical' if decisions=={False} else 'unconfirmed'
    return 'unconfirmed'

def activity_type(text):
    if re.search(r'holiday|\bcamp\b',text,re.I):return 'camp'
    if re.search(r'skill|development|academy|beginner',text,re.I) and not re.search(r'team\s*training|individual team|U\s*\d{1,2}\s*(?:girls|boys)',text,re.I):return 'skills_development'
    if re.search(r'team\s*training|training\s*(?:times|schedule)|individual team|train.*each week',text,re.I):return 'regular_team_training'
    if re.search(r'competition|game',text,re.I):return 'competition'
    return 'unconfirmed'

def venue_candidates(text):
    # Extract names from evidence, never from club names or a result seed list.
    pattern=r'(?<!\w)([A-Z][A-Za-z’\x27.-]*(?:[ \t]+[A-Z][A-Za-z’\x27.-]*){0,5}[ \t]+(?i:State High School|State School|State College Primary|School Gymnasium|Community College|Sports Complex|Stadium|Arena))\b'
    return list(dict.fromkeys(re.sub(r'\s+',' ',m) for m in re.findall(pattern,re.sub(r'[ \t]{2,}', '\n', text))))

def main_content(html):
    """Fail closed when a page has no unique semantic content boundary.

    Shared-host adapters must classify this body, not global menus/footers.
    """
    bodies = re.findall(r'<main\b[^>]*>(.*?)</main\s*>', html, re.I | re.S)
    if len(bodies) != 1:
        raise ValueError('A unique main-content boundary is required')
    return re.sub(r'<(nav|footer|aside)\b[^>]*>.*?</\1\s*>', '', bodies[0], flags=re.I | re.S)


def within_club(url, root):
    """A shared Association host does not confer another club's identity."""
    try:
        target, parent = urllib.parse.urlsplit(clean_url(url)), urllib.parse.urlsplit(clean_url(root))
    except ValueError:
        return False
    boundary = parent.path.rstrip('/') + '/'
    return (target.scheme == parent.scheme and target.netloc == parent.netloc and
            (target.path.rstrip('/') == parent.path.rstrip('/') or target.path.startswith(boundary)))


def regular_training_status(text, today):
    """One explicit official recurring listing suffices; unknown date is allowed.

    Callers establish official Club attribution and isolate the training context.
    No timetable is returned by this internal evidence decision.
    """
    if re.search(r"no longer|discontinued|ceased|not (?:used|training|train\b)|(?:don.t|doesn.t|isn.t|aren.t)\s+train|formerly|previously trained", text, re.I):
        return 'historical'
    seasons = re.findall(r'\bWinter\s+(20\d{2})\b', text, re.I)
    if seasons and any(int(y) < today.year or (int(y) == today.year and today.month > 9) for y in seasons):
        return 'historical'
    if period_status(text, today) == 'historical':
        return 'historical'
    training = re.search(r'\btrain(?:ing)?\b', text, re.I)
    recurring = re.search(r'weekly|each week|once a week|teams?\s+train|training\s+(?:schedule|allocations)|\b(?:Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday)s?\b', text, re.I)
    if training and recurring and not re.search(r'\bcamp\b|holiday program|representative\s+(?:team\s+)?training|skills program|one.off', text, re.I):
        return 'confirmed_regular'
    return 'candidate'
