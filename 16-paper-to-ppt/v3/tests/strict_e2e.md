# v3 strict line+quote gate

- paper: ok=True pages=8 refs=11 claims=8 values=5 table_rows=0 coverage=13 fail=[]
- short: ok=True pages=6 refs=9 claims=6 values=3 table_rows=0 coverage=9 fail=[]
- multi: ok=True pages=11 refs=18 claims=11 values=7 table_rows=0 coverage=14 fail=[]
- limited: ok=True pages=9 refs=13 claims=9 values=2 table_rows=0 coverage=12 fail=[]
- table_body: ok=True pages=6 refs=9 claims=6 values=4 table_rows=4 coverage=9 fail=[]
- totals: refs=60, claims=40, values=21, coverage_items=57, table_rows=4
- wrong-line negative: FAIL ['ref_line_quote']
- wrong-quote-on-other-line negative: FAIL ['ref_line_quote']
- uncovered-item negative: FAIL ['material_coverage']
