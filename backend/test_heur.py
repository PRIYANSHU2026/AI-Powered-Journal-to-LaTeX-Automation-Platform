cleaned_rows = [
    ['properties remains a significant challenge in biochemistry with', '', ''],
    ['profound implications for drug development, industrial biotechnology', '', ''],
    ['and protein engineering. This study presents a machine learning', '', '']
]
populated_columns = set()
total_cells = 0
total_words = 0
for row in cleaned_rows:
    for col_idx, cell in enumerate(row):
        if cell and cell.strip():
            populated_columns.add(col_idx)
            total_cells += 1
            total_words += len(cell.split())

print("Populated cols:", populated_columns)
print("Length:", len(populated_columns))
if len(populated_columns) < 2:
    print("Skipped by 1")

header_populated = [c for c in cleaned_rows[0] if c.strip()]
if header_populated:
    avg_header_words = sum(len(c.split()) for c in header_populated) / len(header_populated)
    print("Avg header words:", avg_header_words)
    if avg_header_words > 7:
        print("Skipped by 2")

if total_cells > 0 and (total_words / total_cells) > 15:
    print("Skipped by 3")
