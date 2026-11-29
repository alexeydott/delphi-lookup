"""One resolved IDE/project configuration shared by native and indexed parsing."""
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

from indexed import path_from_uri, source_text

PREDEFINED = '''DCC MSWINDOWS WINDOWS WIN32 WIN64 CPU32 CPU64 CPU32BITS CPU64BITS CPU386 CPUX86 CPUX64
CPUARM CPUARM32 CPUARM64 POSIX POSIX32 POSIX64 LINUX LINUX32 LINUX64
MACOS MACOS32 MACOS64 OSX OSX64 IOS IOS64 ANDROID ANDROID32 ANDROID64 FPC FREEPASCAL
CONSOLE NATIVECODE CONDITIONALEXPRESSIONS UNICODE MANAGED_RECORD AUTOREFCOUNT
NEXTGEN ALIGN_STACK ASSEMBLER EXTERNALLINKER ELF PIC WEAKREF WEAKINSTREF
WEAKINTFREF UNDERSCOREIMPORTNAME PC_MAPPED_EXCEPTIONS ARM_NO_VFP_USE
FRAMEWORK_VCL FRAMEWORK_FMX ENDIAN_LITTLE ENDIAN_BIG'''.split()


def expand_variables(value, root, project, env):
    variables = {k.upper(): v for k, v in env.items()}
    variables.update(BDS=str(root), PROJECTDIR=str(project.parent))
    def replace(match):
        key = (match[1] or match[2]).upper()
        if key not in variables:
            raise ValueError('Unresolved project environment variable: ' + key)
        return variables[key]
    previous = None
    for _ in range(8):
        if value == previous:
            break
        previous, value = value, re.sub(r'\$\(([^)]+)\)|%([^%]+)%', replace, value)
    if '$(' in value or re.search(r'%[^%]+%', value):
        raise ValueError('Unresolved project path: ' + value)
    return value


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':'),
                                     ensure_ascii=True).encode()).hexdigest()


def tokens(command):
    """DCC quoting joins -I\"a b\";\"c d\" into a single option, without a shell."""
    result, current, quoted = [], [], False
    for char in command:
        if char == '"':
            quoted = not quoted
        elif char.isspace() and not quoted:
            if current:
                result.append(''.join(current)); current = []
        else:
            current.append(char)
    if quoted:
        raise ValueError('Unclosed quote in dccOptions')
    if current:
        result.append(''.join(current))
    return result


def platform_for_dll(name):
    if re.fullmatch(r'dcc64\d+N?\.dll', name, re.I):
        return 'Win64'
    if re.fullmatch(r'dcc32\d+\.dll', name, re.I):
        return 'Win32'
    raise ValueError('Cannot determine the target platform from the selected compiler DLL')


