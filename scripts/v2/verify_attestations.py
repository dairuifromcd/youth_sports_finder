"""Refetch only official parents and attested media into an isolated cache."""
import json
import sys
from pathlib import Path
from urllib.parse import urljoin, urlsplit
from discovery import Collector, Links, MEDIA
from run_pipeline import ROOT, attestation_matches, DIRECTORY, extract_clubs, SOURCES, normalize

def main():
    cache=ROOT/'output/finalise/fresh-cache'
    collector=Collector(cache, refresh=True)
    records=json.loads((ROOT/'data/v2/evidence/training-attestations.json').read_text())['reviews']
    results=[]
    for review in records:
        result={'sourceUrl':review['sourceUrl'],'relationships':[f['venueName'] for f in review['activities']],'status':'candidate'}
        try:
            directory=collector.read(DIRECTORY,{'www.piratesbasketball.net.au','piratesbasketball.net.au'})
            clubs=extract_clubs(directory['text'],directory['checkedAt'])
            club=next(c for c in clubs if c['id']==review['clubId'])
            import re
            key=next(k for k in SOURCES if normalize(re.sub(r'\([^)]*\)','',club['name']))==normalize(k))
            hosts={urlsplit(u).hostname for u in SOURCES[key]}
            parent=collector.read(review['parentUrl'],hosts)
            linked={urljoin(parent['finalUrl'],x['url']) for x in Links(parent['text']).links+Links(parent['text']).images}
            if review['sourceUrl'] not in linked:raise ValueError('Official parent no longer links attested source')
            source=collector.read(review['sourceUrl'],hosts|MEDIA)
            source.update(trusted=True,parentUrl=review['parentUrl'])
            result.update(status='verified' if attestation_matches(review,source,club['id']) else 'candidate',actualSha256=source['sha256'])
        except Exception as exc:result['reason']=str(exc)
        results.append(result)
    output=ROOT/'output/finalise/fresh-verification.json';output.parent.mkdir(parents=True,exist_ok=True)
    output.write_text(json.dumps(results,indent=2)+'\n');print(json.dumps(results,indent=2))
if __name__=='__main__': main()
