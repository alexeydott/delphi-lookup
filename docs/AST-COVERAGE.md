# AST and index coverage

A full-text `file` record means that an input produced no indexable declarations
or references. It does not by itself mean that the parser failed. A valid include
fragment can contain only directives, calls or literal data.

The coverage utility can write compact local diagnostics:

```powershell
& .\Tests\ASTCoverage.exe 'C:\Private\source-files.txt' 'C:\Private\ast-diagnostics.jsonl' --diagnostics
```

The UTF-8 manifest contains one absolute input path per line. Reports contain
paths and syntax diagnostics, so keep them outside published artifacts or in an
ignored local directory. Report streaming permits readers while retaining one
writer. `characters` counts the decoded input's UTF-16 code units; it is not a
disk-byte or expanded-include size.

When a resolved project context is available, use the same validated context
snapshot as the indexer:

```powershell
& .\Tests\ASTCoverage.exe 'C:\Private\source-files.txt' 'C:\Private\ast-diagnostics.jsonl' --diagnostics --index-context 'C:\Private\index-context.json'
```

`contextFingerprint` identifies that selected snapshot. `originalError` retains
the first full-parse failure; `attemptErrors` retains distinct errors from recovery
attempts, reset for each input. For example, a standalone fragment can first fail
its module-header check and later reveal a missing include. Diagnostics from a
failed alternate attempt do not invalidate a successful selected parse.

The lookup include handler rejects unresolved includes and invalid Windows
include spellings with source diagnostics. It never supplies empty content for
an absent required include. A failed implementation can still retain a supported
interface, and full-text fallback preserves inputs without AST symbols.

## Interpreting outcomes

- `full`: a complete module parsed under the chosen context. Programs, libraries
  and packages have their own module kinds.
- `interface`: public declarations were retained after full parsing failed.
  Implementation coverage is partial.
- Native `fragment-interface`, `fragment-implementation` and `fragment-statements`
  modes parse explicit enclosing grammar without fabricating a module. They retain
  physical source segments and UTF-16 selections, including assignment references
  that remain references rather than declarations.
- Modes ending in `-empty`: parsing succeeded without indexable entities. The
  last parse error is empty, and full-text fallback remains available.
- `failed`: the attempted module/recovery contexts did not succeed. Full-text
  fallback preserves the input without inventing declarations.

Legacy comment, conditional, platform and synthetic-template recovery remains
best effort. Inspect range kinds and available selections; legacy synthetic
wrappers can have unknown physical ranges. A declaration match does not establish
compiler semantics or overload resolution.

Typed empty record initializers retain `ntRecordConstant` nodes. They do not
relax empty grouped/untyped expression checks; verifying whether the declared
type permits that initializer requires compiler semantics.

## Classifying missing symbols

Separate declaration/statement fragments, member/expression/table fragments that
need their real enclosing source, unexpanded templates, unsupported languages or
Pascal dialects, missing include/semantic context, and invalid or truncated input.
An extension alone does not establish the language or validity of its contents.

Use the selected IDE/project defines and paths for accurate conditional branches.
Do not invent constants or declarations to make a condition pass. `--variants`
offers local synthetic enclosing-context probes; probe success does not establish
the real owner, compiler compatibility or a declaration's meaning.

Confirm parser defects with an independent anonymous reduced example and the
selected compiler when applicable. Preserve strict rejection of malformed input,
valid empty statements, lexical traversal order and source provenance. Keep the
original source corpus, individual failures and comparison reports private.

## Source compiler context and dialects

For non-Delphi inputs, inspect the actual compiler version, language mode and
mode switches, exclusive CPU/OS target symbols, project/harness options, include
owners/search paths and generated dependencies. Replacement macros, numeric
preprocessor values, compiler include substitutions and layout-dependent
conditions require their own semantics; Boolean defines do not implement them.
Do not recursively choose a same-named include from an unrelated platform.

Building DelphiAST with FPC is supported separately from parsing every FPC
extension. Use an independent compiler to check reduced examples and distinguish
syntax rejection from missing units, unsupported targets and semantic errors.
Keep expected-failure fixtures and incomplete templates in those categories;
never relax Delphi grammar merely to increase coverage counts.
