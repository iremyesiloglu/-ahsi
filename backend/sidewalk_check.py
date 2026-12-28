"""YOLO'dan sonraki ikinci adım: karede kaldırım var mı, varsa üzerinde engel veya bozuk zemin var mı?

Görsel özellikleri DINOv2-small (Meta, Apache-2.0) çıkarır. Üstündeki küçük sınıflandırıcılar
Project Sidewalk (Washington Üniversitesi) fotoğrafları ve işaretlenmiş Düzce kareleriyle
eğitilir: scripts/train_sidewalk_check.py.
"""
import math

import numpy as np
import torch
import torch.nn.functional as functional
from PIL import Image

MEAN = torch.tensor([0.485, 0.456, 0.406]).view(3, 1, 1)
STD = torch.tensor([0.229, 0.224, 0.225]).view(3, 1, 1)
PATCH = 14
HEADS = 6
# Ölçüler 1024 piksel genişliğindeki kareye göredir; diğer kareler aynı oranda ölçeklenir.
BASE_WIDTH = 1024
CROP = 190
BOX = 130
MERGE_DISTANCE = 150
CLASS_IDS = {"obstacle": 2, "surface_problem": 3}


def to_tensor(image, width, height):
    pixels = np.asarray(image.convert("RGB").resize((width, height), Image.BICUBIC)).copy()
    return (torch.from_numpy(pixels).permute(2, 0, 1) / 255.0 - MEAN) / STD


def crop_around(image, x, y, size):
    half = size / 2
    return image.crop((int(x - half), int(y - half), int(x + half), int(y + half)))


def scan_points(width, height):
    """Yol kenarının göründüğü şeritte ızgara noktaları (gökyüzü ve kaput dışarıda)."""
    scale = width / BASE_WIDTH
    base_height = height / scale
    rows = range(260, 460, 50) if base_height < 640 else range(340, 560, 55)
    return [(x * scale, y * scale) for y in rows for x in range(40, 1000, 60) if y < base_height]


class Backbone:
    """DINOv2-small ileri geçişi; ek paket gerektirmez."""

    def __init__(self, weights):
        self.w = {key: value.float() for key, value in weights.items()}
        self.positions = {}

    def position(self, rows, columns):
        if (rows, columns) not in self.positions:
            table = self.w["embeddings.position_embeddings"]
            side = int(math.sqrt(table.shape[1] - 1))
            grid = table[:, 1:].reshape(1, side, side, -1).permute(0, 3, 1, 2)
            grid = functional.interpolate(grid, size=(rows, columns), mode="bicubic", align_corners=False)
            self.positions[rows, columns] = torch.cat(
                [table[:, :1], grid.permute(0, 2, 3, 1).reshape(1, rows * columns, -1)], 1
            )
        return self.positions[rows, columns]

    def __call__(self, batch):
        w = self.w
        with torch.inference_mode():
            x = functional.conv2d(
                batch, w["embeddings.patch_embeddings.projection.weight"],
                w["embeddings.patch_embeddings.projection.bias"], stride=PATCH,
            )
            rows, columns = x.shape[2:]
            x = x.flatten(2).transpose(1, 2)
            x = torch.cat([w["embeddings.cls_token"].expand(len(x), -1, -1), x], 1) + self.position(rows, columns)
            for index in range(12):
                p = f"encoder.layer.{index}."
                linear = lambda value, name: functional.linear(value, w[p + name + ".weight"], w[p + name + ".bias"])
                norm = lambda value, name: functional.layer_norm(
                    value, (384,), w[p + name + ".weight"], w[p + name + ".bias"], 1e-6
                )
                y = norm(x, "norm1")
                split = lambda name: linear(y, f"attention.attention.{name}").unflatten(-1, (HEADS, -1)).transpose(1, 2)
                y = functional.scaled_dot_product_attention(split("query"), split("key"), split("value"))
                y = linear(y.transpose(1, 2).flatten(2), "attention.output.dense")
                x = x + y * w[p + "layer_scale1.lambda1"]
                y = linear(functional.gelu(linear(norm(x, "norm2"), "mlp.fc1")), "mlp.fc2")
                x = x + y * w[p + "layer_scale2.lambda1"]
            return functional.layer_norm(x, (384,), w["layernorm.weight"], w["layernorm.bias"], 1e-6)


