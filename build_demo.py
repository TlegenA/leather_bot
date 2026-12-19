from pathlib import Path
from base64 import b64encode

root = Path(__file__).parent
page = (root / 'preview.html').read_text(encoding='utf8')
for i in range(3):
    data = (root / 'assets' / f'{i}.png').read_bytes()
    page = page.replace(f'@{i}@', 'data:image/png;base64,' + b64encode(data).decode())
(root / 'LeatherBot.html').write_text(page, encoding='utf8')
