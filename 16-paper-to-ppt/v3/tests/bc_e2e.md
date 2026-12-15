# B+C gate

- short: 6 pages; evidence=1; limitation=folded; refs=9
- multi: 11 pages; evidence=5; limitation=none; refs=18
- limited: 9 pages; evidence=2; limitation=standalone; refs=13
- distinct page counts: True ([6, 11, 9])
- 6–12 range: True
- all evidence supported: True
- all fixture decks pass: True
- C nonexistent-ref negative: FAIL fail_ids=['refs_exist', 'refs_support_claim']
- C wrong-existing-ref negative: FAIL fail_ids=['refs_support_claim']
- A export smoke: PASS checks={'pdf_pages': True, 'font_embedded': True, 'text_extractable': True, 'bbox_inside': True, 'page_size': True, 'export_text_coverage': True, 'template_fonts': True}
