"""Compile the per-user wizard from the exact portable archive."""
import hashlib
import os
from pathlib import Path
import re
import subprocess
import tempfile
from zipfile import ZipFile

import pefile

ROOT = Path(__file__).resolve().parent
CSC = Path(os.environ['WINDIR']) / 'Microsoft.NET/Framework64/v4.0.30319/csc.exe'


def runtime_requirement(portable):
    """Use the highest file version among the bundled x64 VC14 runtimes."""
    versions = []
    with ZipFile(portable) as archive:
        for entry in archive.namelist():
            if not re.fullmatch(r'(?:vcruntime140(?:_1)?|msvcp140(?:_[12])?)\.dll', Path(entry).name, re.I):
                continue
            with pefile.PE(data=archive.read(entry)) as pe:
                if pe.FILE_HEADER.Machine != 0x8664:
                    raise ValueError('Expected x64 runtime: ' + entry)
                info = pe.VS_FIXEDFILEINFO[0]
                hi, lo = info.FileVersionMS, info.FileVersionLS
                versions.append((hi >> 16, hi & 65535, lo >> 16, lo & 65535))
    return '.'.join(map(str, max(versions))) if versions else ''


def build_setup(portable, output, version, *, harness=None):
    if not re.fullmatch(r'\d+\.\d+\.\d+', version):
        raise ValueError('Expected three-part version')
    with open(portable, 'rb') as stream:
        digest = hashlib.file_digest(stream, 'sha256').hexdigest().upper()
    with tempfile.TemporaryDirectory() as temp:
        pin = Path(temp) / 'Build.cs'
        pin.write_text(
            f'[assembly:System.Reflection.AssemblyVersion("{version}.0")]\n'
            '[assembly:System.Reflection.AssemblyProduct("VK03 Studio")]\n'
            'namespace VK03StudioSetup { internal static class Build {'
            f' public const string Runtime="{runtime_requirement(portable)}";'
            f' public const string Version="{version}", Digest="{digest}";'
            '} }', encoding='ascii')
        args = [CSC, '/nologo', '/platform:x64', '/codepage:65001',
                '/win32manifest:' + str(ROOT / 'studio.manifest'),
                '/out:' + str(output), '/resource:' + str(portable) + ',studio.zip',
                '/reference:System.IO.Compression.dll', '/reference:System.Web.Extensions.dll',
                '/reference:System.Drawing.dll', '/reference:System.Windows.Forms.dll',
                '/reference:Microsoft.CSharp.dll', pin,
                *(ROOT / name for name in ['Uninstall.cs', 'Registration.cs', 'Installer.cs', 'Setup.cs'])]
        if harness:
            args[1:1] = ['/target:exe', '/main:SetupTests']
            args.append(harness)
        else:
            args[1:1] = ['/target:winexe', '/main:VK03StudioSetup.Program']
        subprocess.run(args, check=True)
