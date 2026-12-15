# 图形摘要负控

- 基线 fail：[]；基线 pass：28

| 负控 | 是否捕获 | 说明 |
|---|---|---|
| changed_byte | 是 | same_before=True, same_after=False |
| wrong_line | 是 | failed=['entity_source_line_quote', 'point_verbatim', 'entity_render_match'] |
| wrong_quote | 是 | failed=['value_source_line_quote', 'point_verbatim', 'value_traceable', 'source_hash_valid'] |
| missing_entity_source_attr | 是 | failed=['entity_render_match'] |
| actual_font_under_8 | 是 | failed=['font_min'] |
| missing_relation_source_attr | 是 | failed=['relation_render_match'] |
| raster_not_vector | 是 | failed=['export_pdf_font_text_vector'] |

结论：**PASS**（负控全 FAIL）
