import os
def sz(p):
    t=0
    for r,d,fs in os.walk(p):
        for f in fs:
            try: t+=os.path.getsize(os.path.join(r,f))
            except OSError: pass
    return t/1048576
for p in ['.git','out','handouts','.venv']: print('%-10s %7.1f MB' % (p, sz(p)))
