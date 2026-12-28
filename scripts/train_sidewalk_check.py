"""İkinci adımı (backend/sidewalk_check.py) eğitir ve ölçer.

Gerekenler:
- facebook/dinov2-small ağırlığı (model.safetensors)
- Project Sidewalk doğrulama fotoğrafları: <ps>/<obstacle|surfaceproblem|nocurbramp>/<train|test>/<correct|incorrect>/*.webp
- results/sidewalk_labels.json ve içindeki kareler

Ölçümde kareler çekim sırasına göre ardışık bloklara bölünür; her blok, onu hiç görmemiş
sınıflandırıcılarla puanlanır. Sekiz uzun blok "hiç görülmemiş yol", yirmi kısa blok "yakını
görülmüş yol" durumunu ölçer. Sonuç results/sidewalk_check_metrics.json dosyasına yazılır.
"""
import argparse
import json
import sys
from pathlib import Path

import numpy as np
import torch
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
import sidewalk_check as sc  # noqa: E402

UNSEEN_ROAD_BLOCKS = 8
NEARBY_ROAD_BLOCKS = 20
HIT_DISTANCE = 95
THRESHOLDS = {"sidewalk": 0.3, "problem": 0.62}
PHOTO_CLASSES = {"obstacle": "obstacle", "surfaceproblem": "surface_problem", "nocurbramp": "missing_ramp"}


def fit(features, labels, penalty, weights=None):
    """Düzenlileştirilmiş lojistik regresyon; sınıflar dengelenir."""
    mean, std = features.mean(0), features.std(0) + 1e-6
    x = torch.tensor((features - mean) / std, dtype=torch.float32)
    y = torch.tensor(labels, dtype=torch.float32)
    weight = torch.zeros(x.shape[1], requires_grad=True)
    bias = torch.zeros(1, requires_grad=True)
    positive = torch.tensor(float((labels == 0).sum() / max(1, (labels == 1).sum())))
    optimizer = torch.optim.LBFGS([weight, bias], max_iter=300)

    def step():
        optimizer.zero_grad()
        loss = torch.nn.functional.binary_cross_entropy_with_logits(x @ weight + bias, y, pos_weight=positive)
        loss = loss + penalty * (weight @ weight)
        loss.backward()
        return loss

    optimizer.step(step)
    return {"mean": mean, "std": std, "weight": weight.detach().numpy(), "bias": bias.item()}


def fit_classes(features, labels, classes, penalty):
    mean, std = features.mean(0), features.std(0) + 1e-6
    x = torch.tensor((features - mean) / std, dtype=torch.float32)
    y = torch.tensor(labels)
    weight = torch.zeros(x.shape[1], len(classes), requires_grad=True)
    bias = torch.zeros(len(classes), requires_grad=True)
    balance = torch.tensor(len(labels) / np.bincount(labels, minlength=len(classes)), dtype=torch.float32)
    optimizer = torch.optim.LBFGS([weight, bias], max_iter=300)

    def step():
        optimizer.zero_grad()
        loss = torch.nn.functional.cross_entropy(x @ weight + bias, y, weight=balance) + penalty * (weight ** 2).sum()
        loss.backward()
        return loss

    optimizer.step(step)
    return {
        "mean": mean, "std": std, "weight": weight.detach().numpy(), "bias": bias.detach().numpy(), "classes": classes,
    }


def auc(scores, labels):
    positive, negative = scores[labels == 1], scores[labels == 0]
    return float(((positive[:, None] > negative).mean() + 0.5 * (positive[:, None] == negative).mean()))


def cached(path, build):
    if path.is_file():
        return dict(np.load(path))
    data = build()
    path.parent.mkdir(parents=True, exist_ok=True)
    np.savez(path, **data)
    return data


