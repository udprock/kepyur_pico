"""Fetch pinned dependencies used by build.py (Windows x64). No system installation."""
from pathlib import Path
import concurrent.futures,hashlib,json,os,shutil,urllib.request,zipfile
here=Path(__file__).resolve().parent
dest=Path(os.environ.get("KEPYUR_TOOLS",here.parents[1]/'work/tools')).resolve()
dest.mkdir(parents=True,exist_ok=True)
def digest(f):
 h=hashlib.sha256()
 with f.open('rb') as src:
  for b in iter(lambda:src.read(1<<20),b''):h.update(b)
 return h.hexdigest()
def fetch(row):
 name,url,sha=row
 target=dest/name
 if not target.exists():
  tmp=target.with_suffix(target.suffix+'.part')
  with urllib.request.urlopen(url,timeout=180) as r,tmp.open('wb') as out:shutil.copyfileobj(r,out,1<<20)
  if digest(tmp)!=sha:raise ValueError('SHA-256 '+name)
  tmp.replace(target)
 if digest(target)!=sha:raise ValueError('SHA-256 '+name)
 print('Verified',name,flush=True)
 if name.endswith(('.jar','.apk')) or '--check' in __import__('sys').argv:return
 with zipfile.ZipFile(target) as z:
  for m in z.namelist():
   if 'ndk-r28c' in name and not ('/llvm/prebuilt/windows-x86_64/' in m and any(p in m for p in ['/bin/','/sysroot/usr/include/','/sysroot/usr/lib/aarch64-linux-android/','/lib/clang/'])):continue
   if name.startswith(('platform-35','api29')) and not m.endswith('/android.jar'):continue
   z.extract(m,dest/'xr' if name.endswith('.aar') else dest)
with concurrent.futures.ThreadPoolExecutor(3) as ex:
 list(ex.map(fetch,json.loads((here/'dependencies.json').read_text('utf8'))))

