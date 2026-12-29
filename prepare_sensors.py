"""Restore the pinned .NET Framework dependencies from an official release."""
from pathlib import Path
import hashlib
import json
import sys
import urllib.request
import zipfile

SOURCE='https://github.com/LibreHardwareMonitor/LibreHardwareMonitor/releases/download/v0.9.6/LibreHardwareMonitor.zip'
ZIP_SHA='086d9f1b5a99e643edc2cfaaac16051685b551e4c5ac0b32a57c58c0e529c001'
ROOT=Path(__file__).resolve().parent
FOLDER=ROOT/'sensors'


def digest(data):
    return hashlib.sha256(data).hexdigest()


def prepare(archive=None):
    pins=json.loads((FOLDER/'libraries.json').read_text(encoding='utf-8'))
    missing=[]
    for name,sha in pins.items():
        if not name.endswith('.dll') or Path(name).name!=name:
            raise ValueError('Unexpected dependency')
        path=FOLDER/name
        if not path.exists():
            missing.append(path)
        elif digest(path.read_bytes())!=sha:
            raise RuntimeError('Unexpected library hash: '+name)
    if missing:
        if not archive:
            archive=ROOT/'build'/'LibreHardwareMonitor-0.9.6.zip'
            archive.parent.mkdir(exist_ok=True)
            if not archive.exists():
                with urllib.request.urlopen(SOURCE,timeout=45) as response:
                    blob=response.read(12*1024*1024)
                if digest(blob)!=ZIP_SHA:
                    raise RuntimeError('Unexpected archive hash')
                archive.write_bytes(blob)
        if digest(archive.read_bytes())!=ZIP_SHA:
            raise RuntimeError('Unexpected archive hash')
        with zipfile.ZipFile(archive) as z:
            for path in missing:
                blob=z.read(path.name)
                if digest(blob)!=pins[path.name]:
                    raise RuntimeError('Unexpected library: '+path.name)
                path.write_bytes(blob)
    return list(pins)


def record_collector():
    # Frozen into the application at build time, never generated at app startup.
    names=prepare()+['StudioSensors.exe','StudioSensors.exe.config']
    pins={name:digest((FOLDER/name).read_bytes()) for name in names}
    setup=digest((FOLDER/'StudioBoardSetup.exe').read_bytes())
    (ROOT/'_sensor_pins.py').write_text('PINS='+repr(pins)+chr(10)+'SETUP_SHA256='+repr(setup)+chr(10),encoding='ascii')


if __name__=='__main__' and sys.argv[1:]==['--record-collector']:
    record_collector()
elif __name__=='__main__':
    print('Verified sensor libraries:',len(prepare(Path(sys.argv[1]) if len(sys.argv)>1 else None)))
