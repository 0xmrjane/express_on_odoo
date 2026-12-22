from inspect_dbf import save, SRC, rows

def main():
    for table,key,label,target in [('ARMAS','CUSCOD','CUSNAM','ref'),('APMAS','SUPCOD','SUPNAM','ref'),('STMAS','STKCOD','STKDES','default_code')]:
        out={}
        for r in rows(SRC/'test'/(table+'.DBF')):
            code=r[key]
            if not code or code in out or not r[label]:raise ValueError(table)
            out[code]=('express_test.'+table.lower()+'_'+code.hex(),r[label].decode('cp874').replace('\xa0',' '),code.decode('cp874'))
        save('preview_'+table,'id name '+target,out.values())

if __name__=='__main__':main()


