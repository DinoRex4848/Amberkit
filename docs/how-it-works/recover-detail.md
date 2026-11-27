# Recover Detail

A video layer that goes after a Model layer. It mixes the brightness of the picture as it was *before* the model back into the model's result. In practice it softens texture the model over-sharpened, pulling it back toward the source. It does not invent detail.

## What it does

With the slider at *amount* (0 to 100):

```
a = 0.5 × (amount / 100) ^ 1.5
brightness = (1 − a) × model result + a × source, resized to the result's size
colour comes from the model result
```

| Amount | Share of the source |
| --- | --- |
| 0 | none: the layer is left out of the job |
| 25 | 6% |
| 50 | 18% |
| 75 | 32% |
| 100 | 50% |

The curve is gentle at low settings, so small amounts make fine adjustments. "Source" is the picture that went into the Model layer above it, resized with bilinear filtering. Only brightness is mixed, so colour edges stay as sharp as the model made them.

The layer needs a Model layer above it; a recipe with Recover Detail and no model is refused with a message saying so.

## Later

A second mode is planned: adding back fine source detail only where it can be trusted, guided by a mask.
