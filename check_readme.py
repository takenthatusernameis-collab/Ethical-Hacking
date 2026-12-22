import re
import sys
with open('README.md') as f:
    content = f.read()

# Find all bullet points that start with **- **...: \`<cmd>\` command
matches = re.findall(r'^-\s+\*\*[^:]+:\s+`([a-z0-9]+)`\s+command', content, re.MULTILINE)
for m in sorted(matches):
    print(m)
print('---')
print(len(matches), 'commands found')

# Also get CLI commands
import subprocess
result = subprocess.run([sys.executable, '-m', 'ethscan', '--help'], capture_output=True, text=True)
cli_commands = []
in_commands = False
for line in result.stdout.split('\n'):
    if 'Commands:' in line:
        in_commands = True
        continue
    if in_commands and line.strip() and not line.startswith(' '):
        break
    if in_commands and line.strip():
        cmd = line.strip().split()[0]
        cli_commands.append(cmd)

print('CLI commands:', sorted(cli_commands))
print(len(cli_commands), 'CLI commands')

readme_commands = set(matches)
cli_commands_set = set(cli_commands)

missing_in_cli = readme_commands - cli_commands_set
missing_in_readme = cli_commands_set - readme_commands
if missing_in_cli:
    print('In README but not CLI:', sorted(missing_in_cli))
if missing_in_readme:
    print('In CLI but not README:', sorted(missing_in_readme))
if not missing_in_cli and not missing_in_readme:
    print('No drift (README and CLI agree).')
raise SystemExit(1 if missing_in_cli or missing_in_readme else 0)