"""Real parser regression tests; ASTCoverage.exe must be built first."""
import json
from contextlib import closing
from pathlib import Path
import subprocess
import sqlite3
import shutil
import tempfile
import unittest


class ASTCoverageTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.root = Path(cls.temp.name)
        sources = {
            'Resources.pas': "\n\nunit Resources; interface\nresourcestring\n SDirect = 'public';\nimplementation\nresourcestring SPrivate = 'private';\ntype TInternal = class end;\nconst CInternal = 3;\nend.",
            'Features.inc': '{$DEFINE FEATURE_ENABLED}',
            'Features.pas': 'unit Features; {$I Features.inc}\ninterface\n{$IFDEF FEATURE_ENABLED}\ntype TFeature = class end;\n{$ENDIF}\nimplementation end.',
            'Shared.pas': '\ntype\n TIncluded = class\n public procedure IncludedMethod;\n end;\nimplementation end.',
            'Wrapper.pas': 'unit Wrapper; interface\n{$I Shared.pas}',
            'Generic.pas': 'unit Generic; interface\nuses System.Generics.Collections;\nprocedure Work(Items: TList<Integer>=nil);\nimplementation end.',
            'Comment.pas': '{ Mustache {{sample}} documentation }\nunit Comment; interface\ntype TComment = class end;\nimplementation end.',
            'Template.pas': 'Template instructions which are not Pascal\n TTemplate = class\n public procedure ActualMethod;\n end;',
            'Statements.pas': "FSQL := 'SELECT {{braces}}';\nFOther := 'second';",
            'ConditionalStatements.pas': '{$IFDEF WIN64}Selected64 := 1;{$ELSE}Selected32 := 2;{$ENDIF}',
            'Empty.pas': 'unit Empty; interface\n// type TNotADeclaration = class end;\nimplementation end.',
            'PackageRoot.pas': 'package PackageProbe; requires rtl; end.',
            'Win32Only.pas': 'unit Win32Only; interface\n{$IFDEF WIN32}\ntype TWin32Only = class end;\n{$ENDIF}\nimplementation end.',
            'BrokenBody.pas': 'unit BrokenBody; interface\ntype TGoodDeclaration = class end;\nimplementation\nprocedure Broken; begin this is invalid Pascal end;\nend.',
            'MissingTerminator.pas': 'unit MissingTerminator;\ninterface\nprocedure Keep;\nimplementation\nprocedure Keep; begin end;\n',
            'RepeatedLeaf.inc': '{$IFNDEF LEAF_INCLUDED}{$DEFINE LEAF_INCLUDED}type TLeaf = class end;{$ENDIF}',
            'RecoveryIncludes.pas': 'unit RecoveryIncludes; interface type TPublic = class end;\n'
                'implementation {$IF Declared(Unresolved)}{$ENDIF}\n'
                '{$I RepeatedLeaf.inc}{$I RepeatedLeaf.inc} end.',
            'GuardedIncludes.pas': 'unit GuardedIncludes; interface {$I RepeatedLeaf.inc}{$I RepeatedLeaf.inc} implementation end.',
            'RoutineFragments.pas': 'function Compute: Integer;\nvar Value: Integer;\nbegin Value := 3; Result := Value; end;\n'
                'procedure Reset;\nbegin end;',
            'DeclarationFragment.pas': "const Caption = '😀';\ntype TFragment = record Value: Integer; end;\nprocedure Apply(Value: Integer);",
            'NoSymbols.pas': 'Notify(1); Notify(2)',
            'DirectiveFragment.pas': '{$DEFINE LOCAL_FEATURE}',
            'InvalidFragment.pas': 'const Value = 1; @@@',
            'BadCharacter.pas': 'unit BadCharacter; interface const Letter=#&101; implementation end.',
            'Deep.pas': "library Deep; const Combined=" + '+\n'.join(["'x'"] * 5001) + '; end.',
            'Exported.pas': 'unit Exported; interface type TExample=class procedure Apply; export; end; '
                'implementation procedure TExample.Apply; begin end; end.',
            'ObjectMembers.pas': 'unit ObjectMembers; interface type TExample=object '
                'private const Flag=1; public type TNested=record Value:Integer; end; '
                'public Item:TNested; procedure Apply; end; implementation '
                'procedure TExample.Apply; begin Item.Value:=Flag; end; end.',
            'StringCasts.pas': 'unit StringCasts; interface procedure Apply(var Value); '
                'implementation procedure Apply(var Value); begin AnsiString(Value):=\'x\'; '
                'System.AnsiString(Value):=\'y\'; end; end.',
            'ContextualSealed.pas': 'unit ContextualSealed; interface '
                'type TExample=record Sealed:Boolean; end; TClosed=class sealed end; '
                'procedure Apply; implementation procedure Apply; '
                'var Value:TExample; Sealed:Integer; begin Value.Sealed:=True; Sealed:=1; end; end.',
            'EmptyRecord.pas': 'unit EmptyRecord; interface type TEmpty=record end; '
                'const Value:TEmpty=(); implementation end.',
            'ContextTypes.pas': 'unit ContextTypes; interface type Reference=LongInt; '
                'TAlias=type Reference; TExample=object var Value:Integer; end; '
                'TVariant=record case Kind:(First,Second) of First:(Data:Integer); end; '
                'procedure Apply(AnsiString,UnicodeString:Integer); '
                'implementation procedure Apply(AnsiString,UnicodeString:Integer); begin end; end.',
            'MissingInclude.pas': 'unit MissingInclude; interface {$I absent.inc} '
                'const Value=1; implementation end.',
            'InvalidInclude.pas': 'unit InvalidInclude; interface {$I <unsupported.inc>} implementation end.',
            'MissingBodyInclude.pas': 'unit MissingBodyInclude; interface type TPublic=class end; '
                'implementation {$I absent.inc} end.',
            'FMX.Prepared.pas': "unit FMX.Prepared; interface const PreparedWide = 'τ 😀'; implementation end.",
        }
        for name, text in sources.items():
            (cls.root / name).write_text(text, encoding='utf-8')
        paths = [cls.root / name for name in sources if name.endswith('.pas') and name != 'Shared.pas']
        manifest = cls.root / 'files.txt'
        manifest.write_text('\n'.join(map(str, paths)), encoding='utf-8')
        report = cls.root / 'report.json'
        result = subprocess.run([str(Path(__file__).with_name('ASTCoverage.exe')), str(manifest), str(report)],
            capture_output=True, timeout=30)
        if result.returncode:
            raise RuntimeError(result.stdout + result.stderr)
        cls.rows = {Path(row['file']).name: row for row in json.loads(report.read_text(encoding='utf-8-sig'))}

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def symbols(self, filename):
        return {symbol['name']: symbol for symbol in self.rows[filename]['full_symbols']}

    def test_resources_and_implementation_declarations(self):
        symbols = self.symbols('Resources.pas')
        for name in ('SDirect', 'SPrivate', 'TInternal', 'CInternal'):
            self.assertTrue(symbols[name]['declaration'])
        self.assertEqual(symbols['SDirect']['line'], 5)
        self.assertIn("SDirect = 'public'", symbols['SDirect']['content'])

    def test_linear_chunk_transfer_preserves_order_and_ownership(self):
        report = self.root / 'transfer.json'
        result = subprocess.run([str(Path(__file__).with_name('ASTCoverage.exe')), '-',
            str(report), '--chunk-transfer'], capture_output=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stdout.decode(errors='replace'))
        values = json.loads(report.read_text(encoding='utf-8-sig'))
        self.assertEqual(values['recordsPerPass'], 100000)
        self.assertEqual(values['passesPerMethod'], 3)
        # Timing is diagnostic only; correctness does not depend on host load.
        self.assertGreaterEqual(values['beforeSeconds'], 0)
        self.assertGreaterEqual(values['afterSeconds'], 0)

    def test_include_defines_and_source_coordinates(self):
        self.assertIn('TFeature', self.symbols('Features.pas'))
        symbol = self.symbols('Wrapper.pas')['TIncluded']
        self.assertEqual(Path(symbol['file']), self.root / 'Shared.pas')
        self.assertEqual(symbol['line'], 3)
        self.assertTrue(symbol['content'].strip().startswith('TIncluded'))

    def test_generic_close_adjacent_to_default_value(self):
        self.assertIn('Work', self.symbols('Generic.pas'))
        self.assertEqual(self.rows['Generic.pas']['full_mode'], 'full')

    def test_comment_recovery_preserves_original_text_and_lines(self):
        symbol = self.symbols('Comment.pas')['TComment']
        self.assertEqual(symbol['line'], 3)
        self.assertEqual(symbol['content'].strip(), 'TComment = class end;')

    def test_template_declarations_are_real_and_no_synthetic_unit_leaks(self):
        symbols = self.symbols('Template.pas')
        self.assertEqual(set(symbols), {'TTemplate', 'ActualMethod'})
        self.assertEqual(symbols['TTemplate']['line'], 2)
        self.assertNotIn('__lookup_fragment', symbols['TTemplate']['content'])

    def test_sql_assignments_are_references_not_declarations(self):
        symbols = self.symbols('Statements.pas')
        self.assertEqual(set(symbols), {'FSQL', 'FOther'})
        self.assertFalse(symbols['FSQL']['declaration'])
        self.assertEqual(symbols['FOther']['line'], 2)
        self.assertIn('{{braces}}', symbols['FSQL']['content'])
        self.assertTrue(symbols['FSQL']['sourceSpans'])
        selection = symbols['FSQL']['selectionSpan']
        self.assertEqual(selection['startOffset'], 0)
        self.assertEqual(selection['endOffset'], len('FSQL'))
        self.assertEqual(Path(selection['fileName']), self.root / 'Statements.pas')

    def test_empty_unit_does_not_invent_comment_symbols(self):
        self.assertEqual(set(self.symbols('Empty.pas')), {'Empty'})

    def test_native_statement_references_use_the_selected_target(self):
        self.assertEqual(set(self.symbols('ConditionalStatements.pas')), {'Selected64'})
        self.assertTrue(self.symbols('ConditionalStatements.pas')['Selected64']['sourceSpans'])

    def test_successful_package_is_not_reparsed_for_other_platforms(self):
        row = self.rows['PackageRoot.pas']
        self.assertEqual(set(self.symbols('PackageRoot.pas')), {'PackageProbe'})
        self.assertEqual(row['full_mode'], 'full')
        self.assertEqual(row['full_attempts'], 1)

    def test_win32_declarations_and_interface_recovery(self):
        self.assertIn('TWin32Only', self.symbols('Win32Only.pas'))
        self.assertIn('TGoodDeclaration', self.symbols('BrokenBody.pas'))
        self.assertEqual(self.rows['BrokenBody.pas']['full_mode'], 'interface')

    def test_error_coordinates_use_line_then_column(self):
        row = self.rows['MissingTerminator.pas']
        self.assertIn('MissingTerminator.pas:6:1:', row['full_original_error'])
        self.assertIn('Keep', self.symbols('MissingTerminator.pas'))

    def test_recovery_does_not_duplicate_shared_includes(self):
        recovered = self.rows['RecoveryIncludes.pas']
        self.assertEqual(recovered['full_mode'], 'interface')
        self.assertIn('TPublic', self.symbols('RecoveryIncludes.pas'))
        guarded = self.rows['GuardedIncludes.pas']
        self.assertEqual(guarded['full_mode'], 'full')
        self.assertEqual(sum(s['name'] == 'TLeaf' for s in guarded['full_symbols']), 1)

    def test_standalone_routines_retain_implementation_and_original_lines(self):
        row = self.rows['RoutineFragments.pas']
        self.assertEqual(row['full_mode'], 'fragment-implementation')
        symbols = self.symbols('RoutineFragments.pas')
        self.assertIn('Compute', symbols)
        self.assertIn('Reset', symbols)
        self.assertFalse(symbols['Compute']['declaration'])
        self.assertEqual(symbols['Compute']['line'], 1)
        self.assertEqual(symbols['Reset']['line'], 4)
        self.assertNotIn('__lookup_fragment', symbols['Compute']['content'])

    def test_native_fragments_have_physical_ranges_and_no_fake_module(self):
        row = self.rows['DeclarationFragment.pas']
        self.assertEqual(row['full_mode'], 'fragment-interface')
        symbols = self.symbols('DeclarationFragment.pas')
        self.assertEqual(set(symbols), {'Caption', 'TFragment', 'Apply'})
        source = (self.root / 'DeclarationFragment.pas').read_bytes().decode('utf-8')
        for name, symbol in symbols.items():
            span = symbol['selectionSpan']
            encoded = source.encode('utf-16-le')
            self.assertEqual(encoded[span['startOffset']*2:span['endOffset']*2].decode('utf-16-le'), name)
            self.assertTrue(symbol['sourceSpans'])

    def test_empty_fragment_ast_is_distinct_from_parse_failure(self):
        for filename in ('NoSymbols.pas', 'DirectiveFragment.pas'):
            row = self.rows[filename]
            self.assertEqual(row['full_count'], 0)
            self.assertTrue(row['full_mode'].endswith('-empty'))
            self.assertEqual(row['full_error'], '')
        self.assertEqual(self.rows['InvalidFragment.pas']['full_mode'], 'failed')

    def test_deep_expression_scope_and_extraction_do_not_crash(self):
        row = self.rows['Deep.pas']
        self.assertEqual(row['full_mode'], 'full')
        self.assertEqual(set(self.symbols('Deep.pas')), {'Deep', 'Combined'})
        self.assertEqual(self.symbols('Deep.pas')['Combined']['content'].count("'x'"), 5001)

    def test_exported_class_method_retains_full_implementation(self):
        row = self.rows['Exported.pas']
        self.assertEqual(row['full_mode'], 'full')
        methods = [s for s in row['full_symbols'] if s['name'].split('.')[-1] == 'Apply']
        self.assertEqual({s['declaration'] for s in methods}, {False, True})

    def test_unsupported_character_prefix_has_a_source_diagnostic(self):
        row = self.rows['BadCharacter.pas']
        self.assertEqual(row['full_mode'], 'failed')
        self.assertIn('InvalidCharString', row['full_original_error'])
        self.assertNotIn('Assertion', row['full_original_error'])

    def test_empty_typed_record_initializer_is_preserved(self):
        row = self.rows['EmptyRecord.pas']
        self.assertEqual(row['full_mode'], 'full')
        self.assertEqual(set(self.symbols('EmptyRecord.pas')), {'EmptyRecord', 'TEmpty', 'Value'})
        self.assertTrue(self.symbols('EmptyRecord.pas')['Value']['selectionSpan'])

    def test_contextual_types_and_object_var_sections_retain_full_ast(self):
        self.assertEqual(self.rows['ContextTypes.pas']['full_mode'], 'full')
        self.assertTrue({'Reference', 'TAlias', 'TExample', 'TVariant'}.issubset(self.symbols('ContextTypes.pas')))

    def test_missing_and_invalid_includes_are_source_diagnostics(self):
        for filename, diagnostic in (('MissingInclude.pas', 'Include file not found'),
                                     ('InvalidInclude.pas', 'Invalid include filename')):
            row = self.rows[filename]
            self.assertEqual(row['full_mode'], 'failed')
            self.assertIn(diagnostic, row['full_original_error'])
            self.assertNotIn('EInOutArgumentException', row['full_original_error'])
            self.assertEqual(row['full_count'], 0)
        row = self.rows['MissingBodyInclude.pas']
        self.assertEqual(row['full_mode'], 'interface')
        self.assertIn('Include file not found', row['full_original_error'])
        self.assertIn('TPublic', self.symbols('MissingBodyInclude.pas'))

    def test_diagnostics_retain_fragment_context_errors_and_reset_per_file(self):
        fragment = self.root / 'NeedsOwner.inc'
        fragment.write_text('type TIncluded=class end; {$I NotGenerated.inc}', encoding='utf-8')
        manifest = self.root / 'context-files.txt'
        manifest.write_text(f'{fragment}\n{self.root / "Resources.pas"}\n', encoding='utf-8')
        report = self.root / 'context-diagnostics.jsonl'
        result = subprocess.run([str(Path(__file__).with_name('ASTCoverage.exe')),
            str(manifest), str(report), '--diagnostics'], capture_output=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stdout.decode(errors='replace'))
        fragment_row, valid_row = map(json.loads, report.read_text(encoding='utf-8-sig').splitlines())
        self.assertIn('Expected unit', fragment_row['originalError'])
        self.assertTrue(any('Include file not found: NotGenerated.inc' in error
                            for error in fragment_row['attemptErrors']))
        self.assertEqual(valid_row['attemptErrors'], [])

    def test_object_members_and_writable_casts_retain_implementation(self):
        for filename in ('ObjectMembers.pas', 'StringCasts.pas', 'ContextualSealed.pas'):
            self.assertEqual(self.rows[filename]['full_mode'], 'full')
            methods = [s for s in self.rows[filename]['full_symbols']
                       if s['name'].split('.')[-1] == 'Apply']
            self.assertEqual({s['declaration'] for s in methods}, {False, True})
        self.assertIn('Flag', self.symbols('ObjectMembers.pas'))
        self.assertIn('TNested', self.symbols('ObjectMembers.pas'))

    def test_batch_processor_can_be_reused_and_destroyed(self):
        report = self.root / 'batch.json'
        result = subprocess.run([str(Path(__file__).with_name('ASTCoverage.exe')),
            str(self.root / 'files.txt'), str(report), '--batch'], capture_output=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stdout.decode(errors='replace'))
        counts = json.loads(report.read_text(encoding='utf-8-sig'))
        self.assertEqual(len(counts), 2)
        self.assertGreater(counts[0], 0)
        self.assertEqual(counts[0], counts[1])

    def test_prepared_writer_commits_and_keeps_fts_row_ids_and_unicode(self):
        report = self.root / 'write-batches.json'
        executable = self.root / 'ASTCoverage.exe'
        shutil.copy2(Path(__file__).with_name('ASTCoverage.exe'), executable)
        shutil.copy2(Path(__file__).resolve().parents[1] / 'bin' / 'sqlite3.dll', self.root / 'sqlite3.dll')
        result = subprocess.run([str(executable),
            str(self.root / 'files.txt'), str(report), '--write-batches'], capture_output=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stdout.decode(errors='replace'))
        with closing(sqlite3.connect(report.with_suffix('.db'))) as conn:
            self.assertEqual(conn.execute('SELECT COUNT(*) FROM symbols').fetchone()[0],
                             json.loads(report.read_text(encoding='utf-8-sig')))
            self.assertIn('τ 😀', conn.execute("SELECT content FROM symbols WHERE name='PreparedWide'").fetchone()[0])
            self.assertTrue(conn.execute("SELECT scope_graph FROM symbols WHERE name='FMX.Prepared'").fetchone()[0])
            conn.execute("INSERT INTO symbols_fts(symbols_fts,rank) VALUES ('integrity-check',1)")


if __name__ == '__main__':
    unittest.main()
