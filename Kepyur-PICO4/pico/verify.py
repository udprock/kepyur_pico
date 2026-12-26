# Kepyur PICO 4 port (unofficial fork of gilankpam/kepyur v0.1.0), SPDX-License-Identifier: GPL-2.0-only.
# Modified 2026-12-19..2026-12-26 for the PICO 4 port (see PICO.md and the changelog).
"""Verify APK ABI, DEX callbacks, packaged libraries, API 29 symbols and signature."""
from build import *
import struct,re
def check_dex(d,vr):
 def get(fmt,off):return struct.unpack_from('<'+fmt,d,off)
 def string(off):
  while d[off]&128:off+=1
  return d[off+1:d.index(0,off+1)].decode('utf8','replace')
 ns,so,nt,to,np,po,nf,fo,nm,mo,nc,co=get('12I',56)
 ss=[string(q) for q in get(str(ns)+'I',so)]
 ty=[ss[q] for q in get(str(nt)+'I',to)]
 methods=set()
 for i in range(nm):
  cls,pr,name=get('HHI',mo+i*8)
  _,ret,params=get('3I',po+12*pr)
  a=get('I',params)[0] if params else 0
  sig='('+''.join(ty[k] for k in get(str(a)+'H',params+4))+')'+ty[ret]
  methods.add((ty[cls],ss[name],sig))
 if vr:
  for n,s in [('onXrInput','(FFFFI)V'),('onXrSurfaces','(Landroid/view/Surface;Landroid/view/Surface;)V'),('onXrEnded','()V')]:
   assert ('Lcom/kepyur/app/PicoActivity;',n,s) in methods
 if (tools/'android-10/android.jar').exists():
  with zipfile.ZipFile(tools/'android-10/android.jar') as api:
   missing=set()
   for c,n,s in methods:
    if not c.startswith('Landroid/'):continue
    if c[1:-1]+'.class' not in api.namelist():missing.add(c)
   print('API 29 newer class references (guarded):',sorted(missing))
   assert missing <= {'Landroid/view/WindowInsetsController;','Landroid/view/WindowInsets$Type;'}
 return methods

def check(vr):
 apk=dest/('Kepyur-PICO4-'+('OpenXR' if vr else '2D')+'-'+tag+'.apk')
 out=work/('build-vr' if vr else 'build-flat')
 print(apk.name,apk.stat().st_size,hashlib.sha256(apk.read_bytes()).hexdigest())
 def capture(*a):return subprocess.check_output(a).decode('utf8','replace')
 badging=capture(bt/'aapt2.exe','dump','badging',apk)
 assert "minSdkVersion:'29'" in badging and 'android.hardware.usb.host' in badging
 assert "package: name='com.kepyur.pico"+("" if vr else ".flat")+"'" in badging
 assert "versionCode='"+vc+"' versionName='"+ver+"'" in badging
 assert "launchable-activity: name='com.kepyur.app."+('Pico' if vr else 'Main')+"Activity'" in badging
 assert "android.permission.INTERNET" not in badging
 if vr:
  manifest=capture(bt/'aapt2.exe','dump','xmltree','--file','AndroidManifest.xml',apk)
  assert 'pvr.app.type' in manifest and 'IMMERSIVE_HMD' in manifest and 'oculus' not in manifest
  assert 'pvr.display.orientation' in manifest and 'com.picovr.intent.category.VR' in manifest   # P0-1
 with zipfile.ZipFile(apk) as a:
  assert a.testzip() is None and len(set(a.namelist()))==len(a.namelist())
  methods=check_dex(a.read('classes.dex'),vr)
  libs=['libkepyur.so']+(['libopenxr_loader.so','libpico_xr.so'] if vr else [])
  assert sorted(k.split('/')[-1] for k in a.namelist() if k.endswith('.so'))==sorted(libs)
  for n in libs:
   b=a.read('lib/arm64-v8a/'+n)
   assert b[:5]==b'\x7fELF\x02' and b[18:20]==b'\xb7\x00'
   (out/n).write_bytes(b)
  if SELF_LIB:   # P0-3: a self-built library carrying pico/patches/kepyur-rowflip.patch
   assert SELF_LIB.read_bytes()==a.read('lib/arm64-v8a/libkepyur.so')
  else:
   with zipfile.ZipFile(tools/'kepyur-v0.1.0-android.apk') as up:assert up.read('lib/arm64-v8a/libkepyur.so')==a.read('lib/arm64-v8a/libkepyur.so')
 api=ndk.parent/'sysroot/usr/lib/aarch64-linux-android/29'
 def nm(path,flag):
  output=capture(ndk/'llvm-nm.exe','-D',flag,path)
  return set(l.split()[-1].split('@')[0] for l in output.splitlines() if l.strip() and not (flag=='-u' and l.split()[0]!='U'))
 for n in libs:
  src=out/n
  dep=re.findall(r'Shared library: \[(.*?)\]',capture(ndk/'llvm-readelf.exe','-d',src))
  exported=set()
  for depname in dep:exported.update(nm((out if depname in libs else api)/depname,'--defined-only'))
  missing=nm(src,'-u')-exported
  print(n,'API 29 missing strong imports',sorted(missing))
  assert not missing
  if n in ['libkepyur.so','libpico_xr.so']:
   cls='Native' if n=='libkepyur.so' else 'PicoXr'
   expected=set('Java_com_kepyur_app_'+cls+'_'+name for c,name,s in methods if c=='Lcom/kepyur/app/'+cls+';' and not name.startswith('<'))
   missing=expected-nm(src,'--defined-only')
   if n=='libkepyur.so' and not SELF_LIB:
    # P0-3: setRowFlip is exported only by a self-built library; the stock one throws UnsatisfiedLinkError
    # (caught by PicoActivity) and never gets it called.
    missing.discard('Java_com_kepyur_app_Native_setRowFlip')
   assert expected and not missing,missing
   if n=='libkepyur.so' and not SELF_LIB:
    print('Native JNI exports verified (setRowFlip optional on the stock library)')
   else:
    print(cls,len(expected),'JNI exports verified')
 # Check both signing schemes even though Android 10 itself needs only the strongest one.
 sig=capture(jdk/'java.exe','-jar',bt/'lib/apksigner.jar','verify','--verbose','--print-certs','--min-sdk-version','24',apk)
 assert 'Verified using v2 scheme (APK Signature Scheme v2): true' in sig and 'Verified using v3 scheme (APK Signature Scheme v3): true' in sig
 run(bt/'zipalign.exe','-c','-P','16','4',apk)
 print('signature v2/v3, manifest and ZIP alignment OK')
 return re.search('certificate SHA-256 digest: ([a-f0-9]+)',sig)[1]
if __name__=='__main__':
 a=check(True); b=check(False)
 assert a==b
 print('same signer',a)

