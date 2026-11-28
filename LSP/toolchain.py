"""Bind native navigation to one RAD installation and its project configuration."""
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
from urllib.parse import unquote
from indexed import path_from_uri
from index_context import expand_variables


def native_configuration(delphi_root, executable, settings_file, workspace, env=None):
    root = Path(delphi_root).resolve()
    executable = Path(executable or root / 'bin' / 'DelphiLSP.exe').resolve()
    if not executable.is_relative_to(root) or not executable.is_file():
        raise ValueError('DelphiLSP must be an executable inside the selected Delphi installation')
    if not (root / 'bin' / 'rsvars.bat').is_file():
        raise ValueError('Selected Delphi installation has no bin/rsvars.bat')
    if settings_file is None:
        candidates = sorted(workspace.glob('*.delphilsp.json'))
        if len(candidates) != 1:
            raise ValueError('Pass --settings with the selected IDE project .delphilsp.json (missing or ambiguous)')
        settings_file = candidates[0]
    config = json.loads(Path(settings_file).read_text(encoding='utf-8-sig'))
    settings = config.get('settings')
    if not isinstance(settings, dict) or not settings.get('project') or not settings.get('dccOptions'):
        raise ValueError('Expected IDE-generated settings with project and dccOptions')
    project = path_from_uri(settings['project']).resolve()
    if not project.is_relative_to(workspace.resolve()):
        raise ValueError('Native compiler project is outside the selected workspace/worktree')
    if env is not None:
        settings['dccOptions'] = expand_variables(settings['dccOptions'], root, project, env)
        browse = settings.get('browsingPaths', [])
        if not isinstance(browse, list) or any(not isinstance(value, str) for value in browse):
            raise ValueError('settings.browsingPaths must be an array of paths')
        resolved = []
        for value in browse:
            value = str(path_from_uri(value)) if value.startswith('file:') else value
            path = Path(expand_variables(value, root, project, env))
            if not path.is_absolute():
                path = project.parent / path
            resolved.append(path.resolve().as_uri())
        settings['browsingPaths'] = resolved
    dll = (executable.parent / settings.get('dllname', '')).resolve()
    if not settings.get('dllname') or not dll.is_relative_to(root) or not dll.is_file():
        raise ValueError('Compiler DLL is missing or outside the selected IDE')
    def machine(path):
        with path.open('rb') as stream:
            if stream.read(2) != b'MZ':
                raise ValueError('Expected Windows PE executable/compiler DLL')
            stream.seek(60)
            offset = int.from_bytes(stream.read(4), 'little')
            stream.seek(offset)
            if stream.read(4) != b'PE\0\0':
                raise ValueError('Invalid PE header')
            return int.from_bytes(stream.read(2), 'little')
    if machine(executable) != machine(dll):
        raise ValueError('Native DelphiLSP and compiler DLL architectures do not match')
    # Detect accidentally mixed IDE/compiler/DCU/source paths before starting.
    text = unquote(json.dumps(config).replace('\\\\', '\\')).replace('/', '\\')
    versions = re.findall(re.escape(str(root.parent)) + r'\\(\d+\.\d+)', text, re.I)
    metadata = (root / 'bin' / 'rsvars.bat').read_text(encoding='utf-8-sig', errors='replace')
    match = re.search(r'(?im)^@?SET BDSCOMMONDIR=.*[\\/](\d+\.\d+)', metadata)
    ide_version = match.group(1) if match else root.name
    versions += re.findall(r'(?i)(?:Embarcadero[^\r\n";]*?Studio|[\\/]Studio)[\\/](\d+\.\d+)', text)
    if any(version != ide_version for version in versions):
        raise ValueError('Project configuration references another RAD Studio installation')
    target = 'win64' if re.match(r'dcc64\d+N?\.dll$', dll.name, re.I) else (
        'win32' if re.match(r'dcc32\d+\.dll$', dll.name, re.I) else None)
    libraries = re.findall(re.escape(str(root)) + r'\\lib\\(win32|win64)(?:\\|[";])', text, re.I)
    if target and any(platform.casefold() != target for platform in libraries):
        raise ValueError('Compiler target and selected IDE Win32/Win64 DCU library paths do not match')
    browse = settings.setdefault('browsingPaths', [])
    if not isinstance(browse, list):
        raise ValueError('settings.browsingPaths must be an array')
    for path in [workspace, *[root / 'source' / p for p in ('rtl/common', 'rtl/sys', 'rtl/win', 'vcl', 'fmx')]]:
        if path.is_dir() and path.as_uri() not in browse:
            browse.append(path.as_uri())
    return executable, config


def child_environment(root):
    """rsvars changes only a child environment, never this app or the global PATH."""
    root = Path(root).resolve()
    env = {key: value for key, value in os.environ.items()
           if key.upper() != 'PATH' and not key.upper().startswith(('BDS', 'DCC_', 'MSBUILD'))}
    windows = Path(os.environ.get('SystemRoot', r'C:\Windows'))
    env['PATH'] = os.pathsep.join(map(str, [root / 'bin', windows / 'System32', windows,
                                          windows / 'System32' / 'Wbem']))
    env['DELPHI_LOOKUP_RSVARS'] = str(root / 'bin' / 'rsvars.bat')
    with tempfile.TemporaryDirectory(prefix='delphi-lookup-env-') as temp:
        wrapper = Path(temp) / 'environment.cmd'
        wrapper.write_text('@echo off\ncall "%DELPHI_LOOKUP_RSVARS%" >nul\nif errorlevel 1 exit /b 1\nset\n', encoding='ascii')
        result = subprocess.run([str(windows / 'System32' / 'cmd.exe'), '/u', '/d', '/c', str(wrapper)],
                                env=env, capture_output=True, timeout=30, check=True, creationflags=subprocess.CREATE_NO_WINDOW)
    env.pop('DELPHI_LOOKUP_RSVARS', None)
    for line in result.stdout.decode('utf-16-le').splitlines():
        if '=' in line and not line.startswith('='):
            key, value = line.split('=', 1)
            env[key] = value
    env.pop('DELPHI_LOOKUP_RSVARS', None)
    if Path(env.get('BDS', '')).resolve() != root:
        raise ValueError('rsvars.bat did not select the requested Delphi installation')
    return env
