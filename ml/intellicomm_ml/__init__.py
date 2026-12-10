"""IntelliComm 2.0 word prediction (standard library only).

The model ranks next-word candidates for a single-switch AAC sentence
builder. It is trained on SYNTHETIC data only and does not infer emotions,
health conditions or any other private characteristic.
"""
__all__ = ["vocab", "predictor"]
__version__ = "1.0.0"
