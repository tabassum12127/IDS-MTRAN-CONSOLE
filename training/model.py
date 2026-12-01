"""IDS-MTran: a multi-scale CNN plus Transformer classifier (Xi, Wang and Wang, 2024).

Implemented from the paper's description because the team's model code was not supplied.
The switches (cfe, pwp, branches, transformer) exist for the ablation study in
training/search.py; the shipped model uses the defaults, which is the full design.
"""

from __future__ import annotations

import torch
import torch.nn.functional as F
from torch import nn

BRANCHES = ("fine", "mid", "macro")


def _convs(kind: str, dim: int) -> nn.Module:
    if kind == "fine":
        return nn.Conv2d(1, dim, 1)
    if kind == "mid":
        return nn.Conv2d(1, dim, 3, padding=2, dilation=2)
    return nn.Sequential(
        nn.Conv2d(1, dim, 3, padding=3, dilation=3),
        nn.GELU(),
        nn.Conv2d(dim, dim, 3, padding=4, dilation=4),
    )


class Branch(nn.Module):
    """One scale: convolution, patching with pooling (PwP), then a small Transformer."""

    def __init__(
        self,
        kind: str,
        side: int,
        dim: int,
        layers: int,
        ff: int,
        heads: int,
        dropout: float,
        pwp: bool,
        transformer: bool,
    ) -> None:
        super().__init__()
        self.convs = _convs(kind, dim)
        self.pwp = pwp
        self.smooth = nn.Conv2d(dim, dim, 3, padding=1, groups=dim) if pwp else None
        self.pos = nn.Parameter(torch.zeros(1, side * side, dim))
        self.encoder = None
        if transformer:
            layer = nn.TransformerEncoderLayer(dim, heads, ff, dropout=dropout, batch_first=True)
            self.encoder = nn.TransformerEncoder(layer, layers, enable_nested_tensor=False)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        h = F.gelu(self.convs(x))
        side = h.shape[-1]
        if self.smooth is not None:
            # PwP: pool, smooth, upsample back and add, so isolated spikes are damped.
            coarse = self.smooth(F.avg_pool2d(h, 2, ceil_mode=True))
            h = h + F.interpolate(coarse, size=(side, side), mode="nearest")
        tokens = h.flatten(2).transpose(1, 2) + self.pos
        return self.encoder(tokens) if self.encoder is not None else tokens


class IDSMTran(nn.Module):
    """Three scales (fine, mid, macro), cross feature enrichment (CFE) and a linear head."""

    def __init__(
        self,
        side: int,
        classes: int = 5,
        dim: int = 16,
        ff: int = 64,
        heads: int = 2,
        layers: int = 2,
        dropout: float = 0.1,
        cfe: bool = True,
        pwp: bool = True,
        transformer: bool = True,
        branches: tuple[str, ...] = BRANCHES,
    ) -> None:
        super().__init__()
        self.side = side
        self.branches = nn.ModuleList(
            Branch(k, side, dim, layers, ff, heads, dropout, pwp, transformer) for k in branches
        )
        n = len(branches)
        self.cross = None
        if cfe and n > 1:
            self.cross = nn.ModuleList(
                nn.MultiheadAttention(dim, heads, dropout=dropout, batch_first=True)
                for _ in range(n)
            )
        self.norm = nn.LayerNorm(dim)
        self.drop = nn.Dropout(dropout)
        self.head = nn.Linear(n * dim, classes)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        outs = [b(x) for b in self.branches]
        pooled = []
        for i, h in enumerate(outs):
            if self.cross is not None:
                others = torch.cat([outs[j] for j in range(len(outs)) if j != i], dim=1)
                enriched, _ = self.cross[i](h, others, others, need_weights=False)
                h = h + enriched
            pooled.append(self.norm(h).mean(dim=1))
        return self.head(self.drop(torch.cat(pooled, dim=1)))


def focal_loss(
    logits: torch.Tensor,
    target: torch.Tensor,
    gamma: float = 2.0,
    weight: torch.Tensor | None = None,
    smoothing: float = 0.0,
) -> torch.Tensor:
    """Return focal loss, which down-weights easy examples so rare classes count more.

    gamma 0 is plain cross entropy. weight scales each class; smoothing spreads a little
    of the target mass over the other classes.
    """
    logp_all = F.log_softmax(logits, dim=1)
    logp = logp_all.gather(1, target[:, None]).squeeze(1)
    loss = -((1 - logp.exp()) ** gamma) * logp
    if smoothing > 0:
        loss = (1 - smoothing) * loss - smoothing * logp_all.mean(dim=1)
    if weight is not None:
        w = weight[target]
        return (loss * w).sum() / w.sum()
    return loss.mean()


def parameter_count(model: nn.Module) -> int:
    """Return the number of trainable parameters."""
    return sum(p.numel() for p in model.parameters() if p.requires_grad)
