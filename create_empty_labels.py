import pathlib, os
img_dir = pathlib.Path(r'C:/Users/yesil/.gemini/antigravity/scratch/duzce-erisebilirlik-poc/data/ground_truth_150/images')
label_dir = pathlib.Path(r'C:/Users/yesil/.gemini/antigravity/scratch/duzce-erisebilirlik-poc/data/ground_truth_150/labels')
label_dir.mkdir(parents=True, exist_ok=True)
created = 0
total = 0
for p in img_dir.glob('*.jpg'):
    total += 1
    lbl = label_dir / (p.stem + '.txt')
    if not lbl.exists():
        lbl.write_text('')
        created += 1
print(f'Created {created} empty label files, total images {total}')