def compiler_defines(root, platform, env, defines, conditional_options):
    """Ask the selected compiler, not the compiler that built the indexer."""
    compiler = root / 'bin' / ('dcc64.exe' if platform == 'Win64' else 'dcc32.exe')
    if not compiler.is_file():
        raise ValueError('Selected IDE has no compiler for ' + platform)
    options = dict(env=env, capture_output=True, timeout=30,
                   creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
    with tempfile.TemporaryDirectory(prefix='delphi-context-') as temp:
        banner = subprocess.run([str(compiler)], cwd=temp, **options)
        match = re.search(rb'compiler version (\d+\.\d+)', banner.stdout + banner.stderr, re.I)
        if not match:
            raise ValueError('Cannot read the selected Delphi compiler version')
        version = float(match[1])
        names = sorted(set(PREDEFINED + defines + ['VER' + str(round(version * 10))]))
        source = Path(temp) / 'LookupContextProbe.pas'
        switch_names = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ'
        switch_probe = '\n'.join(
            "{$IFOPT %s+}{$MESSAGE HINT 'LOOKUP_SWITCH=%s+'}{$ELSE}{$IFOPT %s-}{$MESSAGE HINT 'LOOKUP_SWITCH=%s-'}{$ELSE}{$MESSAGE HINT 'LOOKUP_SWITCH=%s?'}{$ENDIF}{$ENDIF}" % (name, name, name, name, name)
            for name in switch_names)
        source.write_text('unit LookupContextProbe; interface\n' + switch_probe + '\n' + '\n'.join(
            "{$IFDEF %s}{$MESSAGE HINT 'LOOKUP_DEFINE=%s'}{$ENDIF}" % (name, name)
            for name in names) + '\nimplementation end.\n', encoding='ascii')
        command = [str(compiler), '--no-config', '-B', '-H+', '-U' + str(root / 'lib' / platform.lower() / 'release'),
                   '-N0' + temp, '-E' + temp, *conditional_options]
        run = subprocess.run(command + [str(source)], cwd=temp, **options)
        if run.returncode:
            raise ValueError('Selected compiler could not resolve its predefined symbols')
        actual = sorted(set(re.findall(rb'LOOKUP_DEFINE=([A-Z0-9_]+)', run.stdout + run.stderr)))
        actual = [name.decode() for name in actual]
        if platform.upper() not in actual or ({'WIN32', 'WIN64'} <= set(actual)):
            raise ValueError('Project defines contradict the selected compiler target')
        option_states = sorted(set(value.decode() for value in re.findall(rb'LOOKUP_SWITCH=([A-Z][+?-])', run.stdout + run.stderr)))
        if len(option_states) != len(switch_names):
            raise ValueError('Selected compiler could not resolve conditional switches')
        return version, actual, option_states


@dataclass(frozen=True)
class IndexContext:
    # JSON is the immutable snapshot; each consumer receives its own decoded copy.
    serialized: str

    @property
    def data(self):
        return json.loads(self.serialized)

    @property
    def fingerprint(self):
        return hashlib.sha256(self.serialized.encode()).hexdigest()

    @classmethod
    def resolve(cls, root, config, workspace, env, settings_file=None):
        root, workspace = Path(root).resolve(), Path(workspace).resolve()
        settings = config['settings']
        project = path_from_uri(settings['project']).resolve()
        platform = platform_for_dll(settings['dllname'])
        def expand(value):
            return expand_variables(value, root, project, env)

        def paths(values):
            output, seen = [], set()
            for value in values:
                # URI percent escapes are not environment-variable delimiters.
                value = str(path_from_uri(value)) if value.startswith('file:') else value
                path = Path(expand(value))
                if path.drive and not path.is_absolute():
                    raise ValueError('Drive-relative project paths must be resolved by the IDE')
                if not path.is_absolute():
                    path = project.parent / path
                path = path.resolve()
                try:
                    relative = path.relative_to(root.parent)
                except ValueError:
                    relative = None
                if relative and relative.parts and re.fullmatch(r'\d+\.\d+', relative.parts[0]) and relative.parts[0] != root.name:
                    raise ValueError('Resolved project path references another RAD Studio installation')
                try:
                    library = path.relative_to(root / 'lib')
                except ValueError:
                    library = None
                if library and library.parts and library.parts[0].casefold() in ('win32', 'win64') and library.parts[0].casefold() != platform.casefold():
                    raise ValueError('Resolved IDE library path contradicts the selected target platform')
                if str(path).casefold() not in seen:
                    output.append(str(path)); seen.add(str(path).casefold())
            return output

        args = tokens(expand(settings['dccOptions']))
        defines, includes, search, namespaces, switches, conditional_options = [], [], [], [], [], []
        index = 0
        while index < len(args):
            option = args[index]; index += 1
            if option.startswith('@'):
                raise ValueError('Expand DCC response files in the IDE settings before indexing')
            kind = next((key for key in ('-NS', '-D', '-I', '-U') if option.upper().startswith(key)), None)
            if kind:
                value = option[len(kind):]
                if not value:
                    if index == len(args):
                        raise ValueError('Missing value for ' + kind)
                    value = args[index]; index += 1
                parts = [part for part in value.split(';') if part]
                {'-D': defines, '-I': includes, '-U': search, '-NS': namespaces}[kind].extend(parts)
                if kind == '-D':
                    conditional_options.append('-D' + value)
            elif re.fullmatch(r'-\$[A-Za-z][+-]', option):
                switches.append(option)
                conditional_options.append(option)
            elif option.upper() in ('-CC', '-CG'):
                switches.append(option.upper())
                conditional_options.append(option.upper())
            elif option.lower().startswith('--framework:'):
                conditional_options.append(option)
        defines = sorted(set(name.upper() for name in defines))
        if any(not re.fullmatch(r'[A-Z_][A-Z0-9_]*', name) for name in defines):
            raise ValueError('Invalid conditional symbol in dccOptions')
        version, actual, option_states = compiler_defines(root, platform, env, defines, conditional_options)
        data = dict(schemaVersion=1, delphiRoot=str(root), workspace=str(workspace),
            project=str(project), compilerVersion=version, rtlVersion=version, platform=platform,
            defines=actual, inheritCompilerDefines=False, conditionalSwitches=option_states, includePaths=paths(includes), searchPaths=paths(search),
            browsingPaths=paths(settings.get('browsingPaths', [])), unitScopeNames=namespaces,
            compilerSwitches=switches, nativeConfigurationHash=digest(config))
        candidates = [Path(settings_file)] if settings_file else list(workspace.glob('*.delphilsp.json'))
        sources = candidates + [project.with_suffix('.dproj')]
        sources += [root / 'bin' / ('dcc64.exe' if platform == 'Win64' else 'dcc32.exe')]
        data['configurationFiles'] = {str(path.resolve()): hashlib.sha256(path.read_bytes()).hexdigest()
                                      for path in sources if path.is_file()}
        return cls(json.dumps(data, sort_keys=True, ensure_ascii=True, separators=(',', ':')))

    def with_dependencies(self, files):
        """Track include contents, including inactive branches, for safe invalidation."""
        data = self.data
        for file, checksum in data.get('configurationFiles', {}).items():
            path = Path(file)
            if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != checksum:
                raise ValueError('Project configuration changed; regenerate IDE settings and reconnect')
        roots = [Path(p) for p in data['includePaths'] + data['searchPaths'] + data['browsingPaths']]
        seen, dependencies = set(), {}
        def visit(path, include=False):
            path = Path(path).resolve()
            key = str(path).casefold()
            if key in seen:
                return
            seen.add(key)
            if include:
                dependencies[str(path)] = hashlib.sha256(path.read_bytes()).hexdigest()
            text = source_text(path)
            for match in re.finditer(r'\{\$\s*(?:I|INCLUDE)\s+([^}\r\n]+)\}|\(\*\$\s*(?:I|INCLUDE)\s+([^*\r\n]+)\*\)', text, re.I):
                name = (match[1] or match[2]).strip().strip("'\"")
                if name in ('+', '-'):
                    continue
                name = name.replace('*', path.stem)
                candidates = [path.parent / name] + [root / name for root in roots]
                for candidate in candidates:
                    if candidate.is_file():
                        visit(candidate, True); break
                else:
                    dependencies[str(path.parent / name)] = 'missing'
        for file in files:
            visit(file)
        data['includeDependencies'] = dependencies
        return IndexContext(json.dumps(data, sort_keys=True, ensure_ascii=True, separators=(',', ':')))
