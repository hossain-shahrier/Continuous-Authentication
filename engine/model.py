"""Small Transformer autoencoder for keystroke rhythm anomaly detection."""

import torch
import torch.nn as nn

WINDOW_SIZE = 50
NUM_FEATURES = 4
D_MODEL = 32
NHEAD = 4
NUM_LAYERS = 2
DIM_FF = 64


class KeystrokeTransformerAE(nn.Module):
    def __init__(
        self,
        window_size=WINDOW_SIZE,
        num_features=NUM_FEATURES,
        d_model=D_MODEL,
        nhead=NHEAD,
        num_layers=NUM_LAYERS,
        dim_feedforward=DIM_FF,
    ):
        super().__init__()
        self.window_size = window_size
        self.num_features = num_features

        self.input_proj = nn.Linear(num_features, d_model)
        encoder_layer = nn.TransformerEncoderLayer(
            d_model=d_model,
            nhead=nhead,
            dim_feedforward=dim_feedforward,
            batch_first=True,
        )
        self.encoder = nn.TransformerEncoder(encoder_layer, num_layers=num_layers)
        self.output_proj = nn.Linear(d_model, num_features)

    def forward(self, x):
        # x: (batch, seq, features)
        h = self.input_proj(x)
        h = self.encoder(h)
        return self.output_proj(h)

    def reconstruction_mse(self, x):
        recon = self.forward(x)
        return torch.mean((x - recon) ** 2).item()