def photo_set(backbone, folder, name, split):
    paths, labels = [], []
    for verdict, label in (("correct", 1), ("incorrect", 0)):
        found = sorted((folder / name / split / verdict).glob("*.webp"))
        paths += found
        labels += [label] * len(found)
    features = []
    for start in range(0, len(paths), 32):
        crops = []
        for path in paths[start:start + 32]:
            image = Image.open(path)
            crops.append(sc.crop_around(image, image.width / 2, image.height / 2, min(image.size) * 0.8))
        features.append(sc.crop_features(backbone, crops))
    return {"F": np.concatenate(features), "y": np.array(labels)}


def frame_set(backbone, frames, folders):
    whole, crops, index = [], [], []
    for number, frame in enumerate(frames):
        image = Image.open(folders[frame["set"]] / frame["file"]).convert("RGB")
        whole.append(sc.frame_features(backbone, image))
        # Eski karelerin kaldırımsız olanları yalnızca ilk süzgecin eğitiminde kullanılır.
        if frame["set"] != "map_2025" and not frame["sidewalk"]:
            continue
        points = [(x, y, 0) for x, y in sc.scan_points(*image.size)]
        points += [(p["x"], p["y"], 1 if p["class"] == "obstacle" else 2) for p in frame["problems"]]
        size = sc.CROP * image.width / sc.BASE_WIDTH
        crops.append(sc.crop_features(backbone, [sc.crop_around(image, x, y, size) for x, y, _ in points]))
        index += [(number, *point) for point in points]
    return {"W": np.concatenate(whole), "F": np.concatenate(crops).astype("f4"), "I": np.array(index, dtype=float)}


def problem_labels(frames, index):
    """1: sorun noktası, 0: sorundan uzak, -1: arada kalan (eğitimde kullanılmaz)."""
    labels = np.zeros(len(index), int)
    distance = np.full(len(index), 1e9)
    for number, frame in enumerate(frames):
        rows = np.where(index[:, 0] == number)[0]
        for point in frame["problems"]:
            distance[rows] = np.minimum(distance[rows], np.hypot(index[rows, 1] - point["x"], index[rows, 2] - point["y"]))
    labels[distance < 140.0001] = -1
    labels[(distance < 45) | (index[:, 3] > 0)] = 1
    return labels


