"""Real compiler/indexer checks with isolated, anonymous project configurations."""
from contextlib import closing
import copy
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / 'LSP'))
from index_context import IndexContext, tokens
from toolchain import child_environment, native_configuration

RAD = Path(os.environ.get('DELPHI_LOOKUP_TEST_IDE', r'D:\Embarcadero RAD Studio\23.0'))


class ContextTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.env = child_environment(RAD)

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='lookup-target-')
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.root = self.base / 'Project with spaces'
        self.root.mkdir()
        self.includes = self.base / 'Selected includes'
        self.includes.mkdir()
        self.search = self.base / 'Selected sources'
        self.search.mkdir()
        self.project = self.root / 'Example.dpr'
        self.project.write_text('program Example; begin end.', encoding='utf-8')
        self.db = self.base / 'symbols.db'
        (self.includes / 'flags.inc').write_text('{$I nested.inc}\n{$DEFINE FROM_SELECTED_INCLUDE}', encoding='utf-8')
        (self.search / 'nested.inc').write_text('{$DEFINE NESTED_SELECTED}', encoding='utf-8')
        self.config = {'settings': {'project': self.project.as_uri(), 'dllname': 'dcc32290.dll',
            'dccOptions': '-DPROJECT_FLAG -NSSystem;Winapi -I"' + str(self.includes) +
                          '" -U"' + str(self.search) + '" -$O-',
            'browsingPaths': [self.search.as_uri()]}}
        # Enough independent files for the real incremental parallel parser.
        self.files = []
        for i in range(8):
            path = self.root / ('Target%d.pas' % i)
            path.write_text('unit Target%d; {$I flags.inc} interface\n'
                '{$IFDEF PROJECT_FLAG}{$IFDEF FROM_SELECTED_INCLUDE}{$IFDEF NESTED_SELECTED}\n'
                '{$IFDEF WIN32}type TChosen32_%d=class end;{$ENDIF}\n'
                '{$IFDEF WIN64}type TChosen64_%d=class end;{$ENDIF}\n'
                '{$ENDIF}{$ENDIF}{$ENDIF}\n'
                '{$IFDEF NEVER_ENABLED}type TInactive_%d=class end;{$ENDIF}\n'
                '{$IF CompilerVersion >= 37}type TVersion37_%d=class end;{$ELSE}type TVersion36_%d=class end;{$IFEND}\n'
                'implementation const CompilerSelected%d=CompilerVersion; end.' % (i, i, i, i, i, i, i), encoding='utf-8')
            self.files.append(path)

    def context(self, config=None, root=RAD):
        env = self.env if root == RAD else child_environment(root)
        return IndexContext.resolve(root, config or self.config, self.root, env).with_dependencies(self.files)

    def run_index(self, context, *args, success=True):
        manifest = self.base / 'context.json'
        manifest.write_text(context.serialized, encoding='utf-8')
        result = subprocess.run([str(REPO / 'delphi-indexer.exe'), str(self.root),
            '--no-config', '--database', str(self.db), '--index-context', str(manifest), *args],
            capture_output=True, timeout=60)
        self.assertEqual(result.returncode == 0, success,
                         (result.stdout + result.stderr).decode('utf-8', errors='replace'))
        return result

    def names(self):
        with closing(sqlite3.connect(self.db)) as conn:
            return {row[0] for row in conn.execute('SELECT name FROM symbols')}

    def test_ast_diagnostics_apply_the_resolved_context(self):
        context = self.context()
        context_file = self.base / 'diagnostic-context.json'
        context_file.write_text(context.serialized, encoding='utf-8')
        manifest = self.base / 'diagnostic-files.txt'
        manifest.write_text('\n'.join(map(str, self.files)) + '\n', encoding='utf-8')
        report = self.base / 'diagnostics.jsonl'
        run = subprocess.run([str(REPO / 'Tests' / 'ASTCoverage.exe'), str(manifest),
            str(report), '--diagnostics', '--index-context', str(context_file)],
            capture_output=True, timeout=60)
        self.assertEqual(run.returncode, 0, (run.stdout + run.stderr).decode(errors='replace'))
        rows = [json.loads(line) for line in report.read_text(encoding='utf-8-sig').splitlines()]
        self.assertEqual(len(rows), len(self.files))
        self.assertTrue(all(row['mode'] == 'full' and row['error'] == '' for row in rows))
        self.assertTrue(all(row['contextFingerprint'] == context.fingerprint for row in rows))

    def explicit_context(self, **overrides):
        data = self.context().data
        compiler = RAD / 'bin/dcc32.exe'
        import hashlib
        data.update(schemaVersion=2, compilerKind='explicit', sourceCompiler=str(compiler),
                    inheritCompilerDefines=False, defines=['PROJECT_FLAG'],
                    conditionalSwitches=['R+'], conditionalValues=['INPUT_LEVEL=7'],
                    externalDeclarations={'AvailableExternal': True},
                    configurationFiles={str(compiler): hashlib.sha256(compiler.read_bytes()).hexdigest()})
        data.pop('delphiRoot')
        data.update(overrides)
        return IndexContext(json.dumps(data, sort_keys=True, separators=(',', ':')))

    def test_explicit_profile_has_no_host_or_delphi_symbol_leakage(self):
        source = self.files[0]
        source.write_text('unit Target0; interface '
            '{$IFDEF UNICODE}invalid !!!{$ENDIF}'
            '{$IFDEF WIN64}invalid !!!{$ENDIF}'
            '{$IF (INPUT_LEVEL>=7) and DECLARED(AvailableExternal)}'
            '{$IFOPT R+}type TExplicitSelected=class end;{$ENDIF}{$IFEND}'
            'implementation const BodyRetained=1; end.', encoding='utf-8')
        self.run_index(self.explicit_context())
        self.assertTrue({'TExplicitSelected', 'BodyRetained'} <= self.names())

    def test_explicit_context_switch_change_invalidates_cached_branches(self):
        self.files[0].write_text('unit Target0; interface {$IFOPT R+}'
            'type TChecked=class end;{$ELSE}type TUnchecked=class end;{$ENDIF}'
            'implementation end.', encoding='utf-8')
        self.run_index(self.explicit_context())
        self.assertIn('TChecked', self.names())
        self.run_index(self.explicit_context(conditionalSwitches=['R-']))
        self.assertIn('TUnchecked', self.names())
        self.assertNotIn('TChecked', self.names())

    def test_explicit_context_rejects_unverified_or_inherited_compiler(self):
        self.run_index(self.explicit_context(inheritCompilerDefines=True), success=False)
        self.run_index(self.explicit_context(configurationFiles={}), success=False)
        self.run_index(self.explicit_context(conditionalValues=['TRUE=1']), success=False)
        self.run_index(self.explicit_context(externalDeclarations={'Example': 'false'}), success=False)

    def test_fpc_macros_keep_physical_names_and_implementation(self):
        self.files[0].write_text('unit Target0; {$macro on}{$define API:=cdecl; external LibraryName}'
            'interface const LibraryName=\'example\'; procedure Visible; API; '
            'implementation const AfterExpansion=17; end.', encoding='utf-8')
        self.run_index(self.explicit_context(fpcSyntax=True, sourceMode='objfpc'))
        self.assertTrue({'Visible', 'AfterExpansion'} <= self.names())
        with closing(sqlite3.connect(self.db)) as conn:
            row = conn.execute("SELECT selection_span FROM symbols WHERE name='Visible'").fetchone()
            span = json.loads(row[0])
            text = self.files[0].read_text(encoding='utf-8')
            self.assertEqual(text[span['startOffset']:span['endOffset']], 'Visible')

    def test_compiler_include_values_invalidate_cached_text(self):
        self.files[0].write_text('unit Target0; interface {$if defined PROJECT_FLAG}'
            'const BuildStamp={$I %FPCVERSION%};{$endif} implementation end.', encoding='utf-8')
        self.run_index(self.explicit_context(fpcSyntax=True, includeValues=['FPCVERSION=1.2.3']))
        self.run_index(self.explicit_context(fpcSyntax=True, includeValues=['FPCVERSION=4.5.6']))
        with closing(sqlite3.connect(self.db)) as conn:
            fingerprint = conn.execute("SELECT value FROM metadata WHERE key='index_context_fingerprint'").fetchone()[0]
            expected = self.explicit_context(fpcSyntax=True, includeValues=['FPCVERSION=4.5.6']).fingerprint
            self.assertEqual(fingerprint, expected)
            self.assertIn('BuildStamp', self.names())

    def test_generated_name_is_searchable_without_invented_selection(self):
        self.files[0].write_text('unit Target0;{$macro on}{$define SYMBOL_NAME:=GeneratedLookup}'
            'interface function SYMBOL_NAME:Integer;cdecl;external \'example\';'
            'implementation end.', encoding='utf-8')
        self.run_index(self.explicit_context(fpcSyntax=True))
        result = subprocess.run([str(REPO / 'delphi-lookup.exe'), 'GeneratedLookup',
            '--no-config', '--database', str(self.db)], capture_output=True, timeout=30, check=True)
        self.assertIn('GeneratedLookup', result.stdout.decode('utf-8-sig'))
        with closing(sqlite3.connect(self.db)) as conn:
            span = conn.execute("SELECT selection_span FROM symbols WHERE name='GeneratedLookup'").fetchone()[0]
            self.assertIn(span, ('', None, 'null'))

    def test_local_declarations_override_initial_negative_facts(self):
        self.files[0].write_text('unit Target0; interface '
            '{$if declared(TIntroduced)}invalid !!!{$endif}'
            'type TIntroduced=record Value:Integer;end;'
            '{$if not declared(TIntroduced)}invalid !!!{$endif}'
            'implementation const BodyRetained=1;end.', encoding='utf-8')
        self.run_index(self.explicit_context(fpcSyntax=True, trackDeclarations=True,
                       externalDeclarations={'TIntroduced': False}))
        self.assertTrue({'TIntroduced', 'BodyRetained'} <= self.names())

    def test_fpc_syntax_requires_explicit_profile(self):
        data = self.context().data
        data['fpcSyntax'] = True
        self.run_index(IndexContext(json.dumps(data)), success=False)

    def test_intrinsic_catalog_changes_rebuild_conditional_branches(self):
        self.files[0].write_text('unit Target0;interface {$if SIZEOF(TExternalLayout)=8}'
            'type TSmallLayout=class end;{$else}type TLargeLayout=class end;{$endif}'
            'implementation const BodyRetained=1;end.', encoding='utf-8')
        self.run_index(self.explicit_context(conditionalIntrinsics=['SIZEOF(TExternalLayout)=8']))
        self.assertTrue({'TSmallLayout', 'BodyRetained'} <= self.names())
        self.run_index(self.explicit_context(conditionalIntrinsics=['SIZEOF(TExternalLayout)=16']))
        self.assertIn('TLargeLayout', self.names())
        self.assertNotIn('TSmallLayout', self.names())

    def test_intrinsic_catalog_validates_and_reaches_indexing(self):
        self.run_index(self.explicit_context(conditionalIntrinsics=['HIGH(T)=1','high( T )=2']), success=False)
        self.run_index(self.explicit_context(conditionalIntrinsics=['SIZEOF(T)=9223372036854775808']), success=False)
        self.files[0].write_text('unit Target0;interface {$if (HIGH(TLayout)=31) and '
            '(LOW(TLayout)=0)}type TBounded=class end;{$endif}implementation end.', encoding='utf-8')
        self.run_index(self.explicit_context(conditionalIntrinsics=['HIGH(TLayout)=31','LOW(TLayout)=0']))
        self.assertIn('TBounded', self.names())

    def test_input_manifest_does_not_hide_physical_include_dependencies(self):
        content = 'const IncludedValue=7;'
        (self.includes / 'physical.inc').write_text(content, encoding='utf-8')
        (self.search / 'canonical.inc').write_text(content, encoding='utf-8')
        self.files[0].write_text('unit Target0;interface {$I physical.inc}implementation end.', encoding='utf-8')
        manifest = self.base / 'selected-inputs.txt'
        manifest.write_text(str(self.files[0]) + '\n', encoding='utf-8')
        with patch.dict(os.environ, {'DELPHI_LOOKUP_FILE_LIST': str(manifest)}):
            self.run_index(self.context())
        self.assertIn('IncludedValue', self.names())
        with closing(sqlite3.connect(self.db)) as conn:
            source, owner = conn.execute("SELECT file_path,owner_file_path FROM symbols WHERE name='IncludedValue'").fetchone()
            self.assertEqual(Path(source), self.includes / 'physical.inc')
            self.assertEqual(Path(owner), self.files[0])

    def test_selected_compiler_switch_probe_reaches_the_ast(self):
        self.files[0].write_text('unit Target0; interface {$IFOPT O-}'
            'type TOptimizationOff=class end;{$ELSE}invalid !!!{$ENDIF}'
            'implementation end.', encoding='utf-8')
        context = self.context()
        self.assertIn('O-', context.data['conditionalSwitches'])
        self.run_index(context)
        self.assertIn('TOptimizationOff', self.names())

    def test_native_fragments_keep_selected_context_and_include_ownership(self):
        fragment = self.root / 'Declarations.pas'
        fragment.write_text('{$I flags.inc}\n{$IFDEF PROJECT_FLAG}{$IFDEF FROM_SELECTED_INCLUDE}\n'
            'const FragmentValue = 7;\n{$ENDIF}{$ENDIF}', encoding='utf-8')
        self.files.append(fragment)
        statements = self.root / 'Statements.pas'
        statements.write_text('{$IFDEF PROJECT_FLAG}{$IFDEF WIN32}Selected32:=1;'
            '{$ELSE}Selected64:=2;{$ENDIF}{$ENDIF}', encoding='utf-8')
        self.files.append(statements)
        self.run_index(self.context())
        self.assertIn('Selected32', self.names())
        self.assertNotIn('Selected64', self.names())
        with closing(sqlite3.connect(self.db)) as conn:
            row = conn.execute("SELECT file_path,content,selection_span FROM symbols WHERE name='FragmentValue'").fetchone()
            self.assertIsNotNone(row)
            self.assertEqual(Path(row[0]), fragment)
            self.assertIn('FragmentValue = 7', row[1])
            self.assertEqual(json.loads(row[2])['start']['line'], 2)
        config = copy.deepcopy(self.config)
        config['settings']['dccOptions'] = config['settings']['dccOptions'].replace('-DPROJECT_FLAG', '')
        self.run_index(self.context(config))
        self.assertNotIn('FragmentValue', self.names())
        self.assertNotIn('Selected32', self.names())

    def test_target_change_replaces_all_conditional_symbols(self):
        win32 = self.context()
        self.assertIn('DCC', win32.data['defines'])
        self.assertIn('CPU32BITS', win32.data['defines'])
        self.run_index(win32)
        self.assertTrue({'TChosen32_' + str(i) for i in range(8)} <= self.names())
        self.assertFalse(any(name.startswith(('TChosen64_', 'TInactive_')) for name in self.names()))
        config = copy.deepcopy(self.config); config['settings']['dllname'] = 'dcc64290.dll'
        win64 = self.context(config)
        self.assertIn('CPU64BITS', win64.data['defines'])
        self.assertNotIn('CPU32BITS', win64.data['defines'])
        self.assertNotEqual(win32.fingerprint, win64.fingerprint)
        self.run_index(win64)  # No --force and unchanged Pascal files.
        self.assertTrue({'TChosen64_' + str(i) for i in range(8)} <= self.names())
        self.assertFalse(any(name.startswith(('TChosen32_', 'TInactive_')) for name in self.names()))
        with closing(sqlite3.connect(self.db)) as conn:
            self.assertEqual(conn.execute("SELECT value FROM metadata WHERE key='index_context_fingerprint'").fetchone()[0], win64.fingerprint)
        self.run_index(win64)

    def test_parallel_incremental_and_legacy_use_same_context(self):
        context = self.context()
        self.run_index(context, '--legacy')
        for i, file in enumerate(self.files):
            file.write_text(file.read_text().replace('CompilerSelected', 'ChangedSelected'), encoding='utf-8')
        result = self.run_index(context)
        names = self.names()
        self.assertTrue({'ChangedSelected' + str(i) for i in range(8)} <= names,
                        str(names) + '\n' + result.stdout.decode(errors='replace'))
        self.assertFalse(any(name.startswith('CompilerSelected') for name in names))
        self.assertFalse(any(name.startswith(('TChosen64_', 'TInactive_')) for name in names))

    def test_include_change_invalidates_unchanged_pascal(self):
        context = self.context(); self.run_index(context)
        (self.search / 'nested.inc').write_text('// no target define now', encoding='utf-8')
        self.run_index(context, success=False)
        changed = self.context()
        self.assertNotEqual(context.fingerprint, changed.fingerprint)
        self.run_index(changed)
        self.assertFalse(any(name.startswith('TChosen32_') for name in self.names()))

    def test_broken_active_branch_does_not_enable_inactive_branch(self):
        self.files[0].write_text('unit Broken; interface\n{$IFDEF NEVER_ENABLED}\n'
            'type TInactiveRecovered=class end;\n{$ENDIF}\nimplementation procedure Bad(', encoding='utf-8')
        self.run_index(self.context())
        self.assertNotIn('TInactiveRecovered', self.names())

    def test_different_defines_and_paths_change_identity(self):
        first = self.context()
        config = copy.deepcopy(self.config)
        config['settings']['dccOptions'] = config['settings']['dccOptions'].replace('PROJECT_FLAG', 'OTHER_FLAG')
        second = self.context(config)
        self.assertNotEqual(first.fingerprint, second.fingerprint)
        self.run_index(first); self.run_index(second)
        self.assertFalse(any(name.startswith('TChosen') for name in self.names()))

    def test_wrong_platform_and_unresolved_paths_are_rejected(self):
        config = copy.deepcopy(self.config)
        config['settings']['dccOptions'] += ' -DWIN64'
        with self.assertRaisesRegex(ValueError, 'contradict'):
            self.context(config)
        config['settings']['dccOptions'] = '-I$(MISSING_CONTEXT_PATH)'
        with self.assertRaisesRegex(ValueError, 'Unresolved'):
            self.context(config)

    def test_immutable_snapshot_and_configuration_changes(self):
        file = self.root / 'Example.delphilsp.json'
        file.write_text(json.dumps(self.config), encoding='utf-8')
        first = self.context()
        value = first.data; value['defines'].clear()
        self.assertIn('PROJECT_FLAG', first.data['defines'])
        file.write_text('{}', encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'reconnect'):
            first.with_dependencies(self.files)

    def test_bound_database_rejects_legacy_writer(self):
        self.run_index(self.context())
        result = subprocess.run([str(REPO / 'delphi-indexer.exe'), str(self.root), '--no-config',
            '--database', str(self.db)], capture_output=True, timeout=30)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(b'requires --index-context', result.stdout)

    def test_second_ide_has_independent_compiler_version(self):
        other = Path(os.environ.get('DELPHI_LOOKUP_TEST_SECOND_IDE', r'D:\Embarcadero RAD Studio\37.0'))
        if not (other / 'bin/dcc32.exe').is_file():
            self.skipTest('Second compiler is not installed')
        config = copy.deepcopy(self.config)
        config['settings']['dllname'] = next((other / 'bin').glob('dcc32*.dll')).name
        first, second = self.context(), self.context(config, root=other)
        self.assertNotEqual(first.data['compilerVersion'], second.data['compilerVersion'])
        self.assertNotEqual(first.fingerprint, second.fingerprint)
        self.run_index(second)
        self.assertTrue({'TChosen32_' + str(i) for i in range(8)} <= self.names())
        self.assertTrue({'TVersion37_' + str(i) for i in range(8)} <= self.names())
        self.assertFalse(any(name.startswith('TVersion36_') for name in self.names()))

    def test_dcc_quoted_lists(self):
        self.assertEqual(tokens('-I"first path";"second path" -DDEBUG;CUSTOM'),
                         ['-Ifirst path;second path', '-DDEBUG;CUSTOM'])

    def test_standalone_export_uses_validated_ide_settings(self):
        settings = self.root / 'Example.delphilsp.json'
        settings.write_text(json.dumps(self.config), encoding='utf-8')
        target = self.base / 'export.json'
        result = subprocess.run([sys.executable, str(REPO / 'Tools/write-index-context.py'),
            '--workspace', str(self.root), '--delphi-root', str(RAD),
            '--settings', str(settings), '--output', str(target)], capture_output=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr.decode(errors='replace'))
        context = IndexContext(target.read_text())
        self.run_index(context)
        self.assertTrue({'TChosen32_' + str(i) for i in range(8)} <= self.names())

    def test_expanded_foreign_ide_paths_are_rejected(self):
        config = copy.deepcopy(self.config)
        config['settings']['dccOptions'] += ' -U"' + str(RAD.parent / '37.0/lib/win32/release') + '"'
        with self.assertRaisesRegex(ValueError, 'another RAD Studio'):
            self.context(config)
        config['settings']['dccOptions'] = '-U"$(BDS)\\lib\\win64\\release"'
        with self.assertRaisesRegex(ValueError, 'contradicts'):
            self.context(config)


if __name__ == '__main__':
    unittest.main()
