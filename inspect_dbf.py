import csv
from db import ROOT,SRC,schema,rows
from collections import Counter
from decimal import Decimal

def save(name,header,data):
    with (ROOT/(name+'.csv')).open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.writer(f)
        w.writerow(header.split())
        w.writerows(data)

def main():
    fields=[]
    tables=[]
    for p in sorted(SRC.rglob('*.DBF')):
        n,h,l,fs=schema(p)
        path=p.relative_to(SRC).as_posix()
        tables.append((path,n,len(fs),l,p.with_suffix('.CDX').exists()))
        fields.extend((path,*field) for field in fs)
    save('tables','path physical_rows fields record_bytes cdx',tables)
    save('dictionary','path field type offset bytes decimals',fields)
    data={t:list(rows(SRC/'test'/(t+'.DBF'))) for t in 'ARMAS APMAS STMAS STLOC ARTRN APTRN STCRD ISVAT'.split()}
    links=[]
    for child,parent,key in [
        ('ARTRN','ARMAS','CUSCOD'),('APTRN','APMAS','SUPCOD'),
        ('STCRD','STMAS','STKCOD'),('STLOC','STMAS','STKCOD'),
        ('STCRD','STLOC','STKCOD LOCCOD'),('STCRD','ARTRN','DOCNUM'),
        ('STCRD','APTRN','DOCNUM'),('ISVAT','ARTRN','DOCNUM'),('ISVAT','APTRN','DOCNUM')]:
        def keys(t):
            return [tuple(r[k] for k in key.split()) for r in data[t]]
        counts=Counter(keys(parent))
        values=keys(child)
        links.append((child,parent,key,len(values),sum(not all(v) for v in values),
                      sum(all(v) and counts[v]==1 for v in values),sum(c>1 for c in counts.values())))
    save('links','child parent key active blank unique_matches duplicate_parent_keys',links)
    checks=[]
    for r in data['ARTRN']:
        if r['RECTYP'] not in (b'1',b'3') or r['FLGVAT']!=b'2':continue
        def num(k):return Decimal(str(r[k])) if isinstance(r[k],float) else Decimal(r[k].decode())
        checks.append((r['DOCNUM'].decode('cp874'),num('AMOUNT')-num('DISCAMT')-num('AFTDISC'),
                       num('TOTAL')*num('VATRAT')/100-num('VATAMT'),num('TOTAL')+num('VATAMT')-num('NETAMT')))
    save('sales_check','doc discount_difference vat_difference gross_difference',checks)
if __name__=='__main__':main()


