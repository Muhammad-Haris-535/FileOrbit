from pathlib import Path
from zipfile import ZipFile
from shutil import copy2,copytree,rmtree
from hashlib import file_digest
import re, sys, json

working, upstream, payload, prior_source, prior_msix = map(Path,sys.argv[1:])
native=working/'native'
package=working/'package'
app=package/'versions'/'1.2.0'
native.mkdir(exist_ok=True)
if package.exists(): raise SystemExit('Stage only into a new folder')
copytree(upstream/'bridge',native/'bridge')
copytree(payload,app)
# python-docx also ships an unpacked authoring duplicate of default.docx. The
# runtime uses the .docx archive (docx/api.py); MSIX prohibits loose _rels/*.rels.
template_dir=app/'runtime/Lib/site-packages/docx/templates'
assert (template_dir/'default.docx').is_file()
assert 'templates", "default.docx"' in (template_dir.parent/'api.py').read_text()
with ZipFile(template_dir/'default.docx') as template:
    assert template.testzip() is None and '_rels/.rels' in template.namelist()
rmtree(template_dir/'default-docx-template')
(nat_inst:=native/'installer').mkdir(exist_ok=True)
copy2(upstream/'installer'/'fileorbit.ico', nat_inst/'fileorbit.ico')
(native/'tools').mkdir(exist_ok=True)
copy2(upstream/'tools'/'write-version.py',native/'tools'/'write-version.py')
metadata=json.loads((app/'product.json').read_text())
assert metadata['version']=='1.1.4'
metadata['version']='1.2.0'
clsid='6D62A605-B1E2-45EE-AA83-72E7EF5FCE48'
metadata['bridge_clsid']='{'+clsid+'}'
for target in (native,app):
    (target/'product.json').write_text(json.dumps(metadata,indent=2)+'\n')

def replace_one(s,a,b):
    assert s.count(a)==1, a
    return s.replace(a,b,1)

with ZipFile(prior_source) as old:
    def overlay(path): return old.read('msix-manifest/overlay/'+path).decode('utf-8')
    bridge=overlay('bridge/bridge.cpp')
    # Preserve prior MSIX package-relative dispatch/isolated IPC; incorporate latest supported files.
    here=(native/'bridge/bridge.cpp').read_text()
    pattern=r'const wchar_t\* exts\[\]=\{[^}]+\};'
    latest=re.search(pattern,here)
    assert latest and len(re.findall(pattern,bridge))==1 and 'L".mp4"' in latest[0]
    (native/'bridge/bridge.cpp').write_text(re.sub(pattern,lambda _:latest[0],bridge))
    launcher=replace_one(overlay('bridge/launcher.cpp'),'const std::wstring version=L"0.2.9";','const std::wstring version=L"1.2.0";')
    launcher=replace_one(launcher,'The offline runtime could not start. Re-run FilesOrbit Setup.','The offline runtime could not start. Repair or reinstall FilesOrbit from Windows Settings or the Microsoft Store.')
    (native/'bridge/launcher.cpp').write_text(launcher)
    (native/'bridge/selection_ipc.h').write_text(overlay('bridge/selection_ipc.h'))
    (app/'fileorbit/platform.py').write_text(overlay('fileorbit/platform.py'))
    pane=app/'fileorbit/context_view.py'
    s=pane.read_text()
    s=replace_one(s,"if key=='Startup':\n            return 'Run at sign-in: '","if key=='Startup':\n            if platform.PACKAGED:\n                return 'Windows Startup settings'\n            return 'Run at sign-in: '")
    s=replace_one(s,"        elif k=='Startup':\n","""        elif k=='Startup':
            if platform.PACKAGED:
                try:
                    platform.open_startup_settings()
                except OSError as e:
                    self.close()
                    self.app.info('FilesOrbit',str(e))
                return
""")
    pane.write_text(s)
    pane=app/'fileorbit/capture_palette.py'
    s=pane.read_text()
    s=replace_one(s,'        if app.launcher and platform.WINDOWS:',"""        if platform.PACKAGED:
            ttk.Button(body,text='Open Windows Startup settings',
                       command=platform.open_startup_settings).pack(anchor='w',pady=(0,pad(10)))
        elif app.launcher and platform.WINDOWS:""")
    pane.write_text(s)

with ZipFile(prior_msix) as old:
    manifest=old.read('AppxManifest.xml').decode()
    manifest=replace_one(manifest,'Version="1.0.0.0"','Version="1.2.0.0"')
    manifest=replace_one(manifest,'MinVersion="10.0.22000.0"','MinVersion="10.0.19045.0"')
    manifest=replace_one(manifest,'versions\\0.2.9\\FileOrbitBridge.dll','versions\\1.2.0\\FileOrbitBridge.dll')
    (package/'AppxManifest.xml').write_text(manifest)
    for n in ('fileorbit.ico','Assets/StoreLogo.png','Assets/Square44x44Logo.png','Assets/Square150x150Logo.png'):
        target=package/n
        target.parent.mkdir(exist_ok=True,parents=True)
        target.write_bytes(old.read(n))
print('Prepared 1.2.0 production payload, original Store manifest lineage and images, and isolated MSIX startup, bridge, and local settings adapter.')

