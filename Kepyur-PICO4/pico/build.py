# Kepyur PICO 4 port (unofficial fork of gilankpam/kepyur v0.1.0), SPDX-License-Identifier: GPL-2.0-only.
# Modified 2026-12-19..2026-12-26 for the PICO 4 port (see PICO.md and the changelog).
"""Windows standalone build. See PICO.md. No Android Studio or global config changes."""
from pathlib import Path
import os, sys, subprocess, zipfile, hashlib, secrets, shutil, json
root=Path(__file__).resolve().parents[1]
os.chdir(root)
tools=Path(os.environ.get("KEPYUR_TOOLS",root.parent/'work/tools')).resolve()
dest=Path(os.environ.get("KEPYUR_OUT",root.parent/'outputs')).resolve()
work=tools.parent
bt=tools/'android-15'
jdk=next(tools.glob('jdk17*/bin'))
kt=tools/'kotlinc/lib'
jar=tools/'android-35/android.jar'
ndk=tools/'android-ndk-r28c/toolchains/llvm/prebuilt/windows-x86_64/bin'
xr=tools/'xr'
main=Path("android/app/src/main")
pico=Path("android/app/src/pico")
ver="0.1.0-pico.8"
tag="0.1.0-p8"
vc="108"
# PICO 4 port v2 (P0-3): optional self-built receiver library carrying pico/patches/kepyur-rowflip.patch.
# Unset: the stock libkepyur.so from the official APK is used after its SHA-256 check.
SELF_LIB=Path(os.environ['KEPYUR_LIB']).resolve() if os.environ.get('KEPYUR_LIB') else None
def run(*args):
 print('>',Path(args[0]).name,' '.join(str(a) for a in args[1:])[:122],flush=True)
 subprocess.run([str(a) for a in args],check=True)
def java(*args):run(jdk/'java.exe','-Dfile.encoding=UTF-8','-Xmx1536m',*args)
def cp(*args):return os.pathsep.join(map(str,args))
def compilekt(out,classpath,files):
 java('-cp',kt/'*','org.jetbrains.kotlin.cli.jvm.K2JVMCompiler','-no-stdlib','-no-reflect','-jvm-target','1.8','-cp',cp(kt/'kotlin-stdlib.jar',classpath),'-d',out,*files)
def buildxr(out):
 assert (Path('native/pico/pico_jni.cpp').is_file() and Path('native/pico/xr_screen.cpp').is_file())
 run(ndk/'clang++.exe','--target=aarch64-linux-android29','-shared','-static-libstdc++','-fPIC','-std=c++20','-O2','-Wall','-Wextra','-Wno-missing-field-initializers','-Wl,-z,max-page-size=16384','-Wl,--no-undefined','-Wl,-soname,libpico_xr.so','-Wl,--build-id=sha1','-s','-Inative','-I'+str(xr/'prefab/modules/headers/include'),*sorted(Path('native/pico').glob('*.cpp')),'-L'+str(xr/'jni/arm64-v8a'),'-lopenxr_loader','-landroid','-lEGL','-lGLESv3','-llog','-o',out/'libpico_xr.so')
def sign(unsigned,output):
 key=work/'local-test.p12'
 pwd=work/'local-test.password'
 if not key.exists():
  pwd.write_text(secrets.token_hex(24),encoding='ascii')
  run(jdk/'keytool.exe','-genkeypair','-storetype','PKCS12','-alias','kep-pico-local','-keyalg','RSA','-keysize','3072','-validity','7300','-keystore',key,'-storepass:file',pwd,'-dname','CN=Kepyur PICO Local Test')
 java('-jar',bt/'lib/apksigner.jar','sign','--ks',key,'--ks-pass','file:'+str(pwd),'--out',output,'--min-sdk-version','24','--v2-signing-enabled','true','--v3-signing-enabled','true','--v4-signing-enabled','false',unsigned)
 java('-jar',bt/'lib/apksigner.jar','verify','--verbose','--print-certs',output)
 run(bt/'zipalign.exe','-c','-P','16','4',output)
