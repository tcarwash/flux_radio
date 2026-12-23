# var.py BAND OUT KEY=VALUE|KEY*FACTOR ... : a copy of the tables header with one band's defines changed
import re,sys
from pathlib import Path
band,out=sys.argv[1],sys.argv[2]; s=(Path(__file__).resolve().parents[2]/'c/k6/mod/ssb_usb_tables.h').read_text()
def num(t): return int(re.sub(r'[()u]','',t))
for a in sys.argv[3:]:
    k,op,v=re.match(r'(\w+)([=*])(.*)',a).groups()
    m=re.search(r'^#define %s (.*)$'%k,s,re.M); assert m,k
    d=m.group(1); b=re.match(r'\(s->vhf \? (.*?) : (.*)\)$',d)
    hi,lo=(b.group(1),b.group(2)) if b else (d,d)
    cur=hi if band=='2m' else lo
    new=str(int(v)) if op=='=' else str(int(round(num(cur)*float(v))))
    if new.startswith('-'): new='(%s)'%new
    hi,lo=(new,lo) if band=='2m' else (hi,new)
    s=s[:m.start(1)]+('(s->vhf ? %s : %s)'%(hi,lo) if 's->vhf' in d or band=='2m' else new)+s[m.end(1):]
open(out,'w').write(s)
