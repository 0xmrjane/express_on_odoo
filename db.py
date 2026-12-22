from pathlib import Path
import struct,csv
ROOT=Path(__file__).resolve().parent
SRC=ROOT.parent/'ExpressI'
def schema(p):
    with p.open('rb') as f:
        n,h,l=struct.unpack_from('<IHH',f.read(32),4)
        fields=[]
        pos=1
        while f.tell()<h:
            d=f.read(32)
            if d[0]==13: break
            fields.append((d[:11].split(b'\0')[0].decode(),chr(d[11]),pos,d[16],d[17]))
            pos+=d[16]
        if pos!=l or p.stat().st_size<h+n*l: raise ValueError(p)
        return n,h,l,fields

def rows(p):
    n,h,l,fields=schema(p)
    with p.open('rb') as f:
        f.seek(h)
        for _ in range(n):
            r=f.read(l)
            if r[:1]==b'*':continue
            if len(r)!=l or r[:1]!=b' ':raise ValueError(p)
            yield {k:struct.unpack("<d",r[i:i+w])[0] if t=="B" else r[i:i+w].strip(b' \0') for k,t,i,w,d in fields}