def evaluate(frames, found, use):
    """found: [(kare, x, y, sınıf)]; use: ölçüme giren kareler."""
    hits, caught, total, same_class = set(), 0, 0, 0
    found = [item for item in found if use[item[0]]]
    for number, frame in enumerate(frames):
        if not use[number]:
            continue
        for point in frame["problems"]:
            total += 1
            near = [i for i, item in enumerate(found) if item[0] == number
                    and abs(item[1] - point["x"]) < HIT_DISTANCE and abs(item[2] - point["y"]) < HIT_DISTANCE]
            hits.update(near)
            caught += bool(near)
            same_class += any(found[i][3] == point["class"] for i in near)
    return {
        "frames": int(sum(use)), "real_problems": total, "findings": len(found), "correct_findings": len(hits),
        "precision": round(len(hits) / len(found), 3) if found else 0.0,
        "recall": round(caught / total, 3) if total else 0.0,
        "caught_problems": caught, "caught_with_right_class": same_class,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dinov2", type=Path, required=True)
    parser.add_argument("--project-sidewalk", type=Path, required=True)
    parser.add_argument("--map-frames", type=Path, default=ROOT / "data" / "expanded_coverage" / "images")
    parser.add_argument("--old-frames", type=Path, required=True, help="2019-2020 Düzce Merkez kareleri; yalnızca eğitim")
    parser.add_argument("--cache", type=Path, default=ROOT / "runs" / "sidewalk_features")
    parser.add_argument("--output", type=Path, default=ROOT / "runs" / "train" / "sidewalk_check" / "model.pt")
    parser.add_argument("--yolo-results", type=Path, help="Yalnızca YOLO ile üretilmiş inference_results.json (karşılaştırma)")
    args = parser.parse_args()

    from safetensors.torch import load_file

    weights = {k: v.half() for k, v in load_file(args.dinov2).items() if "mask_token" not in k}
    backbone = sc.Backbone(weights)
    frames = json.loads((ROOT / "results" / "sidewalk_labels.json").read_text(encoding="utf-8"))["frames"]
    folders = {"map_2025": args.map_frames, "merkez_2019_2020": args.old_frames}
    photos = {
        (name, split): cached(args.cache / f"{name}_{split}.npz",
                              lambda: photo_set(backbone, args.project_sidewalk, name, split))
        for name in PHOTO_CLASSES for split in ("train", "test")
    }
    duzce = cached(args.cache / "duzce.npz", lambda: frame_set(backbone, frames, folders))
    whole, crops, index = duzce["W"], duzce["F"].astype("f4"), duzce["I"]
    owner = index[:, 0].astype(int)
    is_map = np.array([frame["set"] == "map_2025" for frame in frames])
    sidewalk = np.array([{True: 1, False: 0}.get(frame["sidewalk"], -1) for frame in frames])
    labels = problem_labels(frames, index)
    # Kaldırım olup olmadığı belirsiz karelerde sorun işaretlenmedi; eğitime girmezler.
    labels[(labels == 0) & (sidewalk[owner] == -1)] = -1
    # Kaldırım olmayan kareler ilk süzgeçte elenir; sınıflandırıcı yalnızca kaldırımlı karelerle eğitilir.
    labels[(labels == 0) & (sidewalk[owner] == 0)] = -1

    obstacle, surface = photos["obstacle", "train"], photos["surfaceproblem", "train"]

    def train_heads(use):
        s = use & (sidewalk >= 0)
        p = use[owner] & (labels >= 0)
        q = use[owner] & (index[:, 3] > 0)
        right_o, right_s = obstacle["F"][obstacle["y"] == 1], surface["F"][surface["y"] == 1]
        return {
            "sidewalk": fit(whole[s], sidewalk[s], 0.03),
            "problem": fit(np.concatenate([crops[p], obstacle["F"]]), np.r_[labels[p], obstacle["y"]], 0.1),
            "obstacle_or_surface": fit(
                np.concatenate([crops[q], right_o, right_s]),
                np.r_[(index[q, 3] == 1).astype(int), np.ones(len(right_o), int), np.zeros(len(right_s), int)], 0.1,
            ),
        }

    grid = index[:, 3] == 0

    def held_out_scores(blocks):
        fold = np.zeros(len(frames), int)
        for group in (is_map, ~is_map):
            rows = np.where(group)[0]
            fold[rows] = np.arange(len(rows)) * blocks // len(rows)
        frame, crop, kind = np.zeros(len(frames)), np.zeros(len(index)), np.zeros(len(index))
        for number in range(blocks):
            held = fold == number
            heads = train_heads(~held)
            frame[held] = sc.score(heads["sidewalk"], whole[held])
            rows = held[owner]
            crop[rows] = sc.score(heads["problem"], crops[rows])
            kind[rows] = sc.score(heads["obstacle_or_surface"], crops[rows])
        return frame, crop, kind

    def findings(scores, problem_threshold):
        frame, crop, kind = scores
        found = []
        for number in np.where(frame > THRESHOLDS["sidewalk"])[0]:
            rows = np.where((owner == number) & grid)[0]
            points = [tuple(index[row, 1:3]) for row in rows]
            for kept in sc.merge_points(points, crop[rows], problem_threshold, sc.MERGE_DISTANCE):
                found.append((number, *points[kept], "obstacle" if kind[rows[kept]] > 0.5 else "surface_problem"))
        return found

    unseen, nearby = held_out_scores(UNSEEN_ROAD_BLOCKS), held_out_scores(NEARBY_ROAD_BLOCKS)
    frame_scores = unseen[0]
    known = sidewalk >= 0
    metrics = {
        "method": "Ardışık çekim bloklarıyla çapraz ölçüm; her kare kendisini görmemiş sınıflandırıcıyla puanlandı.",
        "labels": "results/sidewalk_labels.json (tek kişi, gözle; ekip onayı bekliyor)",
        "thresholds": THRESHOLDS,
        "threshold_note": "Eşikler aynı çapraz ölçümün eğrisine bakılarak seçildi; sonuç bu yüzden biraz iyimser olabilir.",
        "hit_rule": f"Bulgu merkezi gerçek noktaya yatay ve dikey {HIT_DISTANCE} pikselden yakınsa doğru sayılır.",
        "sidewalk_filter_map_2025": {
            "auc": round(auc(frame_scores[is_map & known], sidewalk[is_map & known]), 3),
            "sidewalk_frames": int((is_map & (sidewalk == 1)).sum()),
            "kept": int((is_map & (sidewalk == 1) & (frame_scores > THRESHOLDS["sidewalk"])).sum()),
            "other_frames": int((is_map & (sidewalk == 0)).sum()),
            "wrongly_kept": int((is_map & (sidewalk == 0) & (frame_scores > THRESHOLDS["sidewalk"])).sum()),
            "unclear_frames_not_measured": int((is_map & ~known).sum()),
        },
        "both_steps_unseen_road": evaluate(frames, findings(unseen, THRESHOLDS["problem"]), is_map & known),
        "both_steps_nearby_road": evaluate(frames, findings(nearby, THRESHOLDS["problem"]), is_map & known),
        "curve_unseen_road": {
            str(t): evaluate(frames, findings(unseen, t), is_map & known) for t in (0.4, 0.5, 0.62, 0.7, 0.8, 0.9)
        },
    }
    if args.yolo_results:
        by_name = {Path(name).name: item["detections"] for name, item in
                   json.loads(args.yolo_results.read_text(encoding="utf-8")).items()}
        metrics["yolo_only"] = evaluate(frames, [
            (number, (box[0] + box[2]) / 2, (box[1] + box[3]) / 2, item["class_name"])
            for number, frame in enumerate(frames) if is_map[number]
            for item in by_name.get(frame["file"], []) if item["class_name"] in sc.CLASS_IDS
            for box in [item["bbox"]]
        ], is_map & known)

    parts = {split: [photos[name, split] for name in PHOTO_CLASSES] for split in ("train", "test")}
    stack = lambda split: (
        np.concatenate([part["F"][part["y"] == 1] for part in parts[split]]),
        np.concatenate([np.full(int((part["y"] == 1).sum()), i) for i, part in enumerate(parts[split])]),
    )
    photo_head = fit_classes(*stack("train"), list(PHOTO_CLASSES.values()), 0.03)
    test_x, test_y = stack("test")
    logits = (test_x - photo_head["mean"]) / photo_head["std"] @ photo_head["weight"] + photo_head["bias"]
    chance = np.exp(logits - logits.max(1, keepdims=True))
    chance /= chance.sum(1, keepdims=True)
    guess, sure = chance.argmax(1), chance.max(1) > 0.6
    metrics["photo_type_project_sidewalk_test"] = {
        "photos": len(test_y),
        "accuracy": round(float((guess == test_y).mean()), 3),
        "accuracy_when_over_60_percent": round(float((guess == test_y)[sure].mean()), 3),
        "share_over_60_percent": round(float(sure.mean()), 3),
        "recall": {name: round(float((guess[test_y == i] == i).mean()), 3) for i, name in enumerate(PHOTO_CLASSES.values())},
    }

    heads = {**train_heads(np.ones(len(frames), bool)), "photo_type": photo_head}
    as_tensor = lambda value: torch.tensor(value, dtype=torch.float32) if isinstance(value, np.ndarray) else value
    args.output.parent.mkdir(parents=True, exist_ok=True)
    torch.save({
        "backbone": weights,
        "heads": {name: {k: as_tensor(v) for k, v in head.items()} for name, head in heads.items()},
        "thresholds": THRESHOLDS,
    }, args.output)
    (ROOT / "results" / "sidewalk_check_metrics.json").write_text(
        json.dumps(metrics, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(metrics, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
