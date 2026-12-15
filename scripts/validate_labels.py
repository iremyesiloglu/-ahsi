import os, json, re

def validate_label_file(path):
    with open(path, 'r') as f:
        lines = f.readlines()
    if not lines:
        return True, "valid empty negative label"
    for i, line in enumerate(lines, 1):
        parts = line.strip().split()
        if len(parts) != 5:
            return False, f"line {i}: expected 5 values, got {len(parts)}"
        try:
            class_id = int(parts[0])
            if class_id not in (0,1,2,3):
                return False, f"line {i}: class_id {class_id} out of range"
            coords = list(map(float, parts[1:]))
        except ValueError:
            return False, f"line {i}: non‑numeric values"
        for c in coords:
            if not (0.0 <= c <= 1.0):
                return False, f"line {i}: coordinate {c} out of [0,1]"
    return True, "ok"

def main():
    labels_dir = os.path.join(os.path.dirname(__file__), '..', 'data', 'ground_truth_150', 'labels')
    report = {}
    for fname in os.listdir(labels_dir):
        if not fname.lower().endswith('.txt'):
            continue
        path = os.path.join(labels_dir, fname)
        ok, msg = validate_label_file(path)
        report[fname] = {"valid": ok, "message": msg}
    # Write report
    out_path = os.path.join(os.path.dirname(__file__), '..', 'results', 'label_validation.json')
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, 'w') as f:
        json.dump(report, f, indent=2)
    print(f"Validation report saved to {out_path}")

if __name__ == "__main__":
    main()
