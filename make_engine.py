import json
import pathlib

nb = json.load(open('../Sindhuli_article_mapss.ipynb', encoding='utf-8'))
S = [''.join(c['source']) for c in nb['cells']]
data = S[2].replace("ROOT = 'projects/arctic-plasma-486709-s4/assets/'",
                    "ROOT = os.environ['SINDHULI_ASSET_ROOT'].rstrip('/') + '/'")
theme = S[6].split('\nfor key in THEMES:\n    theme_map')[0]
head = ('# Sindhuli mapping engine. Author: Charan Bhattarai. MIT License.\n'
        '# Generated from Sindhuli_article_mapss.ipynb. Importing this loads Earth Engine data.\n'
        'import os\nimport ee\n')
code = head + '\n\n'.join([data, S[3], S[4], theme]) + '\n'
assert 'arctic-plasma' not in code and 'files.download' not in code
compile(code, 'engine', 'exec')
pathlib.Path('src/sindhuli_maps/_engine.py').write_text(code, encoding='utf-8')
print('Created src/sindhuli_maps/_engine.py')