def build(mode):
 vr=mode=='vr'
 out=work/('build-'+mode)
 out.mkdir(parents=True,exist_ok=True);dest.mkdir(exist_ok=True)
 app='com.kepyur.pico'+('' if vr else '.flat')
 manifest=(pico if vr else main)/'AndroidManifest.xml'
 text=manifest.read_text('utf8').replace('<manifest ', '<manifest package="com.kepyur.app" ',1).replace('android:label="Kepyur"','android:label="Kepyur 2D"')
 (out/'AndroidManifest.xml').write_text(text,encoding='utf8')
 run(bt/'aapt2.exe','compile','--dir',main/'res','-o',out/'resources.zip')
 run(bt/'aapt2.exe','link','-I',jar,'--manifest',out/'AndroidManifest.xml','--rename-manifest-package',app,'--min-sdk-version','29','--target-sdk-version','35','--version-code',vc,'--version-name',ver,'--java',out/'gen','-o',out/'base.apk',out/'resources.zip')
 run(jdk/'javac.exe','--release','8','-d',out/'resclasses',*list((out/'gen').rglob('R.java')))
 run(jdk/'jar.exe','cf',out/'res.jar','-C',out/'resclasses','.')
 files=list((main/'java').rglob('*.kt'))
 if vr:files+=list((pico/'java').rglob('*.kt'))
 compilekt(out/'app.jar',cp(jar,out/'res.jar'),files)
 if mode=='test':
  libs=[tools/x for x in ['junit-4.13.2.jar','hamcrest-core-1.3.jar','json-20240303.jar']]
  tests=list(Path('android/app/src/test/java').rglob('*.kt'))+list(Path('pico/tests').glob('*.kt'))
  compilekt(out/'tests.jar',cp(out/'app.jar',*libs,jar),tests)
  java('-cp',cp(out/'tests.jar',out/'app.jar',kt/'kotlin-stdlib.jar',*libs,jar),'org.junit.runner.JUnitCore',*['com.kepyur.app.'+f.stem for f in tests])
  return
 if vr:buildxr(out)
 java('-cp',bt/'lib/d8.jar','com.android.tools.r8.D8','--release','--min-api','29','--lib',jar,'--output',out/'dex.zip',out/'app.jar',out/'res.jar',kt/'kotlin-stdlib.jar')
 apk=out/'unpacked.apk'
 shutil.copyfile(out/'base.apk',apk)
 with zipfile.ZipFile(apk,'a',compression=zipfile.ZIP_DEFLATED) as z,zipfile.ZipFile(out/'dex.zip') as dex:
  for name in dex.namelist():
   if name.endswith('.dex'):z.writestr(name,dex.read(name))
  so='lib/arm64-v8a/libkepyur.so'
  if SELF_LIB:
   assert SELF_LIB.is_file() and SELF_LIB.name=='libkepyur.so', SELF_LIB
   print('libkepyur.so: self-built ->',SELF_LIB,flush=True)
   z.writestr(so,SELF_LIB.read_bytes())
  else:
   phone=tools/'kepyur-v0.1.0-android.apk'
   assert hashlib.sha256(phone.read_bytes()).hexdigest()=='b1621b55650a68166c967e0baeb0ef93f0ad851e1fe203a93bb2866788fa763b'
   with zipfile.ZipFile(phone) as upstream:
    z.writestr(so,upstream.read(so))
  if vr:
   for lib in (out/'libpico_xr.so',xr/'jni/arm64-v8a/libopenxr_loader.so'):
    z.write(lib,'lib/arm64-v8a/'+lib.name)
  for f in ('LICENSE','THIRD_PARTY_NOTICES.md','pico/NOTICE.txt'):
   z.write(f,'assets/'+Path(f).name)
  z.write(xr/'META-INF/LICENSE','assets/Apache-2.0.txt')
 run(bt/'zipalign.exe','-f','-P','16','4',apk,out/'aligned.apk')
 output=dest/('Kepyur-PICO4-'+('OpenXR' if vr else '2D')+'-'+tag+'.apk')
 sign(out/'aligned.apk',output)
 print('APK',output,hashlib.sha256(output.read_bytes()).hexdigest())
if __name__=='__main__':
 for mode in sys.argv[1:] or ('vr','flat','test'):
  if mode not in ('vr','flat','test'):raise ValueError(mode)
  build(mode)

