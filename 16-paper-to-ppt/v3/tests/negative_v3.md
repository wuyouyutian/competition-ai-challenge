# v3 negative controls

- positive control export: PASS checks={'pdf_pages': True, 'font_embedded': True, 'text_extractable': True, 'bbox_inside': True, 'page_size': True, 'export_text_coverage': True, 'template_fonts': True} coverage=1.0
- neg1 clipped deck: FAIL caught=True coverage=0.0821 deck_chars=1986 pdf_chars=164
- neg2 wrong-line ref: FAIL ['ref_line_quote']
- neg3 placeholder missing: FAIL ['slide_count', 'notes_present', 'template_placeholders']
