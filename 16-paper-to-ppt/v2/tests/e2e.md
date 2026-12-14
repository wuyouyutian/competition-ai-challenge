# Template A-gate

- template: `99bceb940eeb4887`
- python-pptx: `1.0.2`
- type scale (pt): {'title': 44.0, 'body': 32.0, 'other': 18.0}; footer 12.0 pt
- filled pages: 8; slides: 8; degrade: 0
- export: PASS pages=8 emb=True text=518 bbox_bad=0
- cross-process: True
- long claim: degrade=1 actions=[{'page': 3, 'kind': 'shrink', 'target': 'body', 'from_pt': 32.0, 'to_pt': 28}] export=PASS
- forced split: degrade=1 actions=[{'page': 3, 'kind': 'split', 'target': 'body', 'to_pt': 14, 'chunks': 3}] slides=10 export=PASS
- missing template negative: rc=1
