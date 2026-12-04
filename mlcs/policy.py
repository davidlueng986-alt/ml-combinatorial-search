from pathlib import Path
import json
from time import perf_counter

import numpy as np


def decode_heads(raw):
    success = 1 / (1 + np.exp(-np.clip(raw[:, 0], -20, 20)))
    cost = np.expm1(np.clip(raw[:, 1], 0, 15)) / 1000
    signal = np.clip(raw[:, 2], -15, 15)
    utility = np.sign(signal) * np.expm1(np.abs(signal)) / 1000
    return success, cost, utility


class Predictor:
    """Three-head MLP over clause-incidence and live conflict features."""

    def __init__(self, path, device):
        self.data = json.loads(Path(path).read_text())
        if self.data["format"] != 1:
            raise ValueError("unsupported model format")
        self.arrays = tuple(np.asarray(self.data[k], dtype=np.float32)
                            for k in ("mean", "scale", "w1", "b1", "w2", "b2"))
        self.device = device
        self.gpu_seconds = 0.0
        self.started = perf_counter()
        self.torch = None
        if device == "cuda":
            import torch

            if not torch.cuda.is_available():
                raise RuntimeError("CUDA policy requested but GPU is unavailable")
            self.torch = torch
            self.arrays = tuple(torch.as_tensor(x, device=device) for x in self.arrays)
            torch.cuda.synchronize()

    def _timed_cuda(self, fn):
        start = self.torch.cuda.Event(enable_timing=True)
        end = self.torch.cuda.Event(enable_timing=True)
        start.record()
        result = fn()
        end.record()
        end.synchronize()
        self.gpu_seconds += start.elapsed_time(end) / 1000
        return result.cpu().numpy()

    def overlaps(self, matrix):
        """Discover possible eliminations by scoring the entire active row graph."""
        if self.torch is None:
            return matrix @ matrix.T

        def compute():
            matrix_gpu = self.torch.as_tensor(matrix, device=self.device)
            return matrix_gpu @ matrix_gpu.T

        return self._timed_cuda(compute)

    def predict(self, features):
        mean, scale, w1, b1, w2, b2 = self.arrays
        if self.torch is None:
            raw = np.tanh(((features - mean) / scale) @ w1 + b1) @ w2 + b2
        else:
            def compute():
                x = self.torch.as_tensor(features, device=self.device)
                return self.torch.tanh(((x - mean) / scale) @ w1 + b1) @ w2 + b2

            raw = self._timed_cuda(compute)
        return decode_heads(raw)


def fit(samples, device="cpu", seed=110, epochs=280):
    x = np.asarray([r["x"] for r in samples], dtype=np.float32)
    y = np.asarray([
        [r["success"], np.log1p(1000 * r["cost_s"]),
         np.sign(r["utility_s"] or 0) * np.log1p(1000 * abs(r["utility_s"] or 0))]
        for r in samples
    ], dtype=np.float32)
    mask = np.asarray([r["utility_s"] is not None for r in samples], dtype=np.float32)
    mean, scale = np.mean(x, axis=0), np.maximum(np.std(x, axis=0), 0.05)
    z = (x - mean) / scale
    g = np.random.default_rng(seed)
    w1 = g.normal(0, 0.15, (x.shape[1], 24)).astype(np.float32)
    b1 = np.zeros(24, dtype=np.float32)
    w2 = g.normal(0, 0.12, (24, 3)).astype(np.float32)
    b2 = np.zeros(3, dtype=np.float32)
    if device == "cuda":
        import torch

        features, labels, valid = (torch.tensor(a, device=device) for a in (z, y, mask))
        p = [torch.nn.Parameter(torch.tensor(a, device=device)) for a in (w1, b1, w2, b2)]
        opt = torch.optim.AdamW(p, lr=0.012, weight_decay=0.001)
        for _ in range(epochs):
            u, b, v, c = p
            raw = torch.tanh(features @ u + b) @ v + c
            loss = (torch.nn.functional.binary_cross_entropy_with_logits(raw[:, 0], labels[:, 0])
                    + 0.3 * (raw[:, 1] - labels[:, 1]).square().mean()
                    + 0.7 * ((raw[:, 2] - labels[:, 2]).square() * valid).sum() / valid.sum().clamp(min=1))
            opt.zero_grad()
            loss.backward()
            opt.step()
        torch.cuda.synchronize()
        w1, b1, w2, b2 = [a.detach().cpu().numpy() for a in p]
    else:
        for _ in range(epochs):
            h = np.tanh(z @ w1 + b1)
            raw = h @ w2 + b2
            grad = raw - y
            grad[:, 0] = 1 / (1 + np.exp(-np.clip(raw[:, 0], -20, 20))) - y[:, 0]
            grad[:, 1] *= 0.6
            grad[:, 2] *= 1.4 * mask * len(samples) / max(mask.sum(), 1)
            grad /= len(samples)
            g1 = (grad @ w2.T) * (1 - h**2)
            w2 -= 0.09 * (h.T @ grad + 0.001 * w2)
            b2 -= 0.09 * grad.sum(axis=0)
            w1 -= 0.09 * (z.T @ g1 + 0.001 * w1)
            b1 -= 0.09 * g1.sum(axis=0)
    names = ("mean", "scale", "w1", "b1", "w2", "b2")
    return {"format": 1, "training_device": device,
            **{k: a.tolist() for k, a in zip(names, (mean, scale, w1, b1, w2, b2), strict=True)}}
