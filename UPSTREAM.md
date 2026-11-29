# Integrated upstream changes

DelphiAST is a pinned submodule of the maintained
[DelphiAST fork](https://github.com/alexeydott/DelphiAST).
Its [integration notes](DelphiAST/UPSTREAM.md) document implemented contributions,
attribution and local adaptations. This file lists integrations already used by
delphi-lookup.

- Apply one selected IDE/project context to defines, compiler values, platform
  and include/search paths throughout indexing.
- Store physical UTF-16 source ranges, include provenance and declaration-name
  selections for indexed navigation.
- Build optional portable lexical scope/import graphs for indexed candidates.
- Use bounded per-run string reuse and release extraction/range scratch state
  between source inputs.
- Recover explicit native declaration and statement fragments without synthetic
  module names or shifted source ranges; preserve the selected project context.
- Distinguish parsed fragments without indexable symbols from syntax failures,
  retaining explicit full-text file coverage for both.
- Validate identifier and expression boundaries, preserve legal empty statements
  and keep speculative lookahead moving on mismatches.
- Preserve writable string-type casts, namespace-qualified types and empty
  immediate anonymous-method calls while rejecting malformed operands.
- Treat `sealed` contextually and retain empty typed record initializer nodes,
  preserving full implementation coverage without relaxing expression operands.
- Parse compiler-supported `export` directives on class methods without losing
  declaration or implementation extraction.
- Parse old-style object constants, nested types and class members, retaining method/property
  nodes, declaration names and physical ranges for extraction and scope graphs.
- Check module headers before constructing fragment trees, release completed
  source markers and transfer typed constant subtrees to their final owner
  without a temporary deep copy.
- Traverse scope graphs and symbol extraction iteratively, preserving lexical
  order and context without recursive stack exhaustion on long expressions.

- Preserve contextual `Reference` aliases and ordinary predefined string-alias
  identifiers without weakening reserved-keyword validation.
- Parse object instance `var` sections and `reintroduce` directives; retain inline
  ordinal variant-record tag subtrees and declaration-name selections.
- Consume the repaired FPC-host lexer, comparer, inlining and UTF-8 handling while
  preserving the Delphi grammar/semantic boundary.
- Require resolvable includes in the lookup include handler and expose per-attempt
  recovery diagnostics plus an optional selected indexing context in ASTCoverage.
  The core library's custom include-callback contract remains unchanged.

- Use exact opt-in compiler profiles, copied integer conditional constants and
  compiler switch states from the pinned DelphiAST context API.
- Evaluate both signs of `$IFOPT`, preserve non-Boolean states, process Boolean
  directives/PUSH/POP, and carry state through lookahead and includes.
- Probe the selected IDE's actual option states and fingerprint explicit source
  compiler profiles; expose opt-in external declaration facts through the existing
  lexer resolver without pretending to provide a semantic symbol table.

- Integrate opt-in FPC source grammar, virtual-buffer object macros and explicit
  compiler include values, preserving physical UTF-16 spans and generated-name
  selection limits through cloning/serialization.
- Integrate per-run declaration-presence scopes with external resolver fallback,
  scope cleanup, and finalization-only Delphi unit parsing.
- Display indexed generated names when physical signature text lacks their spelling.

- Integrate verified HIGH/LOW/SIZEOF context results, checked integer/bitwise
  conditionals, typed SETC state and short-circuit/UNDEFINED repairs.
- Integrate typed-constant linkage, specialized expressions, interleaved routine
  directives and MacPas binding syntax, preserving AST kinds/source metadata.

Index content format 14 invalidates older cached hashes for these content changes.
Native DelphiLSP remains responsible for compiler semantics; the index provides
approximate navigation candidates and does not imply compatibility with every
Pascal dialect.