def frame_features(backbone, image):
    """Karenin tamamı: sınıf belirteci, alt yarının ortalaması ve en büyüğü."""
    out = backbone(to_tensor(image, 448, 252)[None])
    lower = out[:, 1:].reshape(1, 18, 32, -1)[:, 8:].flatten(1, 2)
    return torch.cat([out[:, 0], lower.mean(1), lower.amax(1)], 1).numpy()


def crop_features(backbone, crops, batch_size=32):
    """Kırpılmış parça: sınıf belirteci, tüm parçanın ve orta bölümün ortalaması."""
    output = []
    for start in range(0, len(crops), batch_size):
        out = backbone(torch.stack([to_tensor(crop, 224, 224) for crop in crops[start:start + batch_size]]))
        grid = out[:, 1:].reshape(len(out), 16, 16, -1)
        center = grid[:, 5:11, 5:11].flatten(1, 2).mean(1)
        output.append(torch.cat([out[:, 0], out[:, 1:].mean(1), center], 1).numpy())
    return np.concatenate(output)


def score(head, features):
    return 1 / (1 + np.exp(-((features - head["mean"]) / head["std"] @ head["weight"] + head["bias"])))


def merge_points(points, scores, threshold, distance):
    """Birbirine yakın noktalardan yalnızca en yüksek puanlıyı bırak."""
    kept = []
    for index in np.argsort(-scores):
        if scores[index] <= threshold:
            break
        if all(math.dist(points[index], points[other]) > distance for other in kept):
            kept.append(int(index))
    return kept


class SidewalkCheck:
    def __init__(self, path):
        data = torch.load(path, map_location="cpu", weights_only=True)
        self.backbone = Backbone(data["backbone"])
        self.heads = {
            name: {key: value.numpy() if hasattr(value, "numpy") else value for key, value in head.items()}
            for name, head in data["heads"].items()
        }
        self.thresholds = data["thresholds"]

    def sidewalk_score(self, image):
        return float(score(self.heads["sidewalk"], frame_features(self.backbone, image))[0])

    def problem_class(self, features):
        return "obstacle" if score(self.heads["obstacle_or_surface"], features[None])[0] > 0.5 else "surface_problem"

    def check(self, image, candidates=()):
        """Kaldırımdaki sorunları ve YOLO adaylarından doğrulananların sıra numaralarını döndürür."""
        image = image.convert("RGB")
        if self.sidewalk_score(image) <= self.thresholds["sidewalk"]:
            return [], []
        width, height = image.size
        scale = width / BASE_WIDTH
        grid = scan_points(width, height)
        centers = [((x1 + x2) / 2, (y1 + y2) / 2) for x1, y1, x2, y2 in candidates]
        points = grid + centers
        features = crop_features(self.backbone, [crop_around(image, x, y, CROP * scale) for x, y in points])
        scores = score(self.heads["problem"], features)
        threshold = self.thresholds["problem"]
        confirmed = [index for index in range(len(centers)) if scores[len(grid) + index] > threshold]
        findings = []
        for index in merge_points(grid, scores[:len(grid)], threshold, MERGE_DISTANCE * scale):
            x, y = grid[index]
            if any(math.dist((x, y), centers[other]) <= MERGE_DISTANCE * scale for other in confirmed):
                continue
            name = self.problem_class(features[index])
            half = BOX * scale / 2
            findings.append({
                "class_id": CLASS_IDS[name],
                "class_name": name,
                "confidence": float(scores[index]),
                "bbox": [
                    max(0.0, x - half), max(0.0, y - half),
                    min(float(width), x + half), min(float(height), y + half),
                ],
            })
        return findings, confirmed

    def suggest(self, image):
        """Vatandaş fotoğrafı için sorun türü önerisi: (tür, olasılık)."""
        image = image.convert("RGB")
        side = min(image.size) * 0.8
        features = crop_features(
            self.backbone, [crop_around(image, image.width / 2, image.height / 2, side)]
        )
        head = self.heads["photo_type"]
        logits = (features - head["mean"]) / head["std"] @ head["weight"] + head["bias"]
        values = np.exp(logits[0] - logits[0].max())
        values /= values.sum()
        best = int(values.argmax())
        return head["classes"][best], float(values[best])
