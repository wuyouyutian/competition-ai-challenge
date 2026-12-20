# Minimal meta example

`meta_example.json` shows the preferred field layout for a linear two-series line chart. It is a text example only; the submission package does not contain binary PNG/JPG images.

`tests/self_check.py` generates known-truth synthetic PNG/JPG figures in a temporary directory and runs `digitize.py` against linear, logarithmic, height-fraction, bar, gap, and frame-detection cases.

Typical call from the package root:

```bash
python digitize.py path/to/image.png path/to/meta.json /tmp/s05-out
```
