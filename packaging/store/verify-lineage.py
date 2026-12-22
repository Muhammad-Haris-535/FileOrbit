"""Read-only verification of the private FilesOrbit Store staging package."""
from pathlib import Path
from zipfile import ZipFile
from xml.etree import ElementTree as ET
import sys

before,current=map(Path,sys.argv[1:])
with ZipFile(before) as old,ZipFile(current) as new:
    oldmanifest=old.read('AppxManifest.xml')
    expected=oldmanifest.replace(b'Version="1.0.0.0"',b'Version="1.2.0.0"').replace(
        b'MinVersion="10.0.22000.0"',b'MinVersion="10.0.19045.0"').replace(
        br'versions\0.2.9\FileOrbitBridge.dll',br'versions\1.2.0\FileOrbitBridge.dll')
    assert new.read('AppxManifest.xml')==expected
    ns={'a':'http://schemas.microsoft.com/appx/manifest/foundation/windows10',
        'd':'http://schemas.microsoft.com/appx/manifest/desktop/windows10'}
    tree=ET.fromstring(expected)
    previous_identity=dict(ET.fromstring(oldmanifest).find('./a:Identity',ns).attrib)
    previous_identity['Version']='1.2.0.0'
    assert tree.find('./a:Identity',ns).attrib==previous_identity
    assert previous_identity['ProcessorArchitecture']=='x64'
    assert tree.find('./a:Properties/a:PublisherDisplayName',ns).text=='Muhammad-Haris'
    assert tree.find('.//d:StartupTask',ns).get('Enabled')=='false'
    for k in ('fileorbit.ico','Assets/StoreLogo.png','Assets/Square44x44Logo.png','Assets/Square150x150Logo.png'):
        assert old.read(k)==new.read(k),k
    assert new.read('FileOrbit.exe')==new.read('FilesOrbitStartup.exe')
    names=new.namelist()
    prefix='versions/1.2.0/'
    assert all(n.startswith(prefix) for n in names if n.startswith('versions/'))
    assert prefix+'video-tools/ffmpeg.exe' in names
    assert prefix+'fileorbit/feedback.py' in names
print('Exact prior Store identity/Publisher/COM/startup retained, x64 package 1.2.0.0; manifest target Windows 10 22H2 + Windows 11. Native behavior still unverified.')

