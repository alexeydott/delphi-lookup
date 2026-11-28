"""Update the documented MCP timeout using a comment-preserving TOML parser."""
import argparse
import os
from pathlib import Path
import tempfile

import tomlkit


def set_timeout(path, seconds):
    path = Path(path)
    document = tomlkit.parse(path.read_text(encoding='utf-8-sig'))
    server = document['mcp_servers']['delphi-lookup']
    server['tool_timeout_sec'] = seconds
    data = tomlkit.dumps(document)
    # Validate before replacing the existing user configuration.
    tomlkit.parse(data)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', newline='',
                dir=path.parent, prefix=path.name + '.', suffix='.tmp', delete=False) as output:
            temporary = Path(output.name)
            output.write(data)
            output.flush()
            os.fsync(output.fileno())
        temporary.replace(path)
    finally:
        if temporary is not None and temporary.exists():
            temporary.unlink()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('config', type=Path)
    parser.add_argument('--timeout', type=int, default=300)
    args = parser.parse_args()
    if args.timeout <= 0:
        parser.error('timeout must be positive')
    set_timeout(args.config, args.timeout)
