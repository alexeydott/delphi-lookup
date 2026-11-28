"""Export a private resolved compiler/project snapshot for the standalone indexer."""
import argparse
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'LSP'))
from index_context import IndexContext
from project_index import source_files
from toolchain import child_environment, native_configuration


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workspace', type=Path, required=True)
    parser.add_argument('--delphi-root', type=Path, required=True)
    parser.add_argument('--settings', type=Path, required=True)
    parser.add_argument('--native-lsp', type=Path)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    for path in (args.workspace, args.delphi_root, args.settings, args.output):
        if not path.is_absolute():
            parser.error('Use absolute workspace, IDE, settings and output paths')
    if args.output.resolve().is_relative_to(args.workspace.resolve()):
        parser.error('Keep the private index context outside the source checkout')
    env = child_environment(args.delphi_root)
    _, config = native_configuration(args.delphi_root, args.native_lsp, args.settings, args.workspace, env)
    context = IndexContext.resolve(args.delphi_root, config, args.workspace, env, args.settings)
    context = context.with_dependencies(source_files(args.workspace))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(context.serialized, encoding='utf-8')
    print('Resolved index context written; fingerprint: ' + context.fingerprint)


if __name__ == '__main__':
    main()
