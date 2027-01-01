"""Read-only Apple session queries. Never forward credentials on redirects."""
import json
import urllib.request
from urllib.parse import urlsplit
from .core import read_config


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def fetch(cookie, endpoint):
    url = 'https://setup.icloud.com/setup/ws/1/' + endpoint
    headers = {'Cookie':cookie,'Origin':'https://www.icloud.com','Referer':'https://www.icloud.com/',
               'Accept':'application/json','User-Agent':'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Safari/537.36'}
    req = urllib.request.Request(url, headers=headers, data=b'' if endpoint=='validate' else None)
    with urllib.request.build_opener(NoRedirect()).open(req,timeout=10) as response:
        return json.loads(response.read(2097152))


def quota(data):
    info = data['storageUsageInfo']
    total, used = int(info['totalStorageInBytes']), int(info['usedStorageInBytes'])
    if total <= 0 or used < 0:
        raise ValueError('Invalid usage')
    parts = []
    for record in data.get('storageUsageByMedia') or []:
        count = int(record.get('usageInBytes') or 0)
        if count > 0:
            parts.append((str(record.get('displayLabel') or record.get('mediaKey') or 'Autres')[:60],count))
    parts.sort(key=lambda x:-x[1])
    if sum(v for _,v in parts)>used:
        parts = []
    missing = used - sum(v for _,v in parts[:5])
    parts = parts[:5]
    if missing:
        parts.append(('Autres' if parts else 'Utilisé',missing))
    paid = (data.get('quotaStatus') or {}).get('paidQuota')
    return dict(used=used,total=total,parts=parts,plan='iCloud+' if paid is True else 'iCloud')


def profile(manager):
    cfg = read_config(manager.directory/'rclone.conf')
    cookie = cfg.get('icloud','cookies',fallback='').strip()
    result = {}
    if not cookie:
        return result
    try:
        result.update(quota(fetch(cookie,'storageUsageInfo')))
    except Exception:
        pass
    try:
        ds = fetch(cookie,'validate')['dsInfo']
        result['name'] = (ds.get('fullName') or ' '.join(filter(None,[ds.get('firstName'),ds.get('lastName')]))).strip()
        url = ds.get('profilePhotoUrl') or ds.get('photoUrl') or ''
        host = urlsplit(url)
        if host.scheme=='https' and host.hostname and host.hostname.endswith(('.icloud.com','.apple.com','.mzstatic.com')):
            with urllib.request.build_opener(NoRedirect()).open(url,timeout=6) as reply:
                photo = reply.read(1048577)
                if len(photo)<=1048576 and photo.startswith((b'\xff\xd8\xff',b'\x89PNG')):
                    result['photo'] = photo
    except Exception:
        pass
    return result


def amount(n):
    for unit in ('o','Ko','Mo','Go','To','Po'):
        if n < 1000:
            break
        n /= 1000
    return (f'{n:.1f}'.removesuffix('.0')+' '+unit).replace('.',',')
